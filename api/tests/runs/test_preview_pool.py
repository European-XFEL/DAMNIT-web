"""The app reads each preview in a pool of worker processes.

A worker imports its stand-in read by name, so each stand-in is a function at
the top of this module.
"""

import asyncio
import os
import time
from pathlib import Path

import pytest
import structlog

from damnit_api.runs.preview_pool import new_preview_loader

pytestmark = pytest.mark.asyncio

PROPOSAL = 999001

RUNS_QUERY = f"""
    query {{
      runs(database: {{proposal: "{PROPOSAL}"}}, per_page: 10) {{ run }}
    }}
"""

EXTRACTED_DATA_QUERY = f"""
    query ($variable: String!) {{
      extracted_data(
        database: {{proposal: "{PROPOSAL}"}}, run: 1, variable: $variable
      )
    }}
"""


def wait_for_release(proposal, run_id, variable):
    """Stand in for a slow read of the folder named by `variable`: mark the
    start, then wait until the test releases it."""
    folder = Path(variable)
    (folder / "started").touch()
    deadline = time.monotonic() + 10
    while not (folder / "release").exists():
        if time.monotonic() > deadline:
            msg = f"nobody released {folder}"
            raise TimeoutError(msg)
        time.sleep(0.01)

    return {"variable": "released"}


def exit_on_crash(proposal, run_id, variable):
    """Stand in for a read whose worker dies, such as one killed for memory."""
    if variable == "crash":
        os._exit(1)

    return {"variable": variable}


def log_context(proposal, run_id, variable):
    """Stand in for a read, and return the log context the worker reads under."""
    return structlog.contextvars.get_contextvars()


async def post_preview(client, variable):
    response = await client.post(
        "/graphql",
        json={"query": EXTRACTED_DATA_QUERY, "variables": {"variable": variable}},
    )
    assert response.status_code == 200

    return response.json()


async def wait_for_file(path):
    async with asyncio.timeout(10):
        # A worker process writes the file, so no `asyncio.Event` can tell us
        while not path.exists():  # ruff: ignore[async-busy-wait]
            await asyncio.sleep(0.01)


async def test_a_query_answers_while_a_preview_reads_in_a_worker(
    local_client, monkeypatch, tmp_path
):
    monkeypatch.setattr(
        "damnit_api.runs.preview_pool.get_preview_data", wait_for_release
    )

    preview = asyncio.create_task(post_preview(local_client, str(tmp_path)))
    await wait_for_file(tmp_path / "started")
    response = await local_client.post("/graphql", json={"query": RUNS_QUERY})

    assert not preview.done()
    assert response.json()["data"]["runs"] == [
        {"run": 1},
        {"run": 2},
        {"run": 3},
        {"run": 5},
    ]

    # Let the preview finish
    (tmp_path / "release").touch()
    payload = await preview

    assert payload["data"]["extracted_data"] == {"variable": "released"}


async def test_a_worker_that_dies_fails_its_preview_and_the_next_preview_answers(
    local_client, monkeypatch
):
    monkeypatch.setattr("damnit_api.runs.preview_pool.get_preview_data", exit_on_crash)

    crashed = await post_preview(local_client, "crash")
    answered = await post_preview(local_client, "trace")

    assert crashed["data"]["extracted_data"] is None
    assert len(crashed["errors"]) == 1
    assert answered["data"]["extracted_data"] == {"variable": "trace"}


async def test_a_worker_logs_with_the_request_id_of_its_preview(
    local_client, monkeypatch
):
    monkeypatch.setattr("damnit_api.runs.preview_pool.get_preview_data", log_context)

    payload = await post_preview(local_client, "trace")

    assert payload["data"]["extracted_data"]["request_id"]


async def test_a_loader_reads_a_preview_again_on_its_next_load():
    class CountingPool:
        reads = 0

        async def read_preview(self, database, run_id, variable, *, full):
            self.reads += 1
            return f"read {self.reads}"

    loader = new_preview_loader(CountingPool())
    key = ("p999001", (999001, 1), "trace", True)

    # A subscription's loader lives as long as its connection
    assert await loader.load(key) == "read 1"
    assert await loader.load(key) == "read 2"
