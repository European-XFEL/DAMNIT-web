import asyncio
import importlib
import multiprocessing
import shutil
import sqlite3
from contextlib import closing

import pytest
from damnit_web_databases import views
from damnit_web_databases.migrate import ForeignKeyError
from damnit_web_databases.views.migrate import MIGRATIONS

# The package's `migrate` function shadows the submodule of that name.
migrate_module = importlib.import_module("damnit_web_databases.views.migrate")

REBUILD_VIEW = """
from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade():
    with op.batch_alter_table("view", recreate="always"):
        pass
"""

REBUILD_BOTH_VIEW_TABLES = """
from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade():
    for table in ("view", "view_change"):
        with op.batch_alter_table(table, recreate="always"):
            pass
"""

DELETE_USERS = """
from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade():
    op.execute("DELETE FROM user")
    op.execute("CREATE TABLE marker (id INTEGER)")
"""


def _migrate_after(barrier, path):
    barrier.wait()
    asyncio.run(views.migrate(path))


def _execute(path, sql):
    with closing(sqlite3.connect(path)) as connection:
        return connection.execute(sql).fetchall()


def _write_view_with_change(path):
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute("INSERT INTO user VALUES ('jdoe', 'Jane Doe')")
        connection.execute(
            "INSERT INTO view (id, proposal_number, kind, name, created_by, shared,"
            " is_default, layout, layout_version)"
            " VALUES ('abcdefgh', 6996, 'table', 'All runs', 'jdoe', 1, 1, '{}', 1)"
        )
        connection.execute(
            "INSERT INTO view_change (view_id, changed_by, patch, before)"
            " VALUES ('abcdefgh', 'jdoe', '{\"columnSizing\": {\"run\": 80}}',"
            ' \'{"columnSizing": {"run": null}}\')'
        )


@pytest.fixture
def migrations(tmp_path, monkeypatch):
    """A copy of the migrations, so a test can add a throwaway one."""
    folder = tmp_path / "migrations"
    shutil.copytree(MIGRATIONS, folder)
    monkeypatch.setattr(migrate_module, "MIGRATIONS", folder)

    return folder


def test_two_processes_on_a_fresh_file_apply_each_migration_once(tmp_path):
    path = tmp_path / "views.sqlite"
    context = multiprocessing.get_context("spawn")
    barrier = context.Barrier(2)
    processes = [
        context.Process(target=_migrate_after, args=(barrier, path)) for _ in range(2)
    ]

    for process in processes:
        process.start()
    try:
        for process in processes:
            process.join(timeout=60)
    finally:
        for process in processes:
            if process.is_alive():
                process.terminate()
                process.join()

    assert [process.exitcode for process in processes] == [0, 0]
    assert _execute(path, "SELECT version_num FROM alembic_version") == [("0001",)]


@pytest.mark.asyncio
async def test_a_rebuild_of_view_keeps_every_change_row(tmp_path, migrations):
    path = tmp_path / "views.sqlite"
    await views.migrate(path)
    _write_view_with_change(path)

    (migrations / "versions" / "0002_rebuild.py").write_text(REBUILD_VIEW)
    await views.migrate(path)

    assert _execute(path, "SELECT view_id, changed_by FROM view_change") == [
        ("abcdefgh", "jdoe")
    ]


@pytest.mark.asyncio
async def test_a_rebuild_of_view_keeps_the_layout_json_check(tmp_path, migrations):
    path = tmp_path / "views.sqlite"
    await views.migrate(path)
    _write_view_with_change(path)

    (migrations / "versions" / "0002_rebuild.py").write_text(REBUILD_VIEW)
    await views.migrate(path)

    with pytest.raises(sqlite3.IntegrityError, match="layout_is_json"):
        _execute(path, "UPDATE view SET layout = 'not json'")


@pytest.mark.asyncio
async def test_a_rebuild_keeps_every_foreign_key_action(tmp_path, migrations):
    path = tmp_path / "views.sqlite"
    await views.migrate(path)

    (migrations / "versions" / "0002_rebuild.py").write_text(REBUILD_BOTH_VIEW_TABLES)
    await views.migrate(path)

    actions = {
        (table, row[3], row[5], row[6])
        for table in ("view", "view_change")
        for row in _execute(path, f"PRAGMA foreign_key_list({table})")
    }
    assert actions == {
        ("view", "created_by", "CASCADE", "SET NULL"),
        ("view_change", "view_id", "NO ACTION", "CASCADE"),
        ("view_change", "changed_by", "CASCADE", "SET NULL"),
    }


@pytest.mark.asyncio
async def test_a_migration_that_breaks_a_foreign_key_is_rolled_back(
    tmp_path, migrations
):
    path = tmp_path / "views.sqlite"
    await views.migrate(path)
    _write_view_with_change(path)

    (migrations / "versions" / "0002_delete_users.py").write_text(DELETE_USERS)
    with pytest.raises(ForeignKeyError, match="migration broke foreign keys"):
        await views.migrate(path)

    assert _execute(path, "SELECT version_num FROM alembic_version") == [("0001",)]
    assert _execute(path, "SELECT username FROM user") == [("jdoe",)]
    assert _execute(path, "SELECT name FROM sqlite_master WHERE name = 'marker'") == []


@pytest.mark.asyncio
async def test_a_migration_ignores_a_bad_row_already_in_the_file(tmp_path, migrations):
    path = tmp_path / "views.sqlite"
    await views.migrate(path)
    # The sqlite3 CLI and module leave foreign keys off, as for a fix by hand.
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute(
            "INSERT INTO view (id, proposal_number, kind, name, created_by, shared,"
            " layout, layout_version)"
            " VALUES ('abcdefgh', 6996, 'table', 'All runs', 'ghost', 1, '{}', 1)"
        )

    (migrations / "versions" / "0002_rebuild.py").write_text(REBUILD_VIEW)
    await views.migrate(path)

    assert _execute(path, "SELECT version_num FROM alembic_version") == [("0002",)]
    assert _execute(path, "SELECT created_by FROM view") == [("ghost",)]


@pytest.mark.asyncio
async def test_a_proposal_has_one_default_view_of_each_kind(tmp_path):
    path = tmp_path / "views.sqlite"
    await views.migrate(path)
    insert = (
        "INSERT INTO view (id, proposal_number, kind, name, shared, is_default,"
        " layout, layout_version) VALUES (?, 6996, ?, 'All runs', 1, 1, '{}', 1)"
    )
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute(insert, ("abcdefgh", "table"))
        connection.execute(insert, ("ijklmnop", "plot"))

        with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
            connection.execute(insert, ("qrstuvwx", "table"))

    assert _execute(path, "SELECT id, kind FROM view ORDER BY id") == [
        ("abcdefgh", "table"),
        ("ijklmnop", "plot"),
    ]


@pytest.mark.asyncio
async def test_a_deleted_change_leaves_its_id_unused(tmp_path):
    path = tmp_path / "views.sqlite"
    await views.migrate(path)
    _write_view_with_change(path)
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute("DELETE FROM view_change")
        connection.execute(
            "INSERT INTO view_change (view_id, changed_by, patch, before)"
            " VALUES ('abcdefgh', 'jdoe', '{}', '{}')"
        )

    assert _execute(path, "SELECT id FROM view_change") == [(2,)]


@pytest.mark.asyncio
async def test_foreign_keys_are_on_after_a_migration(tmp_path):
    async with (
        views.open_engine(tmp_path / "views.sqlite") as engine,
        engine.connect() as connection,
    ):
        result = await connection.exec_driver_sql("PRAGMA foreign_keys")

        assert result.scalar() == 1
