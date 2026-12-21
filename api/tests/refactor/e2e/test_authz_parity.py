"""Check that access-control outcomes stay the same during the refactor.

The minted session user (`e2etester`) may open exactly the recorded proposals
{900000, 900001, 900549} (see `tests/mock/mymdc/identity_map.py`), so which proposals
are accessible is a fixture property, not live MyMdC state.
"""

import pytest

pytestmark = [pytest.mark.vcr, pytest.mark.asyncio]

# The fixture proposal: e2etester may open it AND its data exists on disk
# (tests/mock/data/gpfs/, wired in by the conftest)
ACCESSIBLE_PROPOSAL = 6996
INACCESSIBLE_PROPOSAL = 700000
# Released and public, and e2etester opens it without being on its team
RELEASED_PROPOSAL = 900000

FORBIDDEN_MESSAGE = "Access to this proposal is forbidden."


def runs_query(proposal: int) -> dict:
    return {
        "query": f"""
            query {{
              runs(database: {{proposal: "{proposal}"}}, per_page: 1) {{
                cells {{ name }}
              }}
            }}
        """
    }


def metadata_query(proposal: int) -> dict:
    return {
        "query": f"""
            query {{
              metadata(database: {{ proposal: "{proposal}" }}) {{ tags }}
            }}
        """
    }


async def test_runs_query_forbidden_for_inaccessible_proposal_unchanged(
    logged_in_client,
):
    response = await logged_in_client.post(
        "/graphql", json=runs_query(INACCESSIBLE_PROPOSAL)
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["data"] is None
    assert [e["message"] for e in payload["errors"]] == [FORBIDDEN_MESSAGE]


async def test_metadata_query_forbidden_for_inaccessible_proposal_unchanged(
    logged_in_client,
):
    response = await logged_in_client.post(
        "/graphql", json=metadata_query(INACCESSIBLE_PROPOSAL)
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["data"] is None
    assert [e["message"] for e in payload["errors"]] == [FORBIDDEN_MESSAGE]


async def test_accessible_proposal_passes_authorization_unchanged(logged_in_client):
    """A user who may open the proposal is not blocked, and the query succeeds.

    The fixture data tree serves the proposal's DAMNIT database, so this proves
    the whole path: session -> access check -> path resolution -> run data.
    Detailed wire-shape assertions live in the data parity tests.
    """
    response = await logged_in_client.post(
        "/graphql", json=runs_query(ACCESSIBLE_PROPOSAL)
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload.get("errors") is None
    assert payload["data"]["runs"]


def save_comment_mutation(proposal: int) -> dict:
    return {
        "query": f"""
            mutation {{
              save_comment(
                database: {{proposal: "{proposal}"}},
                run: {{proposal: "{proposal}", run: 1}},
                text: "Beam back",
                previous: null
              ) {{ saved }}
            }}
        """
    }


async def test_save_forbidden_for_non_member(logged_in_client):
    response = await logged_in_client.post(
        "/graphql", json=save_comment_mutation(INACCESSIBLE_PROPOSAL)
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["data"] is None
    assert [e["message"] for e in payload["errors"]] == [
        "Writing to this proposal is forbidden."
    ]


async def test_save_forbidden_for_outsider_on_released_proposal(logged_in_client):
    response = await logged_in_client.post(
        "/graphql", json=save_comment_mutation(RELEASED_PROPOSAL)
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["data"] is None
    assert [(e["message"], e["extensions"]) for e in payload["errors"]] == [
        ("Writing to this proposal is forbidden.", {"code": 403})
    ]


async def test_graphql_query_without_session_answers_401(e2e_client):
    response = await e2e_client.post("/graphql", json=runs_query(ACCESSIBLE_PROPOSAL))

    assert response.status_code == 401
    body = response.json()
    assert body["message"] == "No user info in session"
    assert body["status_code"] == 401
