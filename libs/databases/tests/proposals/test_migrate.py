import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from damnit_web.databases import proposals
from damnit_web.databases.proposals.models import Base
from sqlalchemy import create_engine


@pytest.mark.asyncio
async def test_the_migrated_file_matches_the_models(tmp_path):
    path = tmp_path / "proposals.sqlite"
    await proposals.migrate(path)

    engine = create_engine(f"sqlite:///{path}")
    try:
        with engine.connect() as connection:
            diff = compare_metadata(
                MigrationContext.configure(connection), Base.metadata
            )
    finally:
        engine.dispose()

    assert diff == []
