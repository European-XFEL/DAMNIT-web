"""The runner of a database file's Alembic migrations.

The databases share the Alembic env in `alembic/`. Each keeps its revisions
in its own `migrations/versions/`, beside its code.
"""

from collections import Counter
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import Connection
from sqlalchemy.ext.asyncio import create_async_engine

# A second process that starts during a slow migration waits for it, not fails.
# Request connections keep sqlite3's 5 s.
_MIGRATION_LOCK_WAIT = 60  # s

_ALEMBIC_ENV = Path(__file__).parent / "alembic"


class ForeignKeyError(RuntimeError):
    pass


async def migrate(path: Path, migrations: Path) -> None:
    """Bring the file at `path` up to the newest of `migrations`, creating it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    # Not a request engine: with foreign keys on, a table rebuild would delete
    # the rows that point at it through ON DELETE CASCADE.
    engine = create_async_engine(
        f"sqlite+aiosqlite:///{path}", connect_args={"timeout": _MIGRATION_LOCK_WAIT}
    )
    try:
        async with engine.connect() as connection:
            await connection.run_sync(_upgrade, migrations)
    finally:
        await engine.dispose()


def _upgrade(connection: Connection, migrations: Path) -> None:
    try:
        # Takes the write lock before reading the version, so a second process
        # waits here and then finds every migration applied.
        connection.exec_driver_sql("BEGIN IMMEDIATE")
        violations = _count_foreign_key_violations(connection)
        _run_alembic(connection, migrations)
        new_violations = _count_foreign_key_violations(connection) - violations
        if new_violations:
            msg = f"migration broke foreign keys: {sorted(new_violations)}"
            raise ForeignKeyError(msg)
    except BaseException:
        connection.rollback()
        raise
    else:
        connection.commit()


def _run_alembic(connection: Connection, migrations: Path) -> None:
    config = Config()
    config.set_main_option("script_location", str(_ALEMBIC_ENV))
    # One location: "os" would split a path holding ":" on Linux
    config.set_main_option("path_separator", "newline")
    config.set_main_option("version_locations", str(migrations / "versions"))
    config.attributes["connection"] = connection
    command.upgrade(config, "head")


def _count_foreign_key_violations(connection: Connection) -> Counter[tuple[str, str]]:
    # Counted by table and parent, not by row: a table rebuild renumbers rowids.
    rows = connection.exec_driver_sql("PRAGMA foreign_key_check").all()
    return Counter((table, parent) for table, _rowid, parent, _fkid in rows)
