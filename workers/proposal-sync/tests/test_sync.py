import asyncio
import os
import sqlite3
import time
from contextlib import closing, suppress
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
import pytest_asyncio
from damnit_web.core.paths import DAMNIT_PATH
from damnit_web.databases import proposals
from damnit_web.databases.proposals.models import ProposalMeta, ProposalReadFailure
from damnit_web.mymdc.clients import MyMdCClientMock
from damnit_web.proposal_sync import sync
from damnit_web.proposal_sync.sync import (
    FailedRead,
    find_damnit_folders,
    pick_reads,
    run_pass,
    run_passes,
)
from sqlalchemy import select
from sqlalchemy.exc import StatementError
from sqlalchemy.ext.asyncio import create_async_engine
from structlog.testing import capture_logs

# Each test runs in a loop of its own, so the MyMdC mock's alru_caches, bound to an
# earlier loop, warn as they reset.
pytestmark = pytest.mark.filterwarnings("ignore::async_lru.AlruCacheLoopResetWarning")


def _epoch(*day_and_hour):
    return datetime(*day_and_hour, tzinfo=UTC).timestamp()


# 00:00 UTC on a day, so proposal 1500's daily minute (1500 % 1440 = 60) is 01:00.
MIDNIGHT = _epoch(2026, 12, 2)

# The last read, or failed read, of each row a test stores
READ_AT = datetime(2026, 11, 1, tzinfo=UTC)


def _make_damnit_folder(root, instrument, cycle, number):
    folder = root / instrument / cycle / f"p{number:06d}" / DAMNIT_PATH
    folder.mkdir(parents=True)
    return folder


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "proposals.sqlite"


@pytest_asyncio.fixture
async def sessions(db_path):
    await proposals.migrate(db_path)
    engine = await proposals.create_engine(db_path)
    try:
        yield await proposals.create_sessionmaker(engine)
    finally:
        await engine.dispose()


@pytest.fixture
def root(tmp_path):
    root = tmp_path / "exp"
    root.mkdir()
    return root


@pytest.fixture
def logs():
    with capture_logs() as logs:
        yield logs


async def _store_row(sessions, number, damnit_path):
    async with sessions() as session:
        session.add(
            ProposalMeta(
                id=number,
                number=number,
                cycle="201730",
                instrument="HSLAB",
                path=str(damnit_path.parents[2]),
                title="Stored",
                principal_investigator="X",
                damnit_path=str(damnit_path),
                details_read_at=READ_AT,
            )
        )
        await session.commit()


async def _stored(sessions, *columns):
    """The stored rows' `columns`, ordered by the first."""
    async with sessions() as session:
        return (await session.execute(select(*columns).order_by(columns[0]))).all()


@pytest.mark.asyncio
async def test_only_an_amore_folder_counts_as_a_proposals_damnit_folder(root):
    amore = _make_damnit_folder(root, "MID", "202401", 6996)
    (root / "SPB/202401/p001234/usr/Shared/amore-online").mkdir(parents=True)
    (root / "FXE/202401/p005678/usr/Shared").mkdir(parents=True)
    (root / "FXE/202401/p005678/usr/Shared/amore").touch()
    (root / "SCS/202401/p004321/usr/Shared").mkdir(parents=True)
    (root / "SCS/202401/p004321/usr/Shared/amore").symlink_to(root / "deleted")

    search = await find_damnit_folders(root)

    assert search.folders == {6996: amore}
    assert search.errors == {}


@pytest.mark.asyncio
async def test_the_folder_search_gives_when_each_runs_sqlite_was_last_written(root):
    written = _make_damnit_folder(root, "MID", "202401", 6996)
    (written / "runs.sqlite").touch()
    os.utime(written / "runs.sqlite", (MIDNIGHT, MIDNIGHT))
    _make_damnit_folder(root, "SPB", "202401", 1234)  # DAMNIT has written no run yet

    search = await find_damnit_folders(root)

    assert search.written_at == {6996: MIDNIGHT}


@pytest.fixture
def closed_amore(root):
    """A DAMNIT folder that nobody may look into."""
    amore = _make_damnit_folder(root, "MID", "202401", 6996)
    amore.chmod(0)
    yield amore
    amore.chmod(0o755)


@pytest.mark.asyncio
async def test_a_folder_whose_runs_sqlite_cannot_be_checked_is_found_with_a_warning(
    root, closed_amore, logs
):
    search = await find_damnit_folders(root)

    assert search.folders == {6996: closed_amore}
    assert search.written_at == {}
    warnings = [log for log in logs if log["log_level"] == "warning"]
    assert [log["proposal"] for log in warnings] == [6996]


def test_a_read_is_due_once_the_proposals_daily_minute_has_come_since_its_last_read():
    one_am = MIDNIGHT + 60 * 60
    noon_yesterday = _epoch(2026, 12, 1, 12)
    read_at = {
        1440: noon_yesterday,  # its minute, 00:00, came an hour ago
        1500: noon_yesterday,  # its minute is now, 01:00
        1501: noon_yesterday,  # its minute, 01:01, last came before the read
    }

    due = pick_reads(
        read_at.keys(), written_at={}, read_at=read_at, failed={}, now=one_am
    )

    assert due == [1440, 1500]


def test_reads_go_new_by_newest_write_then_unread_then_oldest_read_then_failed_reread():
    one_am = MIDNIGHT + 60 * 60
    found = [1440, 1500, 2000, 2001, 2002, 2003, 3000, 4000, 4001, 5000]
    written_at = {
        # 2000 has no runs.sqlite
        2001: one_am - 60 * 60,
        2002: one_am - 60,
        2003: one_am - 30 * 60,
    }
    read_at = {
        1440: _epoch(2026, 11, 15),
        1500: _epoch(2026, 11, 1),
        3000: None,
        4000: _epoch(2026, 11, 1),
        4001: _epoch(2026, 11, 1),
        5000: _epoch(2026, 11, 2),
        6000: None,  # no folder
    }
    failed = {
        2003: FailedRead(tried_at=one_am - 60, failures=1),  # no stored row
        4000: FailedRead(tried_at=one_am - 60, failures=1),
        4001: FailedRead(tried_at=one_am - 120, failures=1),
    }

    due = pick_reads(
        found, written_at=written_at, read_at=read_at, failed=failed, now=one_am
    )

    assert due == [2002, 2003, 2001, 2000, 3000, 1500, 5000, 1440, 4001, 4000]


def test_a_failed_read_waits_a_minute_doubled_per_failure_in_a_row_up_to_a_day():
    now = MIDNIGHT
    failed = {
        1: FailedRead(tried_at=now - 59, failures=1),
        2: FailedRead(tried_at=now - 60, failures=1),
        3: FailedRead(tried_at=now - 3 * 60, failures=3),  # waits 4 min
        4: FailedRead(tried_at=now - 4 * 60, failures=3),
        5: FailedRead(tried_at=now - 24 * 60 * 60, failures=20),
    }

    due = pick_reads(failed.keys(), written_at={}, read_at={}, failed=failed, now=now)

    assert due == [2, 4, 5]


@pytest.mark.asyncio
async def test_a_pass_stores_new_folders_with_their_details_and_drops_gone_ones(
    root, recorded_mymdc, sessions
):
    amore_6996 = _make_damnit_folder(root, "MID", "202401", 6996)
    amore_900001 = _make_damnit_folder(root, "FXE", "201730", 900001)
    await _store_row(sessions, 900000, root / "HSLAB/201730/p900000/usr/Shared/amore")

    await run_pass(root, recorded_mymdc, sessions, now=time.time())

    assert await _stored(
        sessions,
        ProposalMeta.number,
        ProposalMeta.damnit_path,
        ProposalMeta.embargo_ends_at.is_not(None),
        ProposalMeta.open_data,
        ProposalMeta.details_read_at.is_not(None),
    ) == [
        (6996, str(amore_6996), True, False, True),
        (900000, None, False, False, True),
        (900001, str(amore_900001), True, True, True),
    ]


@pytest.mark.asyncio
async def test_a_read_after_the_folder_search_checks_only_the_proposal_folders_mode(
    root, recorded_mymdc, sessions, monkeypatch
):
    _make_damnit_folder(root, "MID", "202401", 6996)
    # The recording's path for p6996, which MyMdC gives the read
    mymdc_folder = Path("tests/mock/data/gpfs/exfel/exp/MID/202401/p006996")
    checks = []
    search = sync.find_damnit_folders

    def recording(name, check):
        def recorded(path, *args, **kwargs):
            if isinstance(path, str | os.PathLike):
                checks.append((name, Path(path)))
            return check(path, *args, **kwargs)

        return recorded

    async def search_then_mark(root):
        found = await search(root)
        checks.append(("searched", root))
        return found

    # A check of a GPFS folder changes nothing to assert, so the test records them.
    # pathlib's and anyio's checks of a path all end in one of these two
    monkeypatch.setattr(os, "stat", recording("stat", os.stat))
    monkeypatch.setattr(os.path, "realpath", recording("realpath", os.path.realpath))
    monkeypatch.setattr(sync, "find_damnit_folders", search_then_mark)

    await run_pass(root, recorded_mymdc, sessions, now=time.time())

    after_search = checks[checks.index(("searched", root)) + 1 :]
    # Lazy imports check paths of their own
    assert [
        (name, path)
        for name, path in after_search
        if path.is_relative_to(root) or path.is_relative_to(mymdc_folder)
    ] == [("stat", mymdc_folder)]


@pytest_asyncio.fixture
async def unreadable_amore(root, sessions):
    """A stored DAMNIT folder whose cycle folder the search cannot read."""
    amore = _make_damnit_folder(root, "MID", "202401", 6996)
    await _store_row(sessions, 6996, amore)
    cycle = root / "MID/202401"
    cycle.chmod(0)
    yield amore
    cycle.chmod(0o755)


@pytest.mark.asyncio
async def test_a_folder_the_search_cannot_read_keeps_its_stored_folder(
    root, recorded_mymdc, sessions, unreadable_amore
):
    # A readable folder in the same pass shows that the pass ran
    amore_900001 = _make_damnit_folder(root, "FXE", "201730", 900001)

    await run_pass(root, recorded_mymdc, sessions, now=time.time())

    assert await _stored(sessions, ProposalMeta.number, ProposalMeta.damnit_path) == [
        (6996, str(unreadable_amore)),
        (900001, str(amore_900001)),
    ]


@pytest.mark.asyncio
@pytest.mark.usefixtures("unreadable_amore")
async def test_a_folder_the_search_cannot_read_is_warned_of_only_in_its_daily_minute(
    root, recorded_mymdc, sessions, logs
):
    daily_minute = _epoch(2026, 12, 2, 20, 36)  # 6996 % 1440 = 1236 min

    for now in (daily_minute - 60, daily_minute, daily_minute + 60):
        await run_pass(root, recorded_mymdc, sessions, now=now)

    warnings = [log for log in logs if log["log_level"] == "warning"]
    assert [log["proposal"] for log in warnings] == [6996]


@pytest.mark.asyncio
async def test_a_pass_over_a_missing_data_root_keeps_every_stored_folder(
    tmp_path, recorded_mymdc, sessions, logs
):
    amore = tmp_path / "exp/MID/202401/p006996/usr/Shared/amore"
    await _store_row(sessions, 6996, amore)

    await run_pass(tmp_path / "exp", recorded_mymdc, sessions, now=time.time())

    assert [log["root"] for log in logs if log["log_level"] == "error"] == [
        str(tmp_path / "exp")
    ]
    assert await _stored(sessions, ProposalMeta.number, ProposalMeta.damnit_path) == [
        (6996, str(amore))
    ]


async def _user_deleted(_client, id):  # ruff: ignore[unused-async]  # stands in for a MyMdC read
    request = httpx.Request("GET", f"https://in.xfel.eu/metadata/api/users/{id}")
    msg = "Not Found"
    raise httpx.HTTPStatusError(
        msg, request=request, response=httpx.Response(404, request=request)
    )


@pytest.mark.asyncio
async def test_a_proposal_whose_pi_mymdc_deleted_is_stored_with_no_pi_name(
    root, recorded_mymdc, sessions, monkeypatch
):
    amore = _make_damnit_folder(root, "MID", "202401", 6996)
    monkeypatch.setattr(MyMdCClientMock, "_get_user_by_id", _user_deleted)

    await run_pass(root, recorded_mymdc, sessions, now=time.time())

    assert await _stored(
        sessions,
        ProposalMeta.number,
        ProposalMeta.damnit_path,
        ProposalMeta.principal_investigator,
    ) == [(6996, str(amore), "Unknown")]


@pytest.mark.asyncio
async def test_a_proposal_mymdc_cannot_read_is_logged_and_the_pass_goes_on(
    root, recorded_mymdc, sessions, monkeypatch, logs
):
    _make_damnit_folder(root, "SPB", "202401", 1234)
    amore_6996 = _make_damnit_folder(root, "MID", "202401", 6996)
    replay = MyMdCClientMock._get_proposal_by_number

    async def unreachable_for_1234(client, number):
        if number == 1234:
            request = httpx.Request("GET", "https://in.xfel.eu/metadata/api")
            msg = "connection refused"
            raise httpx.ConnectError(msg, request=request)

        return await replay(client, number)

    monkeypatch.setattr(
        MyMdCClientMock, "_get_proposal_by_number", unreachable_for_1234
    )

    await run_pass(root, recorded_mymdc, sessions, now=time.time())

    warnings = [log for log in logs if log["log_level"] == "warning"]
    assert [log["proposal"] for log in warnings] == [1234]
    assert "ConnectError('connection refused')" in warnings[0]["error"]
    assert await _stored(sessions, ProposalMeta.number, ProposalMeta.damnit_path) == [
        (6996, str(amore_6996))
    ]


@pytest.mark.asyncio
async def test_an_unexpected_error_in_one_read_is_logged_and_the_pass_goes_on(
    root, recorded_mymdc, sessions, monkeypatch, logs
):
    _make_damnit_folder(root, "SPB", "202401", 6996)
    amore_900001 = _make_damnit_folder(root, "FXE", "201730", 900001)
    fetch = sync.fetch_proposal_meta

    async def fetch_with_a_bug(client, number, data_root):
        if number == 6996:
            msg = "a bug in the read"
            raise TypeError(msg)

        return await fetch(client, number, data_root)

    monkeypatch.setattr(sync, "fetch_proposal_meta", fetch_with_a_bug)

    await run_pass(root, recorded_mymdc, sessions, now=time.time())

    errors = [log for log in logs if log["log_level"] == "error"]
    assert [(log["proposal"], log["exc_info"][0]) for log in errors] == [
        (6996, TypeError)
    ]
    assert await _stored(sessions, ProposalReadFailure.number) == [(6996,)]
    assert await _stored(sessions, ProposalMeta.number, ProposalMeta.damnit_path) == [
        (900001, str(amore_900001))
    ]


@pytest.mark.asyncio
async def test_details_that_cannot_be_stored_are_logged_and_the_pass_goes_on(
    root, recorded_mymdc, sessions, monkeypatch, logs
):
    _make_damnit_folder(root, "SPB", "202401", 6996)
    amore_900001 = _make_damnit_folder(root, "FXE", "201730", 900001)
    fetch = sync.fetch_proposal_meta

    async def fetch_with_no_time_zone(client, number, data_root):
        details = await fetch(client, number, data_root)
        if number == 6996:
            # A time with no zone is what the write must survive, so DTZ001 holds
            details.embargo_ends_at = datetime(2027, 6, 2, 7, 0)  # ruff: ignore[call-datetime-without-tzinfo]

        return details

    monkeypatch.setattr(sync, "fetch_proposal_meta", fetch_with_no_time_zone)

    await run_pass(root, recorded_mymdc, sessions, now=time.time())

    errors = [log for log in logs if log["log_level"] == "error"]
    assert [(log["proposal"], log["exc_info"][0]) for log in errors] == [
        (6996, StatementError)
    ]
    assert await _stored(sessions, ProposalReadFailure.number) == [(6996,)]
    assert await _stored(sessions, ProposalMeta.number, ProposalMeta.damnit_path) == [
        (900001, str(amore_900001))
    ]


@pytest.mark.asyncio
async def test_a_pass_counts_failed_reads_in_a_row_and_clears_them_on_a_read(
    root, recorded_mymdc, sessions
):
    _make_damnit_folder(root, "SPB", "202401", 1234)
    _make_damnit_folder(root, "MID", "202401", 6996)
    async with sessions() as session:
        session.add_all([
            ProposalReadFailure(number=1234, tried_at=READ_AT, failures=2),
            ProposalReadFailure(number=6996, tried_at=READ_AT, failures=2),
        ])
        await session.commit()

    await run_pass(root, recorded_mymdc, sessions, now=time.time())

    assert await _stored(
        sessions, ProposalReadFailure.number, ProposalReadFailure.failures
    ) == [(1234, 3)]


@pytest.mark.asyncio
async def test_a_pass_past_its_read_budget_leaves_the_reads_to_the_next_pass(
    root, recorded_mymdc, sessions, monkeypatch
):
    _make_damnit_folder(root, "MID", "202401", 6996)
    await _store_row(sessions, 900000, root / "HSLAB/201730/p900000/usr/Shared/amore")
    monkeypatch.setattr(sync, "READ_BUDGET", 0)

    await run_pass(root, recorded_mymdc, sessions, now=time.time())

    assert await _stored(sessions, ProposalMeta.number, ProposalMeta.damnit_path) == [
        (900000, None)
    ]


@pytest.mark.asyncio
async def test_a_pass_after_a_slow_folder_search_still_reads(
    root, recorded_mymdc, sessions, monkeypatch
):
    amore = _make_damnit_folder(root, "MID", "202401", 6996)
    seconds = 0.0
    search = sync.find_damnit_folders

    async def slow_search(root):
        nonlocal seconds
        seconds += sync.READ_BUDGET + 1
        return await search(root)

    # Only sync's clock, since the event loop reads time.monotonic too
    monkeypatch.setattr(sync, "time", SimpleNamespace(monotonic=lambda: seconds))
    monkeypatch.setattr(sync, "find_damnit_folders", slow_search)

    await run_pass(root, recorded_mymdc, sessions, now=MIDNIGHT)

    assert await _stored(sessions, ProposalMeta.number, ProposalMeta.damnit_path) == [
        (6996, str(amore))
    ]


@pytest_asyncio.fixture
async def locked_sessions(db_path):
    """Sessions on a file that another connection holds a write lock on."""
    await proposals.migrate(db_path)
    engine = create_async_engine(
        f"sqlite+aiosqlite:///{db_path}", connect_args={"timeout": 0.05}
    )
    try:
        with closing(sqlite3.connect(db_path)) as lock:
            lock.execute("BEGIN IMMEDIATE")
            yield await proposals.create_sessionmaker(engine)
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_a_locked_database_stops_the_pass_and_not_the_sync(
    root, recorded_mymdc, locked_sessions, logs
):
    _make_damnit_folder(root, "MID", "202401", 6996)

    # The timeout ends the loop only if the database error did not.
    with suppress(TimeoutError):
        async with asyncio.timeout(1) as deadline:
            await run_passes(root, recorded_mymdc, locked_sessions)

    assert deadline.expired()
    errors = [log for log in logs if log["log_level"] == "error"]
    assert "database is locked" in errors[0]["error"]
