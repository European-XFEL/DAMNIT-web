import asyncio

import pytest

from damnit_api.shared.gql import Context, get_gql_app
from damnit_api.views import services
from damnit_api.views.models import Editor

pytestmark = pytest.mark.asyncio

READ = """
    query {
      default_view(database: {proposal: "999001"}, kind: TABLE) {
        layout
        last_change_id
      }
    }
"""

SUBSCRIBE = """
    subscription ($after: Int!) {
      default_view_changes(
        database: {proposal: "999001"}, kind: TABLE, after: $after
      ) {
        id
        patch
        before
        tab_id
      }
    }
"""

JANE = Editor(username="jdoe", name="Jane Doe")


async def _post(client, query, variables=None):
    response = await client.post(
        "/graphql", json={"query": query, "variables": variables or {}}
    )
    assert response.status_code == 200

    return response.json()


async def test_reading_the_default_view_gives_its_layout_and_last_change(
    local_client, views_db
):
    hidden = {"columnVisibility": {"run_length": False}}
    changed = await services.change_default_view(
        views_db, 999001, "table", hidden, JANE, tab_id="tab-1", idempotency_key="op-1"
    )

    read = await _post(local_client, READ)

    assert read == {
        "data": {
            "default_view": {
                "layout": hidden,
                "last_change_id": changed.last_change_id,
            }
        }
    }


async def test_a_subscriber_gets_the_changes_after_the_one_it_has_seen(
    views_db, mocker, monkeypatch
):
    mocker.patch(
        "damnit_api.auth.permissions.IsProposalViewer.has_permission",
        return_value=True,
    )
    monkeypatch.setattr(services, "POLL_INTERVAL", 0)
    schema = get_gql_app().schema
    seen = await services.change_default_view(
        views_db,
        999001,
        "table",
        {"columnOrder": ["b", "a"]},
        JANE,
        tab_id="tab-1",
        idempotency_key="op-1",
    )
    newer = await services.change_default_view(
        views_db,
        999001,
        "table",
        {"columnOrder": ["a", "b"]},
        JANE,
        tab_id="tab-2",
        idempotency_key="op-2",
    )

    updates = await schema.subscribe(
        SUBSCRIBE,
        variable_values={"after": seen.last_change_id},
        context_value=Context(
            mymdc=mocker.Mock(),
            oauth_user=mocker.Mock(),
            session=mocker.Mock(),
            preview_pool=mocker.Mock(),
            views_db=views_db,
        ),
    )
    first = await asyncio.wait_for(anext(updates), timeout=5)
    await updates.aclose()

    assert first.data == {
        "default_view_changes": [
            {
                "id": newer.last_change_id,
                "patch": {"columnOrder": ["a", "b"]},
                "before": {"columnOrder": ["b", "a"]},
                "tab_id": "tab-2",
            }
        ]
    }
