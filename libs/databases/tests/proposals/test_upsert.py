from datetime import UTC, datetime

import pytest
import pytest_asyncio
from damnit_web.databases import proposals
from damnit_web.databases.proposals.models import ProposalMeta, ProposalMetaBase
from damnit_web.databases.proposals.upsert import upsert_proposal_meta
from sqlalchemy import select


@pytest_asyncio.fixture
async def engine(tmp_path):
    """An async engine on a new, migrated `proposals.sqlite`."""
    path = tmp_path / "proposals.sqlite"
    await proposals.migrate(path)

    engine = await proposals.create_engine(path)
    yield engine
    await engine.dispose()


@pytest.mark.asyncio
async def test_a_row_another_process_stored_first_is_updated_not_inserted_twice(engine):
    sessions = await proposals.create_sessionmaker(engine)
    stored_at = datetime(2000, 1, 1, tzinfo=UTC)
    async with sessions() as session:
        session.add(
            ProposalMeta(
                id=5,
                number=900001,
                cycle="201730",
                instrument="FXE",
                path="",
                title="Stale",
                principal_investigator="X",
                created_at=stored_at,
                updated_at=stored_at,
            )
        )
        await session.commit()
    details = ProposalMetaBase(
        id=5,
        number=900001,
        cycle="201730",
        instrument="FXE",
        path="/gpfs/exfel/exp/FXE/201730/p900001",
        title="Fresh",
        principal_investigator="X",
        start_date=None,
        end_date=None,
        damnit_path=None,
        open_data=True,
    )

    async with sessions() as session:
        await upsert_proposal_meta(session, details)
        await session.commit()

    async with sessions() as session:
        row = (await session.scalars(select(ProposalMeta))).one()
    assert (row.number, row.title, row.open_data) == (900001, "Fresh", True)
    assert row.created_at == stored_at
    assert row.updated_at > stored_at
