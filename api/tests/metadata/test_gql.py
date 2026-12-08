from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
import strawberry
from strawberry.schema.config import StrawberryConfig

from damnit_api._mymdc.models import Proposal, UserProposals
from damnit_api.metadata.gql import Query
from damnit_api.shared.settings import settings

PROPOSAL = 1234
LOGIN = "writer"
PAST = (datetime.now(tz=UTC) - timedelta(days=30)).isoformat()

SCHEMA = strawberry.Schema(query=Query, config=StrawberryConfig(auto_camel_case=False))


def _released_proposal(users_ids=()):
    return Proposal(
        id=1,
        number=PROPOSAL,
        title="test proposal",
        def_proposal_path="/gpfs/exfel/exp/SCS/202501/p001234/raw",
        instrument_identifier="SCS",
        instrument_id=1,
        instrument_cycle_id=1,
        principal_investigator_id=1,
        main_proposer_id=1,
        local_contact_id=1,
        release_at=PAST,
        users_ids=[(1, "pi", "ldap"), *users_ids],
    )


@pytest.fixture
def mymdc(monkeypatch):
    """A fake MyMdC client, outside local mode."""
    monkeypatch.setattr(settings, "damnit_path", None)
    return SimpleNamespace(
        fetch_user_proposals=AsyncMock(
            return_value=UserProposals.model_validate([{"proposal_number": PROPOSAL}])
        ),
        fetch_proposal_by_number=AsyncMock(return_value=_released_proposal()),
    )


async def _query_read_only(mymdc):
    context = SimpleNamespace(
        mymdc=mymdc, oauth_user=SimpleNamespace(preferred_username=LOGIN)
    )
    return await SCHEMA.execute(
        f"{{ read_only_for_user(proposal_number: {PROPOSAL}) }}", context_value=context
    )


@pytest.mark.asyncio
async def test_proposal_is_read_only_for_an_outsider(mymdc):
    result = await _query_read_only(mymdc)

    assert result.data == {"read_only_for_user": True}


@pytest.mark.asyncio
async def test_proposal_is_writable_for_a_team_member(mymdc):
    mymdc.fetch_proposal_by_number.return_value = _released_proposal(
        users_ids=[(7, LOGIN, "ldap")]
    )

    result = await _query_read_only(mymdc)

    assert result.data == {"read_only_for_user": False}


@pytest.mark.asyncio
async def test_read_only_is_null_with_no_error_when_mymdc_fails(mymdc):
    # What the client raises when MyMdC answers the token request with an error
    mymdc.fetch_proposal_by_number.side_effect = ValueError(
        "Invalid response from MyMdC"
    )

    result = await _query_read_only(mymdc)

    assert result.data == {"read_only_for_user": None}
    assert result.errors is None
