"""The migrations of `proposals.sqlite`."""

from pathlib import Path

from .. import migrate as runner

MIGRATIONS = Path(__file__).parent / "migrations"


async def migrate(path: Path) -> None:
    """Bring the file at `path` up to the newest migration, creating it if needed."""
    await runner.migrate(path, MIGRATIONS)
