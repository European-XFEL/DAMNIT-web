"""FastAPI dependency helpers for database sessions."""

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

import damnit_api._db


async def get_session() -> AsyncIterator[AsyncSession]:
    """Provide a database session for FastAPI dependencies."""

    async with damnit_api._db.__SESSION_LOCAL() as session:
        yield session  # ruff: ignore[yield-in-context-manager-in-async-generator]  # FastAPI closes it


DBSession = Annotated[AsyncSession, Depends(get_session)]
