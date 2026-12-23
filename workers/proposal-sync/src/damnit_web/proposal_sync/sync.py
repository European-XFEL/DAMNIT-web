"""One pass of the proposal sync, and the loop that runs a pass every minute."""

import asyncio
import stat
import time
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import httpx
from anyio import Path as APath
from damnit_web.core.paths import DAMNIT_PATH
from damnit_web.core.types import ProposalNumber, proposal_number
from damnit_web.databases.proposals.models import (
    ProposalMeta,
    ProposalMetaBase,
    ProposalReadFailure,
    utc_now,
)
from damnit_web.databases.proposals.upsert import upsert_proposal_meta
from damnit_web.mymdc.clients import MyMdCClient
from sqlalchemy import delete, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from structlog import get_logger

from .details import fetch_proposal_meta

logger = get_logger()

# 10 requests a minute, 40 with the comment sync's 30: under MyMdC's limit of about
# 49 a minute from one host.
MYMDC_REQUEST_INTERVAL = 6  # s
_PASS_INTERVAL = 60  # s
_SEARCH_TIME = 4  # s, usual for a folder search on a cold cache
_SLACK = 2  # s, for the database writes and MyMdC's response times
# A read sends up to 3 requests, so a usual pass ends inside its minute.
READ_BUDGET = _PASS_INTERVAL - _SEARCH_TIME - 3 * MYMDC_REQUEST_INTERVAL - _SLACK  # s
_DAY = 24 * 60 * 60  # s
_FIRST_RETRY_WAIT = 60  # s

_DAMNIT_GLOB = f"*/*/p*/{DAMNIT_PATH}"

# ValueError covers a proposal path of a shape the read does not know, and
# pydantic's ValidationError for an answer MyMdC sent in an odd shape.
_READ_ERRORS = (OSError, httpx.HTTPError, ValueError)


@dataclass
class FolderSearch:
    folders: dict[ProposalNumber, Path] = field(default_factory=dict)
    errors: dict[ProposalNumber, OSError] = field(default_factory=dict)
    written_at: dict[ProposalNumber, float] = field(default_factory=dict)
    """When each folder's `runs.sqlite` was last written, in s since the epoch."""


async def find_damnit_folders(root: Path) -> FolderSearch:
    """Find the DAMNIT folder of every proposal under the data root, with the last write
    time of its `runs.sqlite`.

    A proposal whose folder cannot be checked goes in `errors`, so its stored folder
    stays as it was.
    """
    return await asyncio.to_thread(_search_folders, root)


def _search_folders(root: Path) -> FolderSearch:
    search = FolderSearch()
    for match in sorted(root.glob(_DAMNIT_GLOB)):
        try:
            number = proposal_number(match.parents[2].name)
        except ValueError:
            continue

        try:
            folder = match.resolve(strict=True)
            if not folder.is_dir():
                continue
        except (FileNotFoundError, NotADirectoryError):
            # The glob also yields a link to a folder that is gone
            continue
        except OSError as error:
            search.errors[number] = error
            continue

        search.folders[number] = folder
        written_at = _read_write_time(number, folder)
        if written_at is not None:
            search.written_at[number] = written_at

    return search


def _read_write_time(number: ProposalNumber, folder: Path) -> float | None:
    """When the folder's `runs.sqlite` was last written, in s since the epoch. None
    when it cannot be checked, or when DAMNIT has written no runs yet."""
    try:
        return (folder / "runs.sqlite").stat().st_mtime
    except FileNotFoundError:
        return None
    except OSError as error:
        # In the search's thread, which has no event loop
        logger.warning(
            "Could not read when runs.sqlite was last written, so the proposal's"
            " read waits behind the others with no stored row",
            proposal=number,
            error=repr(error),
        )
        return None


@dataclass(frozen=True)
class FailedRead:
    tried_at: float  # s since the epoch
    failures: int


def pick_reads(
    found: Collection[ProposalNumber],
    *,
    written_at: Mapping[ProposalNumber, float],
    read_at: Mapping[ProposalNumber, float | None],
    failed: Mapping[ProposalNumber, FailedRead],
    now: float,
) -> list[ProposalNumber]:
    """The proposals to read from MyMdC, most urgent first.

    `found` holds the proposals with a folder. `written_at` gives when each one's
    `runs.sqlite` was last written, in s since the epoch. `read_at` gives when each
    stored proposal was last read, in the same unit. `failed` holds the proposals
    whose last read failed. A proposal is due when never read, or read before its
    latest daily minute `number % 1440` (UTC). A failed one is due 1 min after its
    last try, a wait that doubles with each failure in a row, up to a day.

    The due ones go in this order:
    1. No stored row, newest `runs.sqlite` write first, then those with none. A
       failed read keeps its place here, so a MyMdC outage does not send the
       proposals in use to the back.
    2. Never read.
    3. The oldest read first.
    4. Stored, but the last read failed, the oldest try first.
    """

    def urgency(number):
        if number not in read_at:
            # Every write time is above 0, so 0 sorts last
            return (0, -written_at.get(number, 0))
        if number in failed:
            return (3, failed[number].tried_at)
        if read_at[number] is None:
            return (1, 0)

        return (2, read_at[number])

    due = [
        number
        for number in found
        if _is_due(number, read_at.get(number), failed.get(number), now)
    ]

    return sorted(due, key=urgency)


def _is_due(number, read_at, failed, now):
    if failed:
        wait = min(_FIRST_RETRY_WAIT * 2 ** (failed.failures - 1), _DAY)
        return now >= failed.tried_at + wait

    return read_at is None or read_at < now - _since_daily_minute(number, now)


def _since_daily_minute(number, now):
    """The seconds since the proposal's latest daily minute began."""
    return (now - (number % 1440) * 60) % _DAY


async def run_pass(
    root: Path,
    mymdc: MyMdCClient,
    sessions: async_sessionmaker[AsyncSession],
    now: float,
) -> None:
    """Store every proposal's DAMNIT folder, then read MyMdC for those due."""
    if not await APath(root).is_dir():
        await logger.aerror(
            "The data root is not a folder, so the pass changes nothing",
            root=str(root),
        )
        return

    started = time.monotonic()
    search = await find_damnit_folders(root)
    await logger.ainfo(
        "Found the DAMNIT folders",
        glob_duration_ms=round((time.monotonic() - started) * 1000),
        folder_count=len(search.folders),
        error_count=len(search.errors),
    )
    for number, error in search.errors.items():
        await logger.awarning(
            "Could not check a DAMNIT folder, so its proposal keeps its stored folder",
            proposal=number,
            error=str(error),
        )

    async with sessions() as session:
        rows = (await session.scalars(select(ProposalMeta))).all()
        await _store_folders(session, rows, search, now)
        failed = await _load_failures(session)

    read_at = {
        row.number: row.details_read_at.timestamp() if row.details_read_at else None
        for row in rows
    }
    due = pick_reads(
        search.folders.keys(),
        written_at=search.written_at,
        read_at=read_at,
        failed=failed,
        now=now,
    )
    read_count = await _read_within_budget(root, mymdc, sessions, due, search.folders)
    await logger.ainfo(
        "Read proposal details from MyMdC",
        read_count=read_count,
        left_count=len(due) - read_count,
        pass_duration_ms=round((time.monotonic() - started) * 1000),
    )


async def _read_within_budget(
    root: Path,
    mymdc: MyMdCClient,
    sessions: async_sessionmaker[AsyncSession],
    due: Sequence[ProposalNumber],
    folders: Mapping[ProposalNumber, Path],
) -> int:
    """Read the `due` proposals in order until `READ_BUDGET` runs out, and return how
    many were read."""
    # Timed from here, so a slow folder search delays the reads and never skips them.
    started = time.monotonic()
    read_count = 0
    for number in due:
        if time.monotonic() - started >= READ_BUDGET:
            break

        async with sessions() as session:
            await _read_details(session, mymdc, root, number, folders[number])
        read_count += 1

    return read_count


async def _store_folders(
    session: AsyncSession,
    rows: Sequence[ProposalMeta],
    search: FolderSearch,
    now: float,
) -> None:
    """Set each row's DAMNIT folder to the one the search found, in place, and
    commit."""
    checked_at = utc_now()
    for row in rows:
        if row.number in search.errors:
            continue

        folder = search.folders.get(row.number)
        if folder is None and row.damnit_path and not await _check_gone(row):
            # Once a day, since the miss most often lasts until a person fixes it.
            if _since_daily_minute(row.number, now) < _PASS_INTERVAL:
                await logger.awarning(
                    "The folder search missed a DAMNIT folder that may exist, so its"
                    " proposal keeps its stored folder",
                    proposal=row.number,
                )
            continue

        damnit_path = str(folder) if folder else None

        # Only a change is written, so a quiet pass leaves the file alone.
        if row.damnit_path != damnit_path:
            row.damnit_path = damnit_path
            row.damnit_path_last_check = checked_at

    await session.commit()


async def _load_failures(session: AsyncSession) -> dict[ProposalNumber, FailedRead]:
    rows = (await session.scalars(select(ProposalReadFailure))).all()

    return {
        row.number: FailedRead(row.tried_at.timestamp(), row.failures) for row in rows
    }


async def _check_read_only(proposal_folder: Path) -> bool:
    """Whether nobody may write to the proposal's folder. False when it cannot be
    checked."""
    try:
        mode = (await APath(proposal_folder).stat()).st_mode
    except OSError:
        return False

    return mode & 0o222 == 0


async def _check_gone(row: ProposalMeta) -> bool:
    """Whether the proposal's DAMNIT folder surely does not exist.

    The glob skips a folder it cannot read with no error, so its miss is no proof.
    """
    try:
        mode = (await (APath(row.path) / DAMNIT_PATH).stat()).st_mode
    except (FileNotFoundError, NotADirectoryError):
        return True
    except OSError:
        return False

    return not stat.S_ISDIR(mode)


async def _read_details(
    session: AsyncSession,
    mymdc: MyMdCClient,
    root: Path,
    number: ProposalNumber,
    folder: Path,
) -> None:
    try:
        try:
            details = await fetch_proposal_meta(mymdc, number, root)
        except _READ_ERRORS as error:
            await logger.awarning(
                "Could not read a proposal's details, so a later pass tries again"
                " after a wait",
                proposal=number,
                error=repr(error),
            )
            await _record_failed_read(session, number)
            return

        await _store_details(session, details, folder)
    except OperationalError:
        # Such as a locked database, which stops the whole pass
        raise
    except Exception:
        # A bug in one proposal's read or write must not stop every other proposal's.
        await logger.aexception(
            "An unexpected error stopped a proposal's read or write, so a later pass"
            " tries again after a wait",
            proposal=number,
        )
        await _record_failed_read(session, number)


async def _store_details(
    session: AsyncSession, details: ProposalMetaBase, folder: Path
) -> None:
    # The folder search found the folder, so the read checks none under it again.
    stored = details.model_copy()
    stored.damnit_path = str(folder)
    stored.damnit_paths_searched = [str(folder)]
    stored.damnit_path_last_check = utc_now()
    stored.proposal_read_only = await _check_read_only(Path(details.path))
    await upsert_proposal_meta(session, stored)
    await session.execute(
        delete(ProposalReadFailure).where(ProposalReadFailure.number == details.number)
    )
    await session.commit()


async def _record_failed_read(session: AsyncSession, number: ProposalNumber) -> None:
    # The commit below stores only the failure, never a write the failed read left.
    await session.rollback()
    failed = await session.get(ProposalReadFailure, number)
    failures = failed.failures + 1 if failed else 1
    await session.merge(
        ProposalReadFailure(number=number, tried_at=utc_now(), failures=failures)
    )
    await session.commit()


async def run_passes(
    root: Path, mymdc: MyMdCClient, sessions: async_sessionmaker[AsyncSession]
) -> None:
    """Run a pass every minute."""
    while True:
        now = time.time()
        try:
            await run_pass(root, mymdc, sessions, now)
        except OperationalError as error:
            # Such as "database is locked" while the API writes the same file.
            await logger.aerror(
                "A database error stopped the pass, so the next pass tries again",
                error=str(error),
            )
        await asyncio.sleep(max(0, now + _PASS_INTERVAL - time.time()))
