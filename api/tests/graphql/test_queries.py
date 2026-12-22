from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import h5py
import numpy as np
import pytest
import pytest_asyncio
from damnit.backend.db import DamnitDB
from damnit_web.core.paths import DAMNIT_PATH
from sqlalchemy import text

from damnit_api.runs.preview_pool import PreviewPool, new_preview_loader
from damnit_api.runs.repository import async_variables
from damnit_api.runs.session import (
    DatabaseSessionManager,
    get_damnit_path,
    get_session,
)
from damnit_api.runs.types import DamnitRun

from .const import (
    EXAMPLE_DATA,
    EXAMPLE_GROUPS,
    EXAMPLE_TAGGED_VARIABLES,
    KNOWN_DATA,
    PROPOSAL,
    RUN_IDENTIFIERS,
    get_values,
)

# -----------------------------------------------------------------------------
# Fetching runs


@pytest.fixture
def mocked_fetch_cells(mocker):
    # fetch_cells returns wrapped values: {"run": {"value": 348}, ...}
    values = get_values(EXAMPLE_DATA)
    wrapped = {
        "proposal": {"value": values["proposal"]},
        "run": {"value": values["run"]},
        **{
            name: {"value": value, "summary_type": None}
            for name, value in values.items()
            if name not in ("proposal", "run")
        },
    }
    return mocker.patch(
        "damnit_api.graphql.queries.fetch_cells",
        return_value=[wrapped],
    )


@pytest.fixture
def mocked_fetch_info(mocker):
    # fetch_info returns a mapping keyed by (proposal, run).
    info = get_values(KNOWN_DATA)
    return mocker.patch(
        "damnit_api.graphql.queries.fetch_info",
        return_value={(info["proposal"], info["run"]): info},
    )


@pytest.mark.asyncio
async def test_runs_query(graphql_schema, mocked_fetch_cells, mocked_fetch_info):
    query = f"""
        query TableDataQuery($per_page: Int = 2) {{
          runs(database: {{proposal: "{PROPOSAL}"}}, per_page: $per_page) {{
            cells {{
              name
              summary {{ value }}
            }}
          }}
        }}
    """
    result = await graphql_schema.execute(query)

    assert result.errors is None

    runs = result.data["runs"]
    assert len(runs) == 1

    cells = runs[0]["cells"]
    cell_names = {c["name"] for c in cells}
    assert "run" in cell_names
    assert "n_trains" in cell_names

    assert mocked_fetch_cells.call_args.kwargs["names"] is None
    assert mocked_fetch_info.called


@pytest.mark.asyncio
async def test_lightweight_directive_blanks_heavy_values(
    graphql_schema, mocker, mocked_fetch_info
):
    # A heavy cell (array) next to a scalar, so the directive has both to sort.
    record = {
        "proposal": {"value": PROPOSAL},
        "run": {"value": 348},
        "n_trains": {"value": 3641, "summary_type": None},
        "spectrum": {"value": [1.0, 2.0, 3.0], "summary_type": "trendline"},
    }
    mocker.patch(
        "damnit_api.graphql.queries.fetch_cells",
        return_value=[record],
    )

    query = f"""
        query {{
          runs(database: {{proposal: "{PROPOSAL}"}}, per_page: 2) @lightweight {{
            cells {{
              name
              summary {{ value dtype }}
            }}
          }}
        }}
    """
    result = await graphql_schema.execute(query)

    assert result.errors is None

    cells = {c["name"]: c["summary"] for c in result.data["runs"][0]["cells"]}
    # The heavy value is held back, but its dtype still describes the cell.
    assert cells["spectrum"]["value"] is None
    assert cells["spectrum"]["dtype"] == "array1d"
    # A scalar is left untouched.
    assert cells["n_trains"]["value"] == 3641


@pytest.mark.asyncio
async def test_runs_query_returns_identity_trio(
    graphql_schema, mocked_fetch_cells, mocked_fetch_info
):
    query = f"""
        query {{
          runs(database: {{proposal: "{PROPOSAL}"}}, per_page: 2) {{
            database
            proposal
            run
          }}
        }}
    """
    result = await graphql_schema.execute(query)

    assert result.errors is None
    assert result.data["runs"] == [
        {"database": str(PROPOSAL), "proposal": str(PROPOSAL), "run": 348}
    ]

    # Identity-only: no cells to load, so run_info is skipped too.
    assert mocked_fetch_cells.call_args.kwargs["names"] == []
    assert not mocked_fetch_info.called


@pytest.mark.asyncio
async def test_runs_query_fetches_run_info_when_metadata_requested(
    graphql_schema, mocked_fetch_cells, mocked_fetch_info
):
    query = f"""
        query {{
          runs(database: {{proposal: "{PROPOSAL}"}}, per_page: 2) {{
            cells(names: ["start_time"]) {{
              name
            }}
          }}
        }}
    """
    result = await graphql_schema.execute(query)

    assert result.errors is None
    assert mocked_fetch_info.called
    assert [v["name"] for v in result.data["runs"][0]["cells"]] == ["start_time"]


@pytest.mark.asyncio
async def test_runs_query_sends_when_each_value_was_computed(
    graphql_schema, real_damnit_db
):
    proposal = real_damnit_db
    query = f"""
        query {{
          runs(database: {{proposal: "{proposal}"}}, per_page: 1) {{
            cells {{ name computed_at }}
          }}
        }}
    """
    result = await graphql_schema.execute(query)

    assert result.errors is None
    cells = result.data["runs"][0]["cells"]
    assert {c["name"]: c["computed_at"] for c in cells} == {
        "alpha": 1_000_000,
        "beta": 1_050_000,
        # Built from the run's key, not from a stored value.
        "proposal": None,
        "run": None,
    }


# -----------------------------------------------------------------------------
# Choosing cells by name


@pytest.mark.asyncio
async def test_runs_query_filters_cells_by_name(
    graphql_schema, mocked_fetch_cells, mocked_fetch_info
):
    query = f"""
        query {{
          runs(database: {{proposal: "{PROPOSAL}"}}, per_page: 2) {{
            cells(names: ["n_trains"]) {{
              name
            }}
          }}
        }}
    """
    result = await graphql_schema.execute(query)

    assert result.errors is None

    cells = result.data["runs"][0]["cells"]
    assert [c["name"] for c in cells] == ["n_trains"]

    assert mocked_fetch_cells.call_args.kwargs["names"] == ["n_trains"]
    assert not mocked_fetch_info.called


@pytest.mark.asyncio
async def test_runs_query_filters_multiple_names(
    graphql_schema, mocked_fetch_cells, mocked_fetch_info
):
    query = f"""
        query {{
          runs(database: {{proposal: "{PROPOSAL}"}}, per_page: 2) {{
            cells(names: ["n_trains", "etof_settings.ret0"]) {{
              name
            }}
          }}
        }}
    """
    result = await graphql_schema.execute(query)

    assert result.errors is None

    names = {v["name"] for v in result.data["runs"][0]["cells"]}
    assert names == {"n_trains", "etof_settings.ret0"}

    forwarded = mocked_fetch_cells.call_args.kwargs["names"]
    assert set(forwarded) == {"n_trains", "etof_settings.ret0"}


@pytest_asyncio.fixture
async def real_damnit_db(mocker, tmp_path):
    """Real on-disk sqlite with a populated `run_variables` table, wired
    via `find_proposal`. Yields the proposal id.
    """
    proposal = "999999"
    proposal_root = tmp_path / "proposal"
    (proposal_root / DAMNIT_PATH).mkdir(parents=True)
    DamnitDB.from_dir(proposal_root / DAMNIT_PATH, create=True).close()

    mocker.patch(
        "damnit_api.runs.session.find_proposal",
        return_value=str(proposal_root),
    )
    # `registry` is injected by the `Registry` metaclass at class creation.
    DatabaseSessionManager.registry.pop(proposal, None)  # pyright: ignore[reportAttributeAccessIssue]

    manager = DatabaseSessionManager(proposal)
    async with manager.connect() as conn:
        rows = [
            # run 1: has both vars, stored at two different times
            (int(proposal), 1, "alpha", "a1", None, 1000.0),
            (int(proposal), 1, "beta", "b1", None, 1050.0),
            # run 2: has only `alpha`
            (int(proposal), 2, "alpha", "a2", None, 1100.0),
            # run 3: has only `beta` (so a filter on `alpha` excludes it)
            (int(proposal), 3, "beta", "b3", None, 1200.0),
        ]
        await conn.execute(
            text(
                "INSERT INTO run_variables"
                " (proposal, run, name, value, summary_type, timestamp)"
                " VALUES (:proposal, :run, :name, :value, :summary_type,"
                " :timestamp)"
            ),
            [
                {
                    "proposal": p,
                    "run": r,
                    "name": n,
                    "value": v,
                    "summary_type": s,
                    "timestamp": t,
                }
                for p, r, n, v, s, t in rows
            ],
        )

    yield proposal

    await manager.close()
    DatabaseSessionManager.registry.pop(proposal, None)  # pyright: ignore[reportAttributeAccessIssue]


@pytest.mark.asyncio
async def test_runs_query_unknown_name(graphql_schema, real_damnit_db):
    """Filtering by an unknown name returns every paginated run with an
    empty `cells` list (regression: an inner join used to drop them).
    """
    proposal = real_damnit_db
    query = f"""
        query {{
          runs(database: {{proposal: "{proposal}"}}, per_page: 10) {{
            cells(names: ["does.not.exist"]) {{
              name
            }}
          }}
        }}
    """
    result = await graphql_schema.execute(query)

    assert result.errors is None
    runs = result.data["runs"]
    assert [r["cells"] for r in runs] == [[], [], []]


@pytest.mark.asyncio
async def test_runs_query_partial_name_match(graphql_schema, real_damnit_db):
    """Runs with no rows for the filtered name still appear in the page;
    run 3 has no `alpha`, so only the implicit `run` value comes back.
    """
    proposal = real_damnit_db
    query = f"""
        query {{
          runs(database: {{proposal: "{proposal}"}}, per_page: 10) {{
            cells(names: ["alpha", "run"]) {{
              name
              summary {{ value }}
            }}
          }}
        }}
    """
    result = await graphql_schema.execute(query)

    assert result.errors is None
    runs = result.data["runs"]
    by_run = [{v["name"]: v["summary"]["value"] for v in r["cells"]} for r in runs]
    assert by_run == [
        {"alpha": "a1", "run": 1},
        {"alpha": "a2", "run": 2},
        {"run": 3},
    ]


# -----------------------------------------------------------------------------
# Choosing runs by id


@pytest.mark.asyncio
async def test_runs_query_with_ids_returns_only_those_runs(
    graphql_schema, real_damnit_db
):
    """The runs come back in the server's order, not in the order of `ids`."""
    proposal = real_damnit_db
    query = """
        query ($proposal: String, $ids: [RunIdInput!]) {
          runs(database: { proposal: $proposal }, ids: $ids) {
            run
          }
        }
    """
    ids = [{"proposal": proposal, "run": 3}, {"proposal": proposal, "run": 1}]
    result = await graphql_schema.execute(
        query, variable_values={"proposal": proposal, "ids": ids}
    )

    assert result.errors is None
    assert [r["run"] for r in result.data["runs"]] == [1, 3]


@pytest.mark.asyncio
async def test_runs_query_with_ids_pages_through_only_those_runs(
    graphql_schema, real_damnit_db
):
    """Pages count only the chosen runs: page 2 of every run would be run 2."""
    proposal = real_damnit_db
    query = """
        query ($proposal: String, $ids: [RunIdInput!]) {
          first: runs(database: { proposal: $proposal }, ids: $ids, per_page: 1) {
            run
          }
          second: runs(
            database: { proposal: $proposal }, ids: $ids, per_page: 1, page: 2
          ) {
            run
          }
        }
    """
    ids = [{"proposal": proposal, "run": 1}, {"proposal": proposal, "run": 3}]
    result = await graphql_schema.execute(
        query, variable_values={"proposal": proposal, "ids": ids}
    )

    assert result.errors is None
    assert result.data == {"first": [{"run": 1}], "second": [{"run": 3}]}


@pytest.mark.asyncio
async def test_runs_query_with_ids_and_names_returns_only_those_cells(
    graphql_schema, real_damnit_db
):
    """Run 1 also has `alpha` and run 3 also has `beta`: each filter drops
    one of them.
    """
    proposal = real_damnit_db
    query = """
        query ($proposal: String, $ids: [RunIdInput!]) {
          runs(database: { proposal: $proposal }, ids: $ids) {
            run
            cells(names: ["beta"]) { name summary { value } }
          }
        }
    """
    ids = [{"proposal": proposal, "run": 1}, {"proposal": proposal, "run": 2}]
    result = await graphql_schema.execute(
        query, variable_values={"proposal": proposal, "ids": ids}
    )

    assert result.errors is None
    by_run = {
        r["run"]: {c["name"]: c["summary"]["value"] for c in r["cells"]}
        for r in result.data["runs"]
    }
    assert by_run == {1: {"beta": "b1"}, 2: {}}


@pytest.mark.asyncio
async def test_runs_query_with_an_empty_ids_list_returns_no_runs(
    graphql_schema, real_damnit_db
):
    proposal = real_damnit_db
    query = """
        query ($proposal: String, $ids: [RunIdInput!]) {
          runs(database: { proposal: $proposal }, ids: $ids) {
            run
          }
        }
    """

    # Without ids, every run comes back
    result = await graphql_schema.execute(
        query, variable_values={"proposal": proposal, "ids": None}
    )
    assert [r["run"] for r in result.data["runs"]] == [1, 2, 3]

    # With an empty list, none do
    result = await graphql_schema.execute(
        query, variable_values={"proposal": proposal, "ids": []}
    )
    assert result.errors is None
    assert result.data["runs"] == []


# -----------------------------------------------------------------------------
# Reading guest proposals' runs


GUEST_PROPOSAL = 888888


@pytest_asyncio.fixture
async def two_proposal_db(mocker, tmp_path, request):
    """A file holding two proposals that share a run number, wired via
    `find_proposal`. The addressing proposal (999999) is the active one in
    `metameta`; 888888 is a guest. Yields the addressing proposal id.

    Parametrize indirectly with the `metameta` proposal value to write, or
    with None to write no row at all.
    """
    proposal = "999999"
    active_value = getattr(request, "param", proposal)
    proposal_root = tmp_path / "proposal"
    (proposal_root / DAMNIT_PATH).mkdir(parents=True)
    DamnitDB.from_dir(proposal_root / DAMNIT_PATH, create=True).close()

    mocker.patch(
        "damnit_api.runs.session.find_proposal",
        return_value=str(proposal_root),
    )
    DatabaseSessionManager.registry.pop(proposal, None)  # pyright: ignore[reportAttributeAccessIssue]

    manager = DatabaseSessionManager(proposal)
    async with manager.connect() as conn:
        variable_rows = [
            # (999999, 1): a superseded and a latest `alpha`.
            (int(proposal), 1, "alpha", "a1_old", 1000.0),
            (int(proposal), 1, "alpha", "a1", 2000.0),
            (int(proposal), 2, "alpha", "a2", 1500.0),
            # Guest run collides on run number 1 with its own value.
            (GUEST_PROPOSAL, 1, "alpha", "guest_a1", 1200.0),
        ]
        await conn.execute(
            text(
                "INSERT INTO run_variables"
                " (proposal, run, name, value, timestamp)"
                " VALUES (:proposal, :run, :name, :value, :timestamp)"
            ),
            [
                {"proposal": p, "run": r, "name": n, "value": v, "timestamp": t}
                for p, r, n, v, t in variable_rows
            ],
        )
        # `Damnit` only finds a run with a start time, and a variable's title.
        await conn.execute(
            text(
                "INSERT INTO run_info (proposal, run, start_time)"
                " VALUES (:proposal, :run, 1700000000.0)"
            ),
            [
                {"proposal": int(proposal), "run": 1},
                {"proposal": int(proposal), "run": 2},
                {"proposal": GUEST_PROPOSAL, "run": 1},
            ],
        )
        await conn.execute(
            text("INSERT INTO variables (name, title) VALUES ('alpha', NULL)")
        )
        if active_value is not None:
            await conn.execute(
                text("INSERT INTO metameta (key, value) VALUES ('proposal', :value)"),
                {"value": active_value},
            )

    yield proposal

    await manager.close()
    DatabaseSessionManager.registry.pop(proposal, None)  # pyright: ignore[reportAttributeAccessIssue]


@pytest.mark.asyncio
async def test_runs_query_includes_guests_active_block_first(
    graphql_schema, two_proposal_db
):
    """Guests are included and ordered after the active proposal's block,
    and a run number shared across proposals keeps each proposal's value.
    """
    proposal = two_proposal_db
    query = f"""
        query {{
          runs(database: {{proposal: "{proposal}"}}, per_page: 10) {{
            proposal
            run
            cells(names: ["alpha"]) {{ name summary {{ value }} }}
          }}
        }}
    """
    result = await graphql_schema.execute(query)

    assert result.errors is None
    runs = result.data["runs"]

    # Active proposal (999999) block first, then the guest (888888).
    assert [(r["proposal"], r["run"]) for r in runs] == [
        ("999999", 1),
        ("999999", 2),
        ("888888", 1),
    ]

    alpha = [
        {v["name"]: v["summary"]["value"] for v in r["cells"]}.get("alpha")
        for r in runs
    ]
    # The colliding run 1 keeps each proposal's own latest value.
    assert alpha == ["a1", "a2", "guest_a1"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "two_proposal_db",
    # No `proposal` row at all, and a row DAMNIT wrote something unreadable in.
    [None, "not-a-number"],
    indirect=True,
)
async def test_runs_query_without_an_active_proposal_orders_by_proposal_then_run(
    graphql_schema, two_proposal_db
):
    """A file whose `metameta` names no readable active proposal has no block
    to put first, so runs order by (proposal, run) and the guest leads.
    """
    proposal = two_proposal_db
    query = f"""
        query {{
          runs(database: {{proposal: "{proposal}"}}, per_page: 10) {{
            proposal
            run
          }}
        }}
    """
    result = await graphql_schema.execute(query)

    assert result.errors is None
    assert [(r["proposal"], r["run"]) for r in result.data["runs"]] == [
        ("888888", 1),
        ("999999", 1),
        ("999999", 2),
    ]


@pytest.mark.asyncio
async def test_runs_query_with_ids_tells_apart_a_guest_run_with_the_same_number(
    graphql_schema, two_proposal_db
):
    query = """
        query ($proposal: String, $ids: [RunIdInput!]) {
          runs(database: { proposal: $proposal }, ids: $ids) {
            proposal
            run
            cells(names: ["alpha"]) { name summary { value } }
          }
        }
    """
    ids = [{"proposal": "888888", "run": 1}]
    result = await graphql_schema.execute(
        query, variable_values={"proposal": two_proposal_db, "ids": ids}
    )

    assert result.errors is None
    runs = result.data["runs"]
    assert [(r["proposal"], r["run"]) for r in runs] == [("888888", 1)]
    assert runs[0]["cells"] == [{"name": "alpha", "summary": {"value": "guest_a1"}}]


@pytest.fixture
def two_proposal_files(two_proposal_db):
    """`two_proposal_db` with an HDF5 file for each run 1, as DAMNIT writes
    them: the active run's `alpha` has 3 points and the guest run's 5.
    """
    damnit_dir = Path(get_damnit_path(two_proposal_db))
    (damnit_dir / "extracted_data").mkdir()
    for proposal, points in [(two_proposal_db, 3), (GUEST_PROPOSAL, 5)]:
        path = damnit_dir / "extracted_data" / f"p{proposal}_r1.h5"
        with h5py.File(path, "w") as f:
            f.create_dataset("alpha/data", data=np.arange(points, dtype=float))
            f.create_dataset(".reduced/alpha", data=float(points))

    return two_proposal_db


@pytest_asyncio.fixture
async def preview_context():
    """A context whose preview pool reads in a thread of this process, where the
    `find_proposal` mock of `two_proposal_db` reaches."""
    pool = PreviewPool(lambda: ThreadPoolExecutor(1))
    yield SimpleNamespace(preview_pool=pool, preview_loader=new_preview_loader(pool))
    await pool.shutdown()


EXTRACTED_DATA_QUERY = """
    query ($proposal: String, $id: RunIdInput, $run: Int) {
      extracted_data(
        database: { proposal: $proposal }, id: $id, run: $run, variable: "alpha"
      )
    }
"""


@pytest.mark.asyncio
async def test_extracted_data_with_id_reads_the_guest_runs_own_file(
    graphql_schema, two_proposal_files, preview_context
):
    # The guest's run 1
    result = await graphql_schema.execute(
        EXTRACTED_DATA_QUERY,
        variable_values={
            "proposal": two_proposal_files,
            "id": {"proposal": "888888", "run": 1},
        },
        context_value=preview_context,
    )
    assert result.errors is None
    assert len(result.data["extracted_data"]["data"]) == 5

    # The active proposal's run 1
    result = await graphql_schema.execute(
        EXTRACTED_DATA_QUERY,
        variable_values={"proposal": two_proposal_files, "run": 1},
        context_value=preview_context,
    )
    assert result.errors is None
    assert len(result.data["extracted_data"]["data"]) == 3


@pytest.mark.asyncio
async def test_a_guest_runs_cell_preview_reads_the_guest_runs_own_file(
    graphql_schema, two_proposal_files, preview_context
):
    query = """
        query ($proposal: String, $ids: [RunIdInput!]) {
          runs(database: { proposal: $proposal }, ids: $ids) {
            proposal
            cells(names: ["alpha"]) { preview { ... on PreviewData { shape } } }
          }
        }
    """
    ids = [{"proposal": "888888", "run": 1}, {"proposal": two_proposal_files, "run": 1}]

    result = await graphql_schema.execute(
        query,
        variable_values={"proposal": two_proposal_files, "ids": ids},
        context_value=preview_context,
    )

    assert result.errors is None
    shapes = {
        run["proposal"]: run["cells"][0]["preview"]["shape"]
        for run in result.data["runs"]
    }
    assert shapes == {"888888": [5], two_proposal_files: [3]}


# -----------------------------------------------------------------------------
# Reading the table metadata


@pytest.mark.asyncio
async def test_metadata_query(graphql_schema):
    query = """
        query TableMetadataQuery($proposal: String) {
          metadata(database: { proposal: $proposal }) {
            runs { proposal run }
            variables
            tags
            groups
          }
        }
    """
    result = await graphql_schema.execute(
        query,
        variable_values={"proposal": str(PROPOSAL)},
    )

    assert result.errors is None

    metadata = result.data["metadata"]
    assert set(metadata.keys()) == {"runs", "variables", "tags", "groups"}
    assert metadata["runs"] == [
        {"proposal": str(proposal), "run": run} for proposal, run in RUN_IDENTIFIERS
    ]
    assert metadata["variables"] == {
        **DamnitRun.known_variables(),
        **EXAMPLE_TAGGED_VARIABLES,
    }
    assert metadata["groups"] == EXAMPLE_GROUPS
    assert "(Untagged)" in metadata["tags"]
    assert "eTOF" in metadata["tags"]


@pytest.mark.asyncio
async def test_metadata_query_does_not_scan_for_the_newest_timestamp(
    mocker, graphql_schema
):
    scan = mocker.patch("damnit_api.graphql.metadata.db.async_max")
    query = """
        query TableMetadataQuery($proposal: String) {
          metadata(database: { proposal: $proposal }) {
            runs { proposal run }
          }
        }
    """
    result = await graphql_schema.execute(
        query,
        variable_values={"proposal": str(PROPOSAL)},
    )

    assert result.errors is None
    assert result.data["metadata"]["runs"]
    # A skipped scan changes no output, so only the call count shows it.
    scan.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_tab_on_the_old_frontend_still_gets_a_metadata_timestamp_of_0(
    graphql_schema,
):
    query = """
        query TableMetadataQuery($proposal: String) {
          metadata(database: { proposal: $proposal }) {
            runs { proposal run }
            timestamp
          }
        }
    """
    result = await graphql_schema.execute(
        query,
        variable_values={"proposal": str(PROPOSAL)},
    )

    assert result.errors is None
    assert result.data["metadata"]["timestamp"] == 0


@pytest.mark.asyncio
async def test_metadata_query_lists_a_tags_variables_in_column_order(graphql_schema):
    query = """
        query TableMetadataQuery($proposal: String) {
          metadata(database: { proposal: $proposal }) {
            tags
          }
        }
    """
    result = await graphql_schema.execute(
        query,
        variable_values={"proposal": str(PROPOSAL)},
    )

    assert result.errors is None
    assert result.data["metadata"]["tags"]["eTOF"]["variables"] == [
        "etof.eTOF_calibration",
        "etof.eTOF_response_width",
    ]


@pytest.mark.asyncio
async def test_metadata_query_lists_no_variables_for_a_tag_nothing_carries(
    graphql_schema,
):
    query = """
        query TableMetadataQuery($proposal: String) {
          metadata(database: { proposal: $proposal }) {
            tags
          }
        }
    """
    result = await graphql_schema.execute(
        query,
        variable_values={"proposal": str(PROPOSAL)},
    )

    assert result.errors is None
    assert result.data["metadata"]["tags"]["XGM"]["variables"] == []


@pytest.mark.asyncio
async def test_variables_trim_a_description_to_its_text_and_drop_a_blank_one(
    real_damnit_db,
):
    proposal = real_damnit_db
    descriptions = {
        "alpha": "\nGet the LPD geometry offset\n  from a dict for different runs.\n\n",
        "beta": None,
        "gamma": "  \n",
    }
    async with get_session(proposal) as session:
        await session.execute(
            text(
                "INSERT INTO variables (name, description) VALUES (:name, :description)"
            ),
            [
                {"name": name, "description": description}
                for name, description in descriptions.items()
            ],
        )
        await session.commit()

    variables = await async_variables(proposal)

    assert variables["alpha"]["description"] == (
        "Get the LPD geometry offset\n  from a dict for different runs."
    )
    assert "description" not in variables["beta"]
    assert "description" not in variables["gamma"]


# -----------------------------------------------------------------------------
# Reading extracted data


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "arguments",
    [{"run": 1, "id": {"proposal": "888888", "run": 1}}, {}],
    ids=["both", "neither"],
)
async def test_extracted_data_takes_either_run_or_id(
    graphql_schema, real_damnit_db, arguments
):
    result = await graphql_schema.execute(
        EXTRACTED_DATA_QUERY,
        variable_values={"proposal": real_damnit_db, **arguments},
    )

    assert result.errors is not None
    assert result.errors[0].message == "Send either `run` or `id`."


@pytest.mark.asyncio
async def test_extracted_data_refuses_an_id_with_proposal_0(
    graphql_schema, two_proposal_files
):
    result = await graphql_schema.execute(
        EXTRACTED_DATA_QUERY,
        variable_values={
            "proposal": two_proposal_files,
            "id": {"proposal": "0", "run": 1},
        },
    )

    assert result.errors is not None
    assert result.errors[0].message == "`id.proposal` must be a positive number."


@pytest.mark.asyncio
async def test_extracted_data_refuses_an_id_with_a_path_for_proposal(
    graphql_schema, two_proposal_files
):
    result = await graphql_schema.execute(
        EXTRACTED_DATA_QUERY,
        variable_values={
            "proposal": two_proposal_files,
            "id": {"proposal": "../..", "run": 1},
        },
    )

    assert result.errors is not None
    assert "invalid literal for int()" in result.errors[0].message


# -----------------------------------------------------------------------------
# Asking without access


@pytest.mark.asyncio
async def test_runs_forbidden(graphql_schema_authenticated_non_viewer):
    query = f"""
        query {{
          runs(database: {{proposal: "{PROPOSAL}"}}) {{
            cells {{ name }}
          }}
        }}
    """
    result = await graphql_schema_authenticated_non_viewer.execute(query)

    assert result.errors is not None
    assert result.errors[0].message == "Access to this proposal is forbidden."


@pytest.mark.asyncio
async def test_extracted_data_forbidden(graphql_schema_authenticated_non_viewer):
    query = f"""
        query {{
          extracted_data(database: {{proposal: "{PROPOSAL}"}}, run: 1, variable: "x")
        }}
    """
    result = await graphql_schema_authenticated_non_viewer.execute(query)

    assert result.errors is not None
    assert result.errors[0].message == "Access to this proposal is forbidden."


@pytest.mark.asyncio
async def test_runs_unauthorized(graphql_schema_no_auth):
    query = f"""
        query {{
          runs(database: {{proposal: "{PROPOSAL}"}}) {{
            cells {{ name }}
          }}
        }}
    """
    result = await graphql_schema_no_auth.execute(query)

    assert result.errors is not None
    assert result.errors[0].message == "Authentication required."


@pytest.mark.asyncio
async def test_extracted_data_unauthorized(graphql_schema_no_auth):
    query = f"""
        query {{
          extracted_data(database: {{proposal: "{PROPOSAL}"}}, run: 1, variable: "x")
        }}
    """
    result = await graphql_schema_no_auth.execute(query)

    assert result.errors is not None
    assert result.errors[0].message == "Authentication required."
