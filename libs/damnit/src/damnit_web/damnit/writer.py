"""Write values into a proposal's `runs.sqlite` through DAMNIT's own `DamnitDB`."""

import os
import sqlite3
from collections.abc import Callable, Sequence
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from damnit.backend.db import DamnitDB, KeyValueMapping, ReducedData
from damnit.backend.db_migrations import latest_version


@dataclass(frozen=True)
class Change:
    """A run's new value, and the value its writer started from.

    `value` is the typed text when the caller passes `convert` to `write_values`.
    """

    run: int
    name: str
    value: object
    previous: object


@dataclass(frozen=True)
class Conflict:
    """The value stored now, which changed since the writer read `previous`."""

    run: int
    name: str
    stored: object


@dataclass(frozen=True)
class Saved:
    """The value stored now, which the change wrote or found already there."""

    run: int
    name: str
    stored: object


class UnknownRunError(LookupError):
    """A change names a run the database does not hold."""


class UnknownVariableError(LookupError):
    """A change names neither a user variable nor the comment."""


class UnsupportedFormatError(RuntimeError):
    """The database is in another format than the pinned DAMNIT's latest."""


def write_values(
    path: Path | str,
    proposal: int,
    changes: Sequence[Change],
    *,
    provenance: str,
    busy_timeout: float = 30,
    convert: Callable[[DamnitDB, str, Any], object] | None = None,
    stored_as: Callable[[str, Any], object] | None = None,
) -> list[Conflict | Saved]:
    """Write each change whose stored value is still its `previous`.

    The batch opens the file once and writes in one transaction. A conflict
    skips only its own change, and an error writes nothing.

    Args:
        path: The proposal's `runs.sqlite`.
        proposal: The proposal number its runs are stored under.
        changes: The values to write.
        provenance: The source DAMNIT stores beside each value.
        busy_timeout: How long to wait on a file another writer holds, in s.
        convert: Turns a change's value into the value to store, from the
            database, the variable's name and the value.
        stored_as: Shapes a stored value, from the variable's name and the
            value, before it is compared with `previous` or returned.

    Returns:
        One result per change, in the order of `changes`: the value read back
        after the write, or the conflict that left it unwritten. A stored value
        equal to the new one counts as saved.

    Raises:
        UnsupportedFormatError: The file is in an older or a newer format, which
            `DamnitDB` would migrate or does not know. Nothing is written then.
        UnknownRunError: A change's run is not in the database. Nothing is
            written then.
        UnknownVariableError: A change names neither a user variable nor
            `comment`, such as a computed variable. Nothing is written then.
        Exception: Any error `convert` or DAMNIT raises, such as a `TypeError`
            for a value DAMNIT cannot store. Nothing is written then either.
    """
    path = Path(path)
    version = _read_format_version(path, busy_timeout)
    if version != latest_version():
        msg = f"{path} is in format v{version}, not v{latest_version()}"
        raise UnsupportedFormatError(msg)

    with DamnitDB(path) as db:
        # Else each `with conn:` inside DAMNIT's `set_variable` commits, and
        # frees the lock `_write` takes before its checks.
        db.conn.autocommit = True
        db.conn.execute(f"PRAGMA busy_timeout = {int(busy_timeout * 1000)}")

        return _write(db, path, proposal, changes, provenance, convert, stored_as)


def _check_runs(conn, path, proposal, changes):
    # DAMNIT's `set_variable` adds a run it does not know.
    rows = conn.execute("SELECT run FROM run_info WHERE proposal=?", (proposal,))
    known = {row["run"] for row in rows}
    for change in changes:
        if change.run not in known:
            msg = f"No run {change.run} of proposal {proposal} in {path}"
            raise UnknownRunError(msg)


def _check_names(db, path, changes):
    # A computed variable's value goes at the next reprocess, and a new name
    # adds a column to DAMNIT's `runs` view for good.
    editable = {*db.get_user_variables(), "comment"}
    for change in changes:
        if change.name not in editable:
            msg = f"{change.name!r} is not a user variable or the comment in {path}"
            raise UnknownVariableError(msg)


def _write(db, path, proposal, changes, provenance, convert, stored_as):
    # One lock from the checks until the COMMIT, so no writer slips in, and one
    # commit, which is most of a write's time on GPFS.
    db.conn.execute("BEGIN IMMEDIATE")
    try:
        _check_runs(db.conn, path, proposal, changes)
        _check_names(db, path, changes)
        values = [
            change.value if convert is None else convert(db, change.name, change.value)
            for change in changes
        ]
        new_names = _read_names_once(db, changes)

        results = [
            _compare_and_set(db, proposal, change, value, provenance, stored_as)
            for change, value in zip(changes, values, strict=True)
        ]

        # The read names hold the new ones whether or not a change wrote them.
        del db.variable_names
        if new_names:
            db.update_views()
    except Exception:
        db.conn.execute("ROLLBACK")
        raise

    db.conn.execute("COMMIT")

    return results


def _read_names_once(db, changes):
    # DAMNIT's `set_variables` scans every stored value for the names on each
    # call, 14 ms on the largest proposal. Under the lock only the batch adds one.
    names = set(db.variable_names())
    new = {change.name for change in changes} - names
    db.variable_names = lambda: [*names, *new]

    return new


def _compare_and_set(db, proposal, change, value, provenance, stored_as):
    stored = _read_stored(db.conn, proposal, change.run, change.name)
    shown = _shown(stored_as, change.name, stored)
    # Such as a retry whose first write landed, but whose response was lost.
    if same_value(stored, value):
        return Saved(change.run, change.name, shown)

    if not same_value(shown, change.previous):
        return Conflict(change.run, change.name, shown)

    db.set_variable(
        proposal, change.run, change.name, ReducedData(value), provenance=provenance
    )

    # SQLite stores some values in another form, such as a NaN as NULL.
    stored = _read_stored(db.conn, proposal, change.run, change.name)

    return Saved(change.run, change.name, _shown(stored_as, change.name, stored))


def _shown(stored_as, name, stored):
    return stored if stored_as is None else stored_as(name, stored)


def _read_stored(conn, proposal, run, name):
    row = conn.execute(
        "SELECT value FROM run_variables WHERE proposal=? AND run=? AND name=?"
        " ORDER BY version DESC LIMIT 1",
        (proposal, run, name),
    ).fetchone()

    return None if row is None else row["value"]


def is_editable(path: Path | str) -> bool:
    """Whether `write_values` may write into the `runs.sqlite` at `path`.

    It writes the file and its folder, where SQLite keeps its journal. Only the
    pinned DAMNIT's format is editable: it may not know a newer one, and opening
    an older one migrates it.

    Raises:
        sqlite3.DatabaseError: The file is not a SQLite database, or a writer
            holds it past 5 s.
    """
    path = Path(path)
    if not (os.access(path, os.W_OK) and os.access(path.parent, os.W_OK)):
        return False

    return _read_format_version(path) == latest_version()


def _read_format_version(path, busy_timeout=5.0):
    # Not through DamnitDB, which migrates an older format as it opens the file.
    if not path.exists():
        raise FileNotFoundError(path)

    # Not mode=ro, which cannot roll back the journal a crashed writer left.
    uri = f"{path.absolute().as_uri()}?mode=rw"
    with closing(sqlite3.connect(uri, uri=True, timeout=busy_timeout)) as conn:
        has_table = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='metameta'"
        ).fetchone()
        if has_table is None:
            return 0

        return int(KeyValueMapping(conn, "metameta").get("data_format_version", 0))


def same_value(stored, previous) -> bool:
    """An empty text and no value at all read the same in the table."""
    return (stored if stored != "" else None) == (previous if previous != "" else None)
