"""Values write into a `runs.sqlite` that DAMNIT created."""

import math
import sqlite3
import subprocess  # ruff: ignore[suspicious-subprocess-import]  # runs only a crashing writer, with fixed arguments
import sys
import time
from contextlib import closing

import pytest
from damnit.backend.db import DamnitDB, KeyValueMapping, ReducedData
from damnit.backend.db_migrations import latest_version
from damnit.backend.user_variables import UserEditableVariable
from damnit_web.damnit.writer import (
    Change,
    Conflict,
    Saved,
    UnknownRunError,
    UnknownVariableError,
    UnsupportedFormatError,
    is_editable,
    write_values,
)

PROPOSAL = 999001
MYMDC = "MyMdC"


@pytest.fixture
def database(tmp_path):
    """Runs 1 and 2, the user variable `sample_temp`, a computed `xgm_energy`, and
    a comment on run 1 a person typed in DAMNIT's GUI."""
    path = tmp_path / "runs.sqlite"
    with DamnitDB(path, create=True) as db:
        db.ensure_run(PROPOSAL, 1)
        db.ensure_run(PROPOSAL, 2)
        db.add_user_variable(
            UserEditableVariable("sample_temp", "Sample temperature", "number")
        )
        db.update_computed_variables({
            "xgm_energy": {
                "title": "XGM energy",
                "description": None,
                "attributes": None,
            }
        })
        db.set_variable(
            PROPOSAL, 1, "xgm_energy", ReducedData(1.5), provenance="context"
        )
        db.set_variable(
            PROPOSAL, 1, "comment", ReducedData("Beam lost"), provenance="manual-input"
        )

    return path


def read_row(path, run, name):
    with closing(sqlite3.connect(path)) as conn:
        return conn.execute(
            "SELECT value, provenance FROM run_variables"
            " WHERE proposal=? AND run=? AND name=?",
            (PROPOSAL, run, name),
        ).fetchone()


def read_format_version(path):
    # Not through DamnitDB, which migrates an older format as it opens the file.
    with closing(sqlite3.connect(path)) as conn:
        return int(KeyValueMapping(conn, "metameta")["data_format_version"])


def set_format_version(path, version):
    with DamnitDB(path) as db:
        db.metameta["data_format_version"] = version


def test_a_write_stores_the_value_with_its_provenance(database):
    changes = [Change(1, "comment", "Beam back", previous="Beam lost")]

    assert write_values(database, PROPOSAL, changes, provenance=MYMDC) == [
        Saved(1, "comment", "Beam back")
    ]
    assert read_row(database, 1, "comment") == ("Beam back", MYMDC)


def test_a_write_returns_the_value_as_sqlite_stored_it(database):
    changes = [Change(2, "sample_temp", math.nan, previous=None)]

    assert write_values(database, PROPOSAL, changes, provenance="manual-input") == [
        Saved(2, "sample_temp", None)
    ]


def test_a_stored_value_equal_to_the_new_one_counts_as_saved(database):
    changes = [Change(1, "comment", "Beam lost", previous="Beam on")]

    assert write_values(database, PROPOSAL, changes, provenance=MYMDC) == [
        Saved(1, "comment", "Beam lost")
    ]


def test_a_batch_with_an_unknown_run_raises_and_writes_nothing(database):
    changes = [
        Change(2, "comment", "Dark run", previous=None),
        Change(4, "comment", "Dark run", previous=None),
    ]

    with pytest.raises(UnknownRunError, match="No run 4 of proposal 999001"):
        write_values(database, PROPOSAL, changes, provenance=MYMDC)

    assert read_row(database, 2, "comment") is None


def test_a_batch_naming_a_computed_variable_raises_and_writes_nothing(database):
    changes = [
        Change(2, "comment", "Dark run", previous=None),
        Change(1, "xgm_energy", 2.0, previous=1.5),
    ]

    with pytest.raises(UnknownVariableError, match="'xgm_energy' is not a user"):
        write_values(database, PROPOSAL, changes, provenance=MYMDC)

    assert read_row(database, 2, "comment") is None
    assert read_row(database, 1, "xgm_energy") == (1.5, "context")


def test_a_value_changed_since_previous_is_a_conflict_and_the_other_runs_are_written(
    database,
):
    changes = [
        Change(1, "comment", "Beam back", previous="Beam on"),
        Change(2, "comment", "Dark run", previous=""),
    ]

    results = write_values(database, PROPOSAL, changes, provenance=MYMDC)

    assert results == [
        Conflict(1, "comment", stored="Beam lost"),
        Saved(2, "comment", stored="Dark run"),
    ]
    assert read_row(database, 1, "comment") == ("Beam lost", "manual-input")
    assert read_row(database, 2, "comment") == ("Dark run", MYMDC)


def test_a_proposal_s_first_comment_adds_the_comment_column_to_damnit_s_runs_view(
    tmp_path,
):
    path = tmp_path / "runs.sqlite"
    with DamnitDB(path, create=True) as db:
        db.ensure_run(PROPOSAL, 1)
    changes = [Change(1, "comment", "Beam back", previous=None)]

    assert write_values(path, PROPOSAL, changes, provenance=MYMDC) == [
        Saved(1, "comment", "Beam back")
    ]
    with closing(sqlite3.connect(path)) as conn:
        row = conn.execute("SELECT comment FROM runs WHERE run=1").fetchone()
    assert row == ("Beam back",)


def test_typed_text_converts_and_compares_with_the_stored_value_as_the_api_sent_it(
    database,
):
    with DamnitDB(database) as db:
        db.set_variable(
            PROPOSAL, 1, "sample_temp", ReducedData(math.inf), provenance="manual-input"
        )

    def as_api_text(name, stored):
        # The API sends an infinite number as its JavaScript text.
        return "Infinity" if stored == math.inf else stored

    results = write_values(
        database,
        PROPOSAL,
        [Change(1, "sample_temp", "21.5", previous="Infinity")],
        provenance="manual-input",
        convert=lambda db, name, text: float(text),
        stored_as=as_api_text,
    )

    assert results == [Saved(1, "sample_temp", 21.5)]
    assert read_row(database, 1, "sample_temp") == (21.5, "manual-input")


def test_a_database_an_older_damnit_wrote_raises_and_is_neither_written_nor_migrated(
    database,
):
    set_format_version(database, latest_version() - 1)
    changes = [Change(2, "comment", "Dark run", previous=None)]

    with pytest.raises(UnsupportedFormatError, match="is in format v"):
        write_values(database, PROPOSAL, changes, provenance=MYMDC)

    assert read_row(database, 2, "comment") is None
    assert read_format_version(database) == latest_version() - 1


def test_a_retry_of_typed_text_whose_first_write_landed_counts_as_saved(database):
    change = Change(1, "sample_temp", "inf", previous=None)

    def as_api_text(name, stored):
        return "Infinity" if stored == math.inf else stored

    def save():
        return write_values(
            database,
            PROPOSAL,
            [change],
            provenance="manual-input",
            convert=lambda db, name, text: float(text),
            stored_as=as_api_text,
        )

    # The first write lands, but its response is lost
    assert save() == [Saved(1, "sample_temp", "Infinity")]

    # The client sends it again
    assert save() == [Saved(1, "sample_temp", "Infinity")]


def test_text_that_convert_refuses_writes_nothing_in_the_batch(database):
    changes = [
        Change(2, "sample_temp", "3", previous=None),
        Change(1, "sample_temp", "warm", previous=None),
    ]

    with pytest.raises(ValueError, match="could not convert string to float"):
        write_values(
            database,
            PROPOSAL,
            changes,
            provenance="manual-input",
            convert=lambda db, name, text: float(text),
        )

    assert read_row(database, 2, "sample_temp") is None


def test_a_value_damnit_cannot_store_writes_nothing_in_the_batch(database):
    changes = [
        Change(2, "comment", "Dark run", previous=None),
        Change(1, "comment", ["Beam", "back"], previous="Beam lost"),
    ]

    with pytest.raises(TypeError, match="Unsupported type for database"):
        write_values(database, PROPOSAL, changes, provenance=MYMDC)

    assert read_row(database, 2, "comment") is None


def test_another_writer_waits_from_the_checks_until_the_write_commits(
    database, monkeypatch
):
    # No public hook runs between the lock and the checks, so the other writer goes
    # in at the name check's read of the user variables, before any compare.
    get_user_variables = DamnitDB.get_user_variables
    other_writes = []

    def read_then_write_from_another_connection(self, *args, **kwargs):
        user_variables = get_user_variables(self, *args, **kwargs)
        with closing(sqlite3.connect(database, timeout=0)) as other:
            try:
                with other:
                    other.execute(
                        "UPDATE run_variables SET value='Beam on' WHERE run=1"
                    )
                other_writes.append("landed")
            except sqlite3.OperationalError as err:
                other_writes.append(str(err))

        return user_variables

    monkeypatch.setattr(
        DamnitDB, "get_user_variables", read_then_write_from_another_connection
    )
    changes = [Change(1, "comment", "Beam back", previous="Beam lost")]

    assert write_values(database, PROPOSAL, changes, provenance=MYMDC) == [
        Saved(1, "comment", "Beam back")
    ]
    assert other_writes == ["database is locked"]
    assert read_row(database, 1, "comment") == ("Beam back", MYMDC)


def test_a_writer_holding_the_file_fails_a_write_within_its_busy_timeout(database):
    changes = [Change(2, "comment", "Dark run", previous=None)]

    with closing(sqlite3.connect(database, isolation_level=None)) as holder:
        # Not EXCLUSIVE, which also blocks the format read before the write.
        holder.execute("BEGIN IMMEDIATE")
        start = time.monotonic()
        with pytest.raises(sqlite3.OperationalError, match="database is locked"):
            write_values(
                database, PROPOSAL, changes, provenance=MYMDC, busy_timeout=0.2
            )

        # DamnitDB opens the file with a 30 s timeout.
        assert time.monotonic() - start < 2


def test_a_writable_database_in_the_pinned_format_is_editable(database):
    assert is_editable(database) is True


def test_a_database_a_writer_crashed_in_mid_commit_stays_editable(database):
    # One commit, where `ensure_run` commits each run, 1.2 s for these.
    with DamnitDB(database) as db, db.conn:
        db.conn.executemany(
            "INSERT INTO run_info (proposal, run, added_at) VALUES (?, ?, 0)",
            [(PROPOSAL, run) for run in range(3, 2000)],
        )

    # A small page cache spills the change into the file before the exit.
    crash = (
        "import os, sqlite3, sys\n"
        "conn = sqlite3.connect(sys.argv[1], isolation_level=None)\n"
        "conn.execute('PRAGMA cache_size=1')\n"
        "conn.execute('BEGIN')\n"
        "conn.execute('UPDATE run_info SET start_time=1')\n"
        "os._exit(0)\n"
    )
    subprocess.run([sys.executable, "-c", crash, database], check=True)  # ruff: ignore[subprocess-without-shell-equals-true]  # this test's own script
    assert database.with_name("runs.sqlite-journal").exists()

    assert is_editable(database) is True


def test_a_read_only_database_file_is_not_editable(database):
    database.chmod(0o444)

    assert is_editable(database) is False


def test_a_database_a_newer_damnit_wrote_is_not_editable(database):
    set_format_version(database, latest_version() + 1)

    assert is_editable(database) is False


def test_a_database_an_older_damnit_wrote_is_not_editable_and_is_not_migrated(
    database,
):
    set_format_version(database, latest_version() - 1)

    assert is_editable(database) is False
    assert read_format_version(database) == latest_version() - 1
