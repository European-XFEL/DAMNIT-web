"""The migrations of `gui.sqlite`, run with Alembic."""

from collections import Counter
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Connection
from sqlalchemy.ext.asyncio import create_async_engine

MIGRATIONS = Path(__file__).parent / "migrations"

# A second process that starts during a slow migration waits for it, not fails.
# Request connections keep sqlite3's 5 s.
_MIGRATION_LOCK_WAIT = 60  # s


class ForeignKeyError(RuntimeError):
    pass


async def migrate(path: Path) -> None:
    """Bring the file at `path` up to the newest migration, creating it if needed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    # Not the request engine: its foreign keys are on, and then a table rebuild
    # would delete every change row through ON DELETE CASCADE.
    engine = create_async_engine(
        f"sqlite+aiosqlite:///{path}", connect_args={"timeout": _MIGRATION_LOCK_WAIT}
    )
    try:
        async with engine.connect() as connection:
            await connection.run_sync(_upgrade)
    finally:
        await engine.dispose()


def _upgrade(connection: Connection) -> None:
    try:
        # Takes the write lock before reading the version, so a second process
        # waits here and then finds every migration applied.
        connection.exec_driver_sql("BEGIN IMMEDIATE")
        _run_migrations(connection)
    except BaseException:
        connection.rollback()
        raise
    else:
        connection.commit()


def _run_migrations(connection: Connection) -> None:
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS))
    config.attributes["connection"] = connection
    # A file already at head skips both scans, which read every row.
    current = MigrationContext.configure(connection).get_current_heads()
    if set(current) == set(ScriptDirectory.from_config(config).get_heads()):
        return

    violations = _count_foreign_key_violations(connection)
    command.upgrade(config, "head")
    new_violations = _count_foreign_key_violations(connection) - violations
    if new_violations:
        msg = f"migration broke foreign keys: {sorted(new_violations)}"
        raise ForeignKeyError(msg)


def _count_foreign_key_violations(connection: Connection) -> Counter[tuple[str, str]]:
    # Counted by table and parent, not by row: a table rebuild renumbers rowids.
    rows = connection.exec_driver_sql("PRAGMA foreign_key_check").all()
    return Counter((table, parent) for table, _rowid, parent, _fkid in rows)
