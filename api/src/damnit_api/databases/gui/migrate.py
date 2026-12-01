"""The migrations of `gui.sqlite`, run with Alembic."""

from collections import Counter
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import Connection
from sqlalchemy.ext.asyncio import AsyncEngine

MIGRATIONS = Path(__file__).parent / "migrations"

# A second process that starts during a slow migration waits for it, not fails.
# Request connections keep sqlite3's 5 s.
_MIGRATION_LOCK_WAIT_MS = 60_000


class ForeignKeyError(RuntimeError):
    pass


async def migrate(engine: AsyncEngine) -> None:
    """Bring the file up to the newest migration, creating it if needed."""
    async with engine.connect() as connection:
        await connection.run_sync(_upgrade)


def _upgrade(connection: Connection) -> None:
    # SQLite ignores this PRAGMA inside a transaction. With foreign keys on, a
    # table rebuild would delete every change row through ON DELETE CASCADE.
    connection.exec_driver_sql("PRAGMA foreign_keys = OFF")

    lock_wait_ms = connection.exec_driver_sql("PRAGMA busy_timeout").scalar()
    connection.exec_driver_sql(f"PRAGMA busy_timeout = {_MIGRATION_LOCK_WAIT_MS}")
    try:
        # Takes the write lock before reading the version, so a second process
        # waits here and then finds every migration applied.
        connection.exec_driver_sql("BEGIN IMMEDIATE")
        violations = _count_foreign_key_violations(connection)
        _run_alembic(connection)
        new_violations = _count_foreign_key_violations(connection) - violations
        if new_violations:
            msg = f"migration broke foreign keys: {sorted(new_violations)}"
            raise ForeignKeyError(msg)
    except BaseException:
        connection.rollback()
        raise
    else:
        connection.commit()
    finally:
        connection.exec_driver_sql("PRAGMA foreign_keys = ON")
        connection.exec_driver_sql(f"PRAGMA busy_timeout = {lock_wait_ms}")


def _run_alembic(connection: Connection) -> None:
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS))
    config.attributes["connection"] = connection
    command.upgrade(config, "head")


def _count_foreign_key_violations(connection: Connection) -> Counter[tuple[str, str]]:
    # Counted by table and parent, not by row: a table rebuild renumbers rowids.
    rows = connection.exec_driver_sql("PRAGMA foreign_key_check").all()
    return Counter((table, parent) for table, _rowid, parent, _fkid in rows)
