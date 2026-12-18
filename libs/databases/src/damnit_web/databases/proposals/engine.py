"""The engine of `proposals.sqlite`."""

from pathlib import Path

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)


async def create_engine(path: Path) -> AsyncEngine:  # ruff: ignore[unused-async]  # async first
    return create_async_engine(f"sqlite+aiosqlite:///{path}")


async def create_sessionmaker(  # ruff: ignore[unused-async]  # async first
    engine: AsyncEngine,
) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
