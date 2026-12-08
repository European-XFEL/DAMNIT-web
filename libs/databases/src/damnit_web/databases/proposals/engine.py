"""The engine of `proposals.sqlite`."""

from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine
from sqlmodel.ext.asyncio.session import AsyncSession


async def create_engine(path: Path) -> AsyncEngine:  # noqa: RUF029  # async first
    return create_async_engine(f"sqlite+aiosqlite:///{path}")


async def create_sessionmaker(  # noqa: RUF029  # async first
    engine: AsyncEngine,
) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
