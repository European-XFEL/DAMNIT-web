import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine
from sqlmodel import SQLModel

from damnit_api.databases import proposals
from damnit_api.metadata.models import ProposalMeta  # noqa: F401  # registers the table


@pytest.mark.asyncio
async def test_the_migrated_file_matches_the_models(tmp_path):
    path = tmp_path / "proposals.sqlite"
    await proposals.migrate(path)

    engine = create_engine(f"sqlite:///{path}")
    try:
        with engine.connect() as connection:
            diff = compare_metadata(
                MigrationContext.configure(connection), SQLModel.metadata
            )
    finally:
        engine.dispose()

    assert diff == []
