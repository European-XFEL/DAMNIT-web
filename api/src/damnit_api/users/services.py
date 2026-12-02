from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection


async def record_user(connection: AsyncConnection, username: str, name: str) -> None:
    """Write the person, or give them their newest name, in the caller's transaction."""
    await connection.execute(
        text("""
            INSERT INTO user (username, name) VALUES (:username, :name)
            ON CONFLICT (username) DO UPDATE SET name = excluded.name
        """),
        {"username": username, "name": name},
    )
