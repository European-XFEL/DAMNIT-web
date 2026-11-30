"""A typed value saves into a copy of a mock proposal's `runs.sqlite`."""

import asyncio
import shutil
import sqlite3
from contextlib import closing

import pytest
from damnit.backend.db import DamnitDB, ReducedData
from damnit.backend.user_variables import UserEditableVariable
from damnit_web.damnit.writer import Conflict
from structlog.testing import capture_logs

from damnit_api.runs.services import is_editable, save_comment, save_variable
from damnit_api.runs.session import get_lock
from damnit_api.shared.errors import (
    DataUnavailableError,
    InvalidInputError,
    NotFoundError,
)
from damnit_api.shared.settings import settings

from ..conftest import ALL_VALUE_TYPES_DIR

pytestmark = pytest.mark.asyncio

PROPOSAL = 999001
RUN_1 = (PROPOSAL, 1)


@pytest.fixture
def damnit_dir(tmp_path, monkeypatch):
    """A copy of the mock proposal served in local mode.

    Its run 1 has a comment, and it has one user variable, a number.
    """
    damnit_dir = tmp_path / "damnit"
    shutil.copytree(ALL_VALUE_TYPES_DIR, damnit_dir)
    with DamnitDB.from_dir(damnit_dir) as db:
        db.set_variable(
            PROPOSAL, 1, "comment", ReducedData("Beam lost"), provenance="manual-input"
        )
        db.add_user_variable(
            UserEditableVariable("sample_temp", "Sample temperature", "number")
        )

    monkeypatch.setattr(settings, "damnit_path", damnit_dir)
    return damnit_dir


def read_row(damnit_dir, run_id, name):
    with closing(sqlite3.connect(damnit_dir / "runs.sqlite")) as conn:
        return conn.execute(
            "SELECT value, provenance FROM run_variables"
            " WHERE proposal=? AND run=? AND name=?",
            (*run_id, name),
        ).fetchone()


async def test_a_save_writes_the_value_as_manual_input(damnit_dir):
    result = await save_comment(str(PROPOSAL), RUN_1, "Beam back", previous="Beam lost")

    assert result is None
    assert read_row(damnit_dir, RUN_1, "comment") == ("Beam back", "manual-input")


async def test_a_save_from_a_stale_value_writes_nothing_and_returns_the_stored_one(
    damnit_dir,
):
    result = await save_comment(str(PROPOSAL), RUN_1, "Beam back", previous="Beam on")

    assert result == Conflict(1, "comment", "Beam lost")
    assert read_row(damnit_dir, RUN_1, "comment") == ("Beam lost", "manual-input")


async def test_a_save_that_finds_the_database_locked_lands_on_a_retry(
    damnit_dir, monkeypatch
):
    monkeypatch.setattr("damnit_api.runs.services.LOCKED_PAUSE", 0)

    async def locked_out_once(logs):
        retry = "Database locked, saving again"
        # capture_logs sets no event to wait on, so this polls under a timeout.
        while not any(log["event"] == retry for log in logs):  # ruff: ignore[async-busy-wait]
            await asyncio.sleep(0.05)

    with (
        capture_logs() as logs,
        closing(sqlite3.connect(damnit_dir / "runs.sqlite")) as writer,
    ):
        writer.execute("BEGIN IMMEDIATE")
        save = asyncio.create_task(
            save_comment(str(PROPOSAL), RUN_1, "Beam back", previous="Beam lost")
        )
        await asyncio.wait_for(locked_out_once(logs), timeout=10)
        writer.rollback()

    assert await save is None
    assert read_row(damnit_dir, RUN_1, "comment") == ("Beam back", "manual-input")


async def test_a_save_locked_out_on_every_attempt_writes_nothing_and_says_so(
    damnit_dir, monkeypatch
):
    monkeypatch.setattr("damnit_api.runs.services.LOCKED_ATTEMPTS", 2)
    monkeypatch.setattr("damnit_api.runs.services.LOCKED_PAUSE", 0)
    monkeypatch.setattr("damnit_api.runs.services.BUSY_TIMEOUT", 0)

    with closing(sqlite3.connect(damnit_dir / "runs.sqlite")) as writer:
        writer.execute("BEGIN IMMEDIATE")
        with pytest.raises(DataUnavailableError, match="stayed busy"):
            await save_comment(str(PROPOSAL), RUN_1, "Beam back", previous="Beam lost")
        writer.rollback()

    assert read_row(damnit_dir, RUN_1, "comment") == ("Beam lost", "manual-input")


async def test_a_cancelled_save_holds_the_proposal_lock_until_its_write_ends(
    damnit_dir,
):
    lock = get_lock(str(PROPOSAL))

    async def locked():
        # asyncio.Lock sets no event when taken, so this polls under a timeout.
        while not lock.locked():  # ruff: ignore[async-busy-wait]
            await asyncio.sleep(0)

    with closing(sqlite3.connect(damnit_dir / "runs.sqlite")) as writer:
        writer.execute("BEGIN IMMEDIATE")
        save = asyncio.create_task(
            save_comment(str(PROPOSAL), RUN_1, "Beam back", previous="Beam lost")
        )
        await asyncio.wait_for(locked(), timeout=10)
        save.cancel()
        # Under BUSY_TIMEOUT, so the write still waits on the held database.
        ended, _ = await asyncio.wait({save}, timeout=0.2)

        assert not ended
        assert lock.locked()

        writer.rollback()

    with pytest.raises(asyncio.CancelledError):
        await save
    assert not lock.locked()


async def test_a_read_goes_on_while_a_save_waits_on_a_busy_file(damnit_dir):
    async def save_waiting():
        # Nothing outside shows a save waiting, so this polls its lock.
        while not get_lock(str(PROPOSAL)).locked():  # ruff: ignore[async-busy-wait]
            await asyncio.sleep(0.05)

    with closing(sqlite3.connect(damnit_dir / "runs.sqlite")) as writer:
        writer.execute("BEGIN IMMEDIATE")
        save = asyncio.create_task(
            save_comment(str(PROPOSAL), RUN_1, "Beam back", previous="Beam lost")
        )
        await asyncio.wait_for(save_waiting(), timeout=5)

        assert await asyncio.wait_for(is_editable(str(PROPOSAL)), timeout=5) is True
        writer.rollback()

    assert await save is None


async def test_a_user_variable_saves_its_text_as_its_type(damnit_dir):
    result = await save_variable(
        str(PROPOSAL), RUN_1, "sample_temp", "21.5", previous=None
    )

    assert result is None
    assert read_row(damnit_dir, RUN_1, "sample_temp") == (21.5, "manual-input")


async def test_an_infinite_value_saves_over_from_the_text_the_api_sent(damnit_dir):
    await save_variable(str(PROPOSAL), RUN_1, "sample_temp", "inf", previous=None)

    result = await save_variable(
        str(PROPOSAL), RUN_1, "sample_temp", "21.5", previous="Infinity"
    )

    assert result is None
    assert read_row(damnit_dir, RUN_1, "sample_temp") == (21.5, "manual-input")


async def test_a_retry_of_a_nan_save_that_already_landed_reads_as_saved(damnit_dir):
    await save_variable(str(PROPOSAL), RUN_1, "sample_temp", "21.5", previous=None)
    await save_variable(str(PROPOSAL), RUN_1, "sample_temp", "nan", previous=21.5)

    result = await save_variable(
        str(PROPOSAL), RUN_1, "sample_temp", "nan", previous=21.5
    )

    assert result is None


async def test_an_integer_past_64_bits_is_refused(damnit_dir):
    with DamnitDB.from_dir(damnit_dir) as db:
        db.add_user_variable(UserEditableVariable("n_shots", "Shots", "integer"))

    with pytest.raises(InvalidInputError, match="is too large for an integer"):
        await save_variable(
            str(PROPOSAL), RUN_1, "n_shots", "99999999999999999999", previous=None
        )


async def test_a_computed_variable_is_refused(damnit_dir):
    with pytest.raises(InvalidInputError, match="'n_trains' is not a user variable"):
        await save_variable(str(PROPOSAL), RUN_1, "n_trains", "5", previous=None)


async def test_text_the_variable_type_cannot_parse_is_refused(damnit_dir):
    with pytest.raises(InvalidInputError, match="'warm' is not a number"):
        await save_variable(str(PROPOSAL), RUN_1, "sample_temp", "warm", previous=None)

    assert read_row(damnit_dir, RUN_1, "sample_temp") is None


async def test_a_save_for_a_run_the_database_lacks_is_refused(damnit_dir):
    with pytest.raises(NotFoundError, match="No run 4 of proposal 999001"):
        await save_comment(str(PROPOSAL), (PROPOSAL, 4), "Dark run", previous=None)

    assert read_row(damnit_dir, (PROPOSAL, 4), "comment") is None


async def test_a_writable_database_in_the_pinned_format_is_editable(damnit_dir):
    assert await is_editable(str(PROPOSAL)) is True


async def test_a_read_only_database_file_is_not_editable(damnit_dir):
    (damnit_dir / "runs.sqlite").chmod(0o444)

    assert await is_editable(str(PROPOSAL)) is False


async def test_a_database_a_newer_damnit_wrote_is_not_editable(damnit_dir):
    with closing(sqlite3.connect(damnit_dir / "runs.sqlite")) as conn, conn:
        conn.execute("UPDATE metameta SET value = 5 WHERE key = 'data_format_version'")

    assert await is_editable(str(PROPOSAL)) is False


async def test_a_database_an_older_damnit_wrote_is_not_editable(damnit_dir):
    with closing(sqlite3.connect(damnit_dir / "runs.sqlite")) as conn, conn:
        conn.execute("UPDATE metameta SET value = 3 WHERE key = 'data_format_version'")

    assert await is_editable(str(PROPOSAL)) is False
