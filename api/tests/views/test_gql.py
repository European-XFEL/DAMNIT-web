import asyncio
import sqlite3
from contextlib import closing

import pytest

from damnit_api.shared.gql import Context, get_gql_app
from damnit_api.shared.settings import settings
from damnit_api.views import services
from damnit_api.views.models import Editor

pytestmark = pytest.mark.asyncio

CHANGE = """
    mutation ($patch: JSON!) {
      change_default_view(
        database: {proposal: "999001"}
        kind: TABLE
        patch: $patch
        tab_id: "tab-1"
        idempotency_key: "op-1"
      ) {
        layout
        last_change_id
      }
    }
"""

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


@pytest.fixture
def _views_read_only(monkeypatch):
    """Saved views read-only, set before `local_client` starts the app."""
    monkeypatch.setattr(settings, "views_read_only", True)


async def _post(client, query, variables=None):
    response = await client.post(
        "/graphql", json={"query": query, "variables": variables or {}}
    )
    assert response.status_code == 200

    return response.json()


def _rows(sql):
    with closing(sqlite3.connect(settings.views_db_path)) as connection:
        return connection.execute(sql).fetchall()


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


async def test_a_change_in_local_mode_records_the_local_developer(local_client):
    hidden = {"columnVisibility": {"run_length": False}}

    changed = await _post(local_client, CHANGE, {"patch": hidden})

    assert changed == {
        "data": {"change_default_view": {"layout": hidden, "last_change_id": 1}}
    }
    # No GraphQL field reads back who made a change.
    assert _rows("SELECT username, name FROM user") == [("dev", "Local Developer")]


@pytest.mark.usefixtures("_views_read_only")
async def test_a_change_while_views_are_read_only_is_refused_before_the_write_check(
    local_client, mocker
):
    write_check = mocker.patch("damnit_api.auth.permissions.check_user_may_write")

    refused = await _post(
        local_client, CHANGE, {"patch": {"columnVisibility": {"run_length": False}}}
    )

    assert refused["data"] is None
    error = refused["errors"][0]
    assert error["message"] == "Saved views are read-only on this server."
    assert error["extensions"] == {"code": 403}
    # In auth mode the write check reads MyMdC twice
    write_check.assert_not_awaited()
    read = await _post(local_client, READ)
    assert read == {"data": {"default_view": {"layout": {}, "last_change_id": 0}}}
    # No GraphQL field reads back who made a change.
    assert _rows("SELECT * FROM user") == []


@pytest.mark.usefixtures("_views_read_only")
async def test_views_read_only_answers_the_server_setting(local_client):
    answered = await _post(local_client, "query { views_read_only }")

    assert answered == {"data": {"views_read_only": True}}


async def test_a_change_with_a_key_the_table_does_not_keep_is_bad_input(local_client):
    refused = await _post(local_client, CHANGE, {"patch": {"rowSelection": {}}})

    assert refused["data"] is None
    assert refused["errors"][0]["extensions"] == {"code": 400}


async def test_a_change_with_a_tab_id_past_64_characters_is_bad_input(local_client):
    long_tab = CHANGE.replace('tab_id: "tab-1"', f'tab_id: "{"t" * 65}"')

    refused = await _post(local_client, long_tab, {"patch": {"columnOrder": ["a"]}})

    assert refused["data"] is None
    assert refused["errors"][0]["extensions"] == {"code": 400}
    read = await _post(local_client, READ)
    assert read == {"data": {"default_view": {"layout": {}, "last_change_id": 0}}}


async def test_a_change_with_an_empty_idempotency_key_is_bad_input(local_client):
    empty_key = CHANGE.replace('idempotency_key: "op-1"', 'idempotency_key: ""')

    refused = await _post(local_client, empty_key, {"patch": {"columnOrder": ["a"]}})

    assert refused["data"] is None
    assert refused["errors"][0]["extensions"] == {"code": 400}
    read = await _post(local_client, READ)
    assert read == {"data": {"default_view": {"layout": {}, "last_change_id": 0}}}


async def test_a_change_past_the_names_a_view_keeps_is_bad_input(
    local_client, monkeypatch
):
    monkeypatch.setattr(services, "MAX_NAMES", 1)

    refused = await _post(
        local_client, CHANGE, {"patch": {"columnVisibility": {"a": True, "b": True}}}
    )

    assert refused["data"] is None
    assert refused["errors"][0]["extensions"] == {"code": 400}


async def test_a_change_by_someone_outside_the_team_is_forbidden(local_client, mocker):
    mocker.patch(
        "damnit_api.auth.permissions.IsProposalWriter.has_permission",
        return_value=False,
    )

    refused = await _post(
        local_client, CHANGE, {"patch": {"columnOrder": ["run", "proposal"]}}
    )

    assert refused["data"] is None
    assert refused["errors"][0]["extensions"] == {"code": 403}


async def test_a_key_another_proposal_used_is_bad_input(local_client, views_db):
    await services.change_default_view(
        views_db,
        1234,
        "table",
        {"columnOrder": ["run"]},
        JANE,
        tab_id="tab-2",
        idempotency_key="op-1",
    )

    refused = await _post(local_client, CHANGE, {"patch": {"columnOrder": ["a"]}})

    assert refused["data"] is None
    assert refused["errors"][0]["extensions"] == {"code": 400}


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
            views_read_only=False,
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
