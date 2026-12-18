from datetime import UTC, datetime, timedelta, timezone

import pytest
import pytest_asyncio
from damnit_web.databases import proposals
from damnit_web.databases.proposals.models import (
    ProposalMeta,
    ProposalMetaBase,
    semester_of,
)
from sqlalchemy import create_engine, select
from sqlalchemy.exc import StatementError
from sqlalchemy.orm import Session

CEST = timezone(timedelta(hours=2))


def _proposal(embargo_ends_at):
    return ProposalMeta(
        id=1,
        number=1234,
        cycle="202501",
        instrument="SCS",
        path="/gpfs/exfel/exp/SCS/202501/p001234",
        title="test proposal",
        principal_investigator="Test PI",
        start_date=None,
        end_date=None,
        damnit_path=None,
        embargo_ends_at=embargo_ends_at,
    )


@pytest_asyncio.fixture
async def engine(tmp_path):
    """An engine on a new, migrated `proposals.sqlite`."""
    path = tmp_path / "proposals.sqlite"
    await proposals.migrate(path)

    engine = create_engine(f"sqlite:///{path}")
    yield engine
    engine.dispose()


def test_a_stored_time_reads_back_in_utc_with_its_zone(engine):
    with Session(engine) as session:
        session.add(_proposal(datetime(2020, 7, 11, 14, 23, 52, tzinfo=CEST)))
        session.commit()

    with Session(engine) as session:
        stored = session.scalars(select(ProposalMeta)).one()

    assert str(stored.embargo_ends_at) == "2020-07-11 12:23:52+00:00"


def test_a_time_with_no_zone_is_not_stored(engine):
    with Session(engine) as session:
        no_zone = datetime(2020, 7, 11, 14, 23, 52)  # ruff: ignore[call-datetime-without-tzinfo]  # the case under test
        session.add(_proposal(no_zone))

        with pytest.raises(StatementError, match="has no time zone"):
            session.commit()


def test_a_new_row_gets_its_created_and_updated_times_in_utc(engine):
    with Session(engine) as session:
        session.add(_proposal(None))
        session.commit()

    with Session(engine) as session:
        stored = session.scalars(select(ProposalMeta)).one()

    a_minute_ago = datetime.now(UTC) - timedelta(minutes=1)
    assert stored.created_at.tzinfo is UTC
    assert stored.created_at > a_minute_ago
    assert stored.updated_at.tzinfo is UTC
    assert stored.updated_at > a_minute_ago


def test_the_pydantic_model_has_every_column_but_the_audit_times():
    # Reads the metadata, since no query fails on a column the pydantic model
    # lacks: the upsert only leaves it unwritten.
    columns = {column.name for column in ProposalMeta.__table__.columns}

    assert set(ProposalMetaBase.model_fields) == columns - {"created_at", "updated_at"}


def test_a_start_before_july_falls_in_the_first_semester():
    assert semester_of(datetime(2022, 6, 30, tzinfo=UTC)) == "202201"


def test_a_start_from_july_falls_in_the_second_semester():
    assert semester_of(datetime(2022, 7, 1, tzinfo=UTC)) == "202202"


def test_no_start_date_has_no_semester():
    assert semester_of(None) is None
