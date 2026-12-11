"""Bootstrapping for the database layer.

This module configures an async SQLAlchemy engine and sessionmaker and provides helpers
and dependencies for FastAPI integration.
"""

from typing import TYPE_CHECKING

from damnit_web.databases import proposals

from .. import get_logger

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

    await logger.ainfo(
        "Configuring database engine", db_path=str(settings.proposals_db_path)
    )
    damnit_api._db.__ENGINE = await proposals.create_engine(settings.proposals_db_path)
    damnit_api._db.__SESSION_LOCAL = await proposals.create_sessionmaker(
        damnit_api._db.__ENGINE
    )
