"""Save a value a person typed into a proposal's `runs.sqlite`, as the GUI does."""

import asyncio
import sqlite3

from damnit_web.damnit import writer

from .. import get_logger
from ..shared.errors import (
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


async def save_comment(proposal, run_id, text, *, previous) -> writer.Conflict | None:
    """Write the run's comment unless it is no longer `previous`.

    `run_id` is the run's (proposal, run) pair. Raises `DataUnavailableError` when
    the database is still locked after LOCKED_ATTEMPTS tries.
    """
    return await _save(proposal, run_id, "comment", text, previous, None)


async def save_variable(
    proposal, run_id, name, text, *, previous
) -> writer.Conflict | None:
    """Write a user variable from its typed text unless it is no longer `previous`.

    Raises InvalidInputError for a name that is not a user variable, or for
    text that its type does not parse, and `DataUnavailableError` when the
    database is still locked after LOCKED_ATTEMPTS tries.
    """
    return await _save(proposal, run_id, name, text, previous, _as_user_variable)


async def _save(proposal, run_id, name, text, previous, convert):
    # Each attempt holds the lock every read of the proposal takes, so once DamnitDB
    # has opened the file, it waits BUSY_TIMEOUT only on a writer, then tries again.
    attempt = 1
    while True:
        try:
            return await _save_once(proposal, run_id, name, text, previous, convert)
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


async def _save_once(proposal, run_id, name, text, previous, convert):
    # Taken per attempt, so reads of the proposal go on between attempts.
    async with get_lock(proposal):
        write = asyncio.ensure_future(
            asyncio.to_thread(
                _write,
                DatabaseSessionManager(proposal).path,
                run_id,
                name,
                text,
                previous,
                convert,
            )
        )
        try:
            return await asyncio.shield(write)
        except asyncio.CancelledError:
            # A cancel leaves the thread writing, and no read may overlap it.
            await asyncio.wait({write})
            raise


def _write(path, run_id, name, text, previous, convert):
    proposal, run = run_id
    # The library's messages name the file's path, which a client never sees.
    try:
        conflicts = writer.write_values(
            path,
            proposal,
            [writer.Change(run, name, text, previous)],
            provenance="manual-input",
            busy_timeout=BUSY_TIMEOUT,
            convert=convert,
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


def _as_user_variable(db, name, text):
    # The comment saves through `save_comment`, even where a user variable has its name.
    if name == "comment":
        msg = f"{name!r} is not a user variable"
        raise InvalidInputError(msg)

    if text is None or text == "":
        return None

    variable = db.get_user_variables()[name]
    try:
        return variable.get_type_class().parse(text)
    except ValueError as err:
        msg = f"{text!r} is not a {variable.variable_type}"
        raise InvalidInputError(msg) from err
