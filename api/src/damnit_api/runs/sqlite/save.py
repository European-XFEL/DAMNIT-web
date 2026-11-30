"""Save a value a person typed into a proposal's `runs.sqlite`, as the GUI does."""

import asyncio
import sqlite3

from damnit_web.damnit import writer

from ... import get_logger
from ...shared.errors import (
    DataUnavailableError,
    ForbiddenError,
    InvalidInputError,
    NotFoundError,
)
from .session import DatabaseSessionManager, get_lock

logger = get_logger()

LOCKED_ATTEMPTS = 15
LOCKED_PAUSE = 1  # s
BUSY_TIMEOUT = 1  # s


async def save_value(
    proposal, run_id, name, value, *, previous
) -> writer.Conflict | None:
    """Write `value` unless the stored value is no longer `previous`.

    `run_id` is the run's (proposal, run) pair. Raises `DataUnavailableError` when
    the database is still locked after LOCKED_ATTEMPTS tries.
    """
    # Each attempt holds the lock every read of the proposal takes, so once DamnitDB
    # has opened the file, it waits BUSY_TIMEOUT only on a writer, then tries again.
    attempt = 1
    while True:
        try:
            return await _save_once(proposal, run_id, name, value, previous)
        except sqlite3.OperationalError as exc:
            if "database is locked" not in str(exc):
                raise

            if attempt == LOCKED_ATTEMPTS:
                await logger.awarning(
                    "Database locked on every attempt, not saved",
                    proposal=proposal,
                    run=run_id,
                    name=name,
                    attempts=LOCKED_ATTEMPTS,
                )
                msg = (
                    f"The database of proposal {proposal} stayed busy,"
                    " so nothing was saved."
                )
                raise DataUnavailableError(msg) from exc

            await logger.awarning(
                "Database locked, saving again",
                proposal=proposal,
                run=run_id,
                name=name,
                attempt=attempt,
            )
            await asyncio.sleep(LOCKED_PAUSE)
            attempt += 1


async def _save_once(proposal, run_id, name, value, previous):
    # Taken per attempt, so reads of the proposal go on between attempts.
    async with get_lock(proposal):
        write = asyncio.ensure_future(
            asyncio.to_thread(
                _write,
                DatabaseSessionManager(proposal).path,
                run_id,
                name,
                value,
                previous,
            )
        )
        try:
            return await asyncio.shield(write)
        except asyncio.CancelledError:
            # A cancel leaves the thread writing, and no read may overlap it.
            await asyncio.wait({write})
            raise


def _write(path, run_id, name, value, previous):
    proposal, run = run_id
    # The library's messages name the file's path, which a client never sees.
    try:
        conflicts = writer.write_values(
            path,
            proposal,
            [writer.Change(run, name, value, previous)],
            provenance="manual-input",
            busy_timeout=BUSY_TIMEOUT,
        )
    except writer.UnknownRunError as err:
        msg = f"No run {run} of proposal {proposal} in this database"
        raise NotFoundError(msg) from err
    except writer.UnknownVariableError as err:
        msg = f"{name!r} is not a user variable"
        raise InvalidInputError(msg) from err
    except writer.UnsupportedFormatError as err:
        msg = "This proposal cannot be edited here."
        raise ForbiddenError(msg) from err

    return conflicts[0] if conflicts else None
