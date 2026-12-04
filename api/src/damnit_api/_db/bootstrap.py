"""Bootstrapping for the database layer.

This module configures an async SQLModel engine and sessionmaker and provides helpers
and dependencies for FastAPI integration.
"""

from typing import TYPE_CHECKING

from sqlalchemy.ext.asyncio import (
    async_sessionmaker,
    create_async_engine,
)
from sqlmodel.ext.asyncio.session import AsyncSession

from .. import get_logger
from ..databases import proposals

logger = get_logger()

if TYPE_CHECKING:
    from ..shared.settings import Settings


async def bootstrap(settings: "Settings") -> None:
    """Migrate the database file, then initialize the async engine and sessionmaker.

    This function is intended to be called during application startup.
    """
    import damnit_api._db

    if damnit_api._db.__ENGINE is not None:
        await logger.awarning("Database engine already initialized")
        return

    await proposals.migrate(settings.proposals_db_path)

    db_url = f"sqlite+aiosqlite:///{settings.proposals_db_path}"
    await logger.ainfo("Configuring database engine", db_url=db_url)
    damnit_api._db.__ENGINE = create_async_engine(str(db_url), echo=False, future=True)
    damnit_api._db.__SESSION_LOCAL = async_sessionmaker(
        bind=damnit_api._db.__ENGINE, class_=AsyncSession, expire_on_commit=False
    )
