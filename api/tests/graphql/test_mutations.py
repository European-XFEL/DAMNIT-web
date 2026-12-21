"""Save run values through the app in local mode, into a copy of a mock proposal."""

import shutil

import pytest
from damnit.backend.db import DamnitDB, ReducedData
from damnit.backend.user_variables import UserEditableVariable
from structlog.testing import capture_logs

from ..conftest import ALL_VALUE_TYPES_DIR

pytestmark = pytest.mark.asyncio

PROPOSAL = 999001
DATABASE = f'database: {{proposal: "{PROPOSAL}"}}'
RUN_1 = f'run: {{proposal: "{PROPOSAL}", run: 1}}'


@pytest.fixture
def damnit_dir(tmp_path):
    """A copy of the mock proposal, with a comment and one user variable."""
    damnit_dir = tmp_path / "damnit"
    shutil.copytree(ALL_VALUE_TYPES_DIR, damnit_dir)
    with DamnitDB.from_dir(damnit_dir) as db:
        db.set_variable(
            PROPOSAL, 1, "comment", ReducedData("Beam lost"), provenance="manual-input"
        )
        db.add_user_variable(
            UserEditableVariable("sample_temp", "Sample temperature", "number")
        )

    return damnit_dir


async def post_query(client, query):
    response = await client.post("/graphql", json={"query": query})

    assert response.status_code == 200
    return response.json()


async def read_cell(client, name):
    payload = await post_query(
        client,
        f"""query {{
          runs({DATABASE}, ids: [{{proposal: "{PROPOSAL}", run: 1}}]) {{
            cells(names: ["{name}"]) {{ summary {{ value }} }}
          }}
        }}""",
    )
    return payload["data"]["runs"][0]["cells"][0]["summary"]["value"]


def saved_logs(logs):
    return [log for log in logs if log["event"] == "Saved run value"]


async def test_a_saved_comment_reads_back_in_the_runs_query(local_client):
    with capture_logs() as logs:
        payload = await post_query(
            local_client,
            f"""mutation {{
              save_comment(
                {DATABASE}, {RUN_1}, text: "Beam back", previous: "Beam lost"
              ) {{ saved current }}
            }}""",
        )

    assert payload["data"]["save_comment"] == {"saved": True, "current": None}
    assert await read_cell(local_client, "comment") == "Beam back"
    assert saved_logs(logs) == [
        {
            "event": "Saved run value",
            "log_level": "info",
            "logger_name": "damnit_api.graphql.mutations",
            "proposal": PROPOSAL,
            "run": 1,
            "name": "comment",
            "user": "dev",
        }
    ]


async def test_a_stale_comment_save_answers_with_the_current_comment(local_client):
    with capture_logs() as logs:
        payload = await post_query(
            local_client,
            f"""mutation {{
              save_comment(
                {DATABASE}, {RUN_1}, text: "Beam back", previous: "Beam on"
              ) {{ saved current }}
            }}""",
        )

    assert payload["data"]["save_comment"] == {"saved": False, "current": "Beam lost"}
    assert await read_cell(local_client, "comment") == "Beam lost"
    assert saved_logs(logs) == []


async def test_a_saved_user_variable_reads_back_as_its_type(local_client):
    payload = await post_query(
        local_client,
        f"""mutation {{
          save_variable(
            {DATABASE}, {RUN_1}, name: "sample_temp", text: "21.5"
          ) {{ saved }}
        }}""",
    )

    assert payload["data"]["save_variable"] == {"saved": True}
    assert await read_cell(local_client, "sample_temp") == pytest.approx(21.5)


async def test_a_save_on_a_proposal_that_is_not_editable_is_refused(
    local_client, damnit_dir
):
    (damnit_dir / "runs.sqlite").chmod(0o444)

    payload = await post_query(
        local_client,
        f"""mutation {{
          save_comment({DATABASE}, {RUN_1}, text: "Beam back", previous: "Beam lost") {{
            saved
          }}
        }}""",
    )

    assert payload["data"] is None
    assert [(e["message"], e.get("extensions")) for e in payload["errors"]] == [
        ("This proposal cannot be edited here.", {"code": 403})
    ]


async def test_the_editable_query_says_a_writable_copy_is_editable(local_client):
    payload = await post_query(local_client, f"query {{ editable({DATABASE}) }}")

    assert payload["data"] == {"editable": True}
