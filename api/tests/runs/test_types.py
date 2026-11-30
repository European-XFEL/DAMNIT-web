"""The fixed columns every proposal lists, read through the app in local mode."""

import pytest

pytestmark = pytest.mark.asyncio

PROPOSAL = 999001


async def test_comment_is_listed_after_the_timestamp_as_comment(local_client):
    response = await local_client.post(
        "/graphql",
        json={
            "query": f'query {{ metadata(database: {{proposal: "{PROPOSAL}"}}) '
            "{ variables } }"
        },
    )

    assert response.status_code == 200
    variables = response.json()["data"]["metadata"]["variables"]
    assert list(variables)[:5] == [
        "proposal",
        "run",
        "start_time",
        "comment",
        "added_at",
    ]
    assert variables["comment"]["title"] == "Comment"
