"""Read the mock proposals that DAMNIT 0.4.0 wrote, through the app in local mode.

Each folder under `tests/mock/proposals/` is one mock proposal, built by
`build_proposals.py` there from the folder's own `context.py`. The queries reach
the real `runs.sqlite` and extracted data through the `runs` package.
"""

from concurrent.futures import ThreadPoolExecutor

import pytest
from damnit.api import VariableData

from ..conftest import NO_RUNS_DIR

pytestmark = pytest.mark.asyncio

PROPOSAL = 999001

METADATA_QUERY = f"""
    query {{
      metadata(database: {{proposal: "{PROPOSAL}"}}) {{
        runs {{ proposal run }}
        variables
        tags
        groups
      }}
    }}
"""

RUNS_QUERY = f"""
    query {{
      runs(database: {{proposal: "{PROPOSAL}"}}, per_page: 10) {{
        run
        cells {{
          name
          error {{ message cls }}
          summary {{ value dtype }}
        }}
      }}
    }}
"""


def extracted_data_query(variable):
    return f"""
        query {{
          extracted_data(
            database: {{proposal: "{PROPOSAL}"}}, run: 1, variable: "{variable}"
          )
        }}
    """


async def post_query(client, query):
    response = await client.post("/graphql", json={"query": query})

    assert response.status_code == 200
    payload = response.json()
    assert payload.get("errors") is None

    return payload["data"]


async def fetch_cells(client):
    """Fetch every run's cells, keyed by run number and then by variable name."""
    data = await post_query(client, RUNS_QUERY)

    return {
        run["run"]: {cell["name"]: cell for cell in run["cells"]}
        for run in data["runs"]
    }


async def test_run_numbers_keep_the_gap_from_3_to_5(local_client):
    data = await post_query(local_client, METADATA_QUERY)

    assert [run["run"] for run in data["metadata"]["runs"]] == [1, 2, 3, 5]


async def test_run_2_shows_all_three_failure_types_with_damnits_messages(
    local_client,
):
    cells = (await fetch_cells(local_client))[2]

    errors = {
        name: cells[name]["error"] for name in ("fit", "attenuator", "transmission")
    }
    assert errors == {
        "fit": {"cls": "ValueError", "message": "fit did not converge"},
        "attenuator": {
            "cls": "SourceNameError",
            "message": (
                "This data has no source named 'FXE_XAD_ATT/MDL/ATT'.\n"
                "See data.all_sources for available sources."
            ),
        },
        "transmission": {
            "cls": "Skip",
            "message": (
                "Skipped due to missing dependency:\n"
                "└ (attenuator) failed: SourceNameError: This data has no source"
                " named 'FXE_XAD_ATT/MDL/ATT'.\n"
                "   See data.all_sources for available sources."
            ),
        },
    }


async def test_only_run_2_has_failed_cells(local_client):
    cells = await fetch_cells(local_client)

    failed = {
        run: sorted(name for name, cell in run_cells.items() if cell["error"])
        for run, run_cells in cells.items()
    }
    assert failed == {1: [], 2: ["attenuator", "fit", "transmission"], 3: [], 5: []}


async def test_each_type_of_value_arrives_with_its_dtype(local_client):
    cells = (await fetch_cells(local_client))[1]

    dtypes = {name: cell["summary"]["dtype"] for name, cell in cells.items()}
    assert dtypes == {
        "proposal": "number",
        "run": "number",
        "start_time": "timestamp",
        "added_at": "timestamp",
        "n_trains": "number",
        "fit": "number",
        "attenuator": "number",
        "transmission": "number",
        "sample_x.position": "number",
        "sample_y.position": "number",
        "sample_name": "string",
        "beam_on": "number",
        "shutter_open": "number",
        "amplitude": "string",
        "trace": "array1d",
        "pulse_energy": "array1d",
        "long_trace": "array1d",
        "detector_image": "image",
        "narrow_heatmap": "image",
        "trace_matplotlib": "image",
        "trace_plotly": "number",
        "frame_stack": "array1d",
        "high_energy": "array1d",
        "beam_stats": "string",
    }


async def test_a_boolean_arrives_as_the_integer_damnit_stored(local_client):
    cells = await fetch_cells(local_client)

    assert cells[1]["beam_on"]["summary"] == {"value": 1, "dtype": "number"}
    assert cells[3]["beam_on"]["summary"] == {"value": 0, "dtype": "number"}


async def test_a_complex_value_arrives_as_text(local_client):
    amplitude = (await fetch_cells(local_client))[1]["amplitude"]

    assert amplitude["summary"]["value"] == "0.346+0.822j"


async def test_groups_come_from_the_context_file(local_client):
    metadata = (await post_query(local_client, METADATA_QUERY))["metadata"]

    assert metadata["groups"] == {
        "sample_x": {"name": "sample_x", "title": "Sample X"},
        "sample_y": {"name": "sample_y", "title": "Sample Y"},
    }
    assert metadata["variables"]["sample_x.position"]["group"] == "sample_x"
    assert metadata["variables"]["sample_y.position"]["group"] == "sample_y"


async def test_tags_come_from_the_context_file(local_client):
    tags = (await post_query(local_client, METADATA_QUERY))["metadata"]["tags"]

    variables_by_tag = {name: sorted(tag["variables"]) for name, tag in tags.items()}
    assert variables_by_tag == {
        "Analysis": ["amplitude", "fit", "trace_matplotlib", "trace_plotly"],
        "Beam": ["attenuator", "beam_on", "shutter_open", "transmission"],
        "Detector": ["detector_image", "frame_stack", "narrow_heatmap"],
        "Run details": ["n_trains", "sample_name"],
        "Sample": ["sample_x.position", "sample_y.position"],
        "(Untagged)": [
            "added_at",
            "beam_stats",
            "high_energy",
            "long_trace",
            "proposal",
            "pulse_energy",
            "run",
            "start_time",
            "trace",
        ],
    }


async def test_detector_image_extracted_data_is_16_rows_of_24(local_client):
    data = await post_query(local_client, extracted_data_query("detector_image"))

    image = data["extracted_data"]
    assert image["dtype"] == "array2d"
    assert image["dims"] == ["y", "x"]
    assert len(image["data"]) == 16
    assert {len(row) for row in image["data"]} == {24}


async def test_a_dataarray_keeps_its_dimension_and_train_ids_through_damnit(
    local_client,
):
    data = await post_query(local_client, extracted_data_query("pulse_energy"))

    array = data["extracted_data"]
    assert array["dims"] == ["trainId"]
    assert array["coords"]["trainId"] == list(range(1_001_000, 1_001_100))


async def test_an_array_with_no_names_is_plotted_against_its_index(local_client):
    data = await post_query(local_client, extracted_data_query("trace"))

    array = data["extracted_data"]
    assert array["dims"] == ["index"]
    assert array["coords"]["index"] == list(range(200))
    assert len(array["data"]) == 200
    assert array["attrs"]["shape"] == [200]


async def test_an_explicit_preview_comes_back_in_place_of_the_value(local_client):
    data = await post_query(local_client, extracted_data_query("frame_stack"))

    # The value is a stack of 8 frames, which on its own has no preview
    preview = data["extracted_data"]
    assert preview["dtype"] == "array1d"
    assert preview["dims"] == ["frame"]
    assert preview["coords"]["frame"] == list(range(8))
    assert len(preview["data"]) == 8


async def test_a_mask_comes_back_as_integers(local_client):
    data = await post_query(local_client, extracted_data_query("high_energy"))

    mask = data["extracted_data"]
    assert mask["dtype"] == "array1d"
    assert {type(value) for value in mask["data"]} == {int}
    assert set(mask["data"]) == {0, 1}


async def test_a_numpy_boolean_comes_back_as_a_boolean(local_client):
    data = await post_query(local_client, extracted_data_query("shutter_open"))

    preview = data["extracted_data"]
    assert preview["dtype"] == "boolean"
    assert preview["data"] is True


async def test_a_matplotlib_figure_comes_back_as_a_png(local_client):
    data = await post_query(local_client, extracted_data_query("trace_matplotlib"))

    image = data["extracted_data"]
    assert image["dtype"] == "image"
    assert image["data"].startswith("data:image/png;base64,")
    assert image["attrs"]["shape"] == [75, 100]


async def test_a_narrow_heatmap_shrinks_only_its_long_axis_and_keeps_its_nan_rows(
    local_client,
):
    data = await post_query(local_client, extracted_data_query("narrow_heatmap"))

    heatmap = data["extracted_data"]
    assert heatmap["dtype"] == "array2d"
    assert heatmap["attrs"]["shape"] == [600, 20]
    assert heatmap["data"][199][0] is not None
    assert heatmap["data"][200] == [None] * 20
    assert heatmap["data"][219] == [None] * 20
    assert heatmap["data"][220][0] is not None


async def test_a_long_trace_is_capped_and_keeps_its_spike(local_client):
    data = await post_query(local_client, extracted_data_query("long_trace"))

    trace = data["extracted_data"]
    assert trace["dtype"] == "array1d"
    assert len(trace["data"]) <= 10_000
    assert max(trace["data"]) == pytest.approx(50.0)


async def test_a_plotly_figure_preview_comes_back_with_no_data(local_client):
    data = await post_query(local_client, extracted_data_query("trace_plotly"))

    preview = data["extracted_data"]
    assert preview["dtype"] == "none"
    assert preview["data"] is None


@pytest.fixture
def previews_in_a_thread(monkeypatch):
    """Read previews in a thread of this process, so a patch here reaches them."""
    monkeypatch.setattr(
        "damnit_api.runs.preview_pool.new_process_pool",
        lambda: ThreadPoolExecutor(1),
    )


async def test_an_array_over_the_size_limit_comes_back_with_no_data(
    previews_in_a_thread, local_client, monkeypatch
):
    monkeypatch.setattr("damnit_api.runs.preview.PREVIEW_LIMIT_BYTES", 2000)

    image = await post_query(local_client, extracted_data_query("detector_image"))
    array = await post_query(local_client, extracted_data_query("pulse_energy"))

    assert image["extracted_data"]["dtype"] == "none"
    assert image["extracted_data"]["data"] is None
    assert array["extracted_data"]["dims"] == ["trainId"]


async def test_a_dataset_comes_back_with_no_data_and_is_never_read(
    previews_in_a_thread, local_client, mocker
):
    read = mocker.spy(VariableData, "read")

    data = await post_query(local_client, extracted_data_query("beam_stats"))
    await post_query(local_client, extracted_data_query("pulse_energy"))

    preview = data["extracted_data"]
    assert preview["dtype"] == "none"
    assert preview["data"] is None
    # Reading the whole value is the cost, and the result looks the same with it.
    # The array's read shows that the spy sees the reads.
    assert [call.args[0].name for call in read.call_args_list] == ["pulse_energy"]


@pytest.mark.parametrize("damnit_dir", [NO_RUNS_DIR], ids=["no runs"])
async def test_a_proposal_with_no_runs_lists_its_variables_and_no_runs(local_client):
    metadata = (await post_query(local_client, METADATA_QUERY))["metadata"]
    runs = (await post_query(local_client, RUNS_QUERY))["runs"]

    assert metadata["runs"] == []
    assert runs == []
    assert set(metadata["variables"]) == {
        "proposal",
        "run",
        "start_time",
        "added_at",
        "n_trains",
        "sample_name",
        "trace",
        "sample_x.position",
    }
