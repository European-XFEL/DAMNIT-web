"""The engine of `gui.sqlite`."""

from contextlib import closing
from pathlib import Path

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine


async def create_engine(path: Path) -> AsyncEngine:  # noqa: RUF029  # async first
    path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_async_engine(f"sqlite+aiosqlite:///{path}")
    event.listen(engine.sync_engine, "connect", _enable_foreign_keys)

    return engine


def _enable_foreign_keys(dbapi_connection, _connection_record):
    with closing(dbapi_connection.cursor()) as cursor:
        cursor.execute("PRAGMA foreign_keys = ON")
