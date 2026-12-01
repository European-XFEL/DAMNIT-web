"""The migrations of `gui.sqlite`, run with Alembic."""

from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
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
        heads = _read_heads(connection)
        _run_alembic(connection)
        if _read_heads(connection) != heads:
            _check_foreign_keys(connection)
    except BaseException:
        connection.rollback()
        raise
    else:
        connection.commit()
    finally:
        connection.exec_driver_sql("PRAGMA foreign_keys = ON")
        connection.exec_driver_sql(f"PRAGMA busy_timeout = {lock_wait_ms}")


def _read_heads(connection: Connection) -> tuple[str, ...]:
    return MigrationContext.configure(connection).get_current_heads()


def _run_alembic(connection: Connection) -> None:
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS))
    config.attributes["connection"] = connection
    command.upgrade(config, "head")


def _check_foreign_keys(connection: Connection) -> None:
    violations = connection.exec_driver_sql("PRAGMA foreign_key_check").all()
    if violations:
        msg = f"migration broke foreign keys: {violations}"
        raise ForeignKeyError(msg)
