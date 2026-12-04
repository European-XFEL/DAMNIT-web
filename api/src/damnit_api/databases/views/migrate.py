"""The migrations of `views.sqlite`."""

from pathlib import Path

from .. import migrate as runner
from ..migrate import ForeignKeyError

MIGRATIONS = Path(__file__).parent / "migrations"

__all__ = ["MIGRATIONS", "ForeignKeyError", "migrate"]


async def migrate(path: Path) -> None:
    """Bring the file at `path` up to the newest migration, creating it if needed."""
    await runner.migrate(path, MIGRATIONS)
