"""Save a value a person typed into a proposal's `runs.sqlite`, as the GUI does."""

import asyncio
import sqlite3
from dataclasses import dataclass

import numpy as np
from damnit_web.damnit import writer

from .. import get_logger
from ..shared.errors import (
    DataUnavailableError,
    ForbiddenError,
    InvalidInputError,
    NotFoundError,
)
from .serialization import serialize
from .session import DatabaseSessionManager, get_lock
from .types import DamnitRun

logger = get_logger()

LOCKED_ATTEMPTS = 15
LOCKED_PAUSE = 1  # s
BUSY_TIMEOUT = 1  # s


async def is_editable(proposal) -> bool:
    """Whether this API can save into the proposal's `runs.sqlite`."""
    path = DatabaseSessionManager(proposal).path
    # In a thread, so a stalled GPFS stat blocks no other request.
    return await asyncio.to_thread(writer.is_editable, path)


async def save_comment(proposal, run_id, text, *, previous) -> writer.Conflict | None:
    """Write the run's comment unless it is no longer `previous`.

    `run_id` is the run's (proposal, run) pair. Raises `DataUnavailableError` when
    the database is still locked after LOCKED_ATTEMPTS tries.
    """
    return await _save(proposal, run_id, "comment", text, previous, None)


@dataclass(frozen=True)
class Saved:
    """A save that landed, with the value stored as the API sends it."""

    stored: object


async def save_variable(
    proposal, run_id, name, text, *, previous
) -> writer.Conflict | Saved:
    """Write a user variable from its typed text unless it is no longer `previous`.

    Raises InvalidInputError for a name that is not a user variable, or for
    text that its type does not parse, and `DataUnavailableError` when the
    database is still locked after LOCKED_ATTEMPTS tries.
    """
    # The comment saves through `save_comment`, even where a user variable has its name.
    if name == "comment":
        msg = f"{name!r} is not a user variable"
        raise InvalidInputError(msg)

    parsed = []

    # The response carries DAMNIT's parse, so the client keeps no parse of its own.
    def convert(db, name, text):
        value = _as_user_variable(db, name, text)
        parsed.append(value)
        return value

    conflict = await _save(proposal, run_id, name, text, previous, convert)
    if conflict is not None:
        return conflict

    return Saved(_as_sent(name, _as_stored(parsed[-1])))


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
            stored_as=_as_sent,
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
    if text is None or text == "":
        return None

    variable = db.get_user_variables()[name]
    try:
        value = variable.get_type_class().parse(text)
    except ValueError as err:
        kind = variable.variable_type
        article = "an" if kind[0] in "aeiou" else "a"
        msg = f"{text!r} is not {article} {kind}"
        raise InvalidInputError(msg) from err

    # SQLite stores a NaN as NULL, so a retry compares with the value it reads.
    if isinstance(value, float) and np.isnan(value):
        return None
    # SQLite holds an integer in 64 bits, and raises OverflowError past them.
    if isinstance(value, int) and not -(2**63) <= value < 2**63:
        msg = f"{text!r} is too large for an integer"
        raise InvalidInputError(msg)

    return value


def _as_stored(value):
    # SQLite stores a bool as 0 or 1, which a read then sends.
    if isinstance(value, bool):
        return int(value)

    return value


def _as_sent(name, stored):
    # The edit sends back the value it started from as the API sent it, such
    # as an infinite number as its JavaScript text.
    if stored is None:
        return None

    value, _ = serialize(stored, dtype=DamnitRun.get_dtype(name, {"value": stored}))

    return value
