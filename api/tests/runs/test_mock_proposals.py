"""Read the mock proposals that DAMNIT 0.4.0 wrote, through the app in local mode.

Each folder under `tests/mock/proposals/` is one mock proposal, built by
`build_proposals.py` there from the folder's own `context.py`. The queries reach
the real `runs.sqlite` and extracted data through the `runs` package.
"""

import base64
import json
from concurrent.futures import ThreadPoolExecutor

import numpy as np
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
        "labels": "string",
        "label_grid": "string",
        "no_labels": "array1d",
        "complex_spectrum": "array1d",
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

    untagged = tags.pop("(Untagged)")
    variables_by_tag = {name: sorted(tag["variables"]) for name, tag in tags.items()}
    assert variables_by_tag == {
        "Analysis": ["amplitude", "fit", "trace_matplotlib", "trace_plotly"],
        "Beam": ["attenuator", "beam_on", "shutter_open", "transmission"],
        "Detector": ["detector_image", "frame_stack", "narrow_heatmap"],
        "Run details": ["n_trains", "sample_name"],
        "Sample": ["sample_x.position", "sample_y.position"],
    }
    assert "trace" in untagged["variables"]
    assert "comment" in untagged["variables"]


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


# -----------------------------------------------------------------------------
# A cell's preview

TYPE_FIELDS = """
    __typename
    ... on PreviewData { dtype dims shape }
    ... on PreviewUnavailable { reason detail }
"""
DATA_FIELDS = """
    __typename
    ... on PreviewData { dtype dims shape coords attrs data }
    ... on PreviewUnavailable { reason detail }
"""


def preview_query(fields, *, runs=None, names=None):
    ids = ""
    if runs is not None:
        ids = (
            ", ids: ["
            + ", ".join(f'{{proposal: "{PROPOSAL}", run: {run}}}' for run in runs)
            + "]"
        )
    names_arg = "" if names is None else f"(names: {json.dumps(list(names))})"
    return f"""
        query {{
          runs(database: {{proposal: "{PROPOSAL}"}}, per_page: 10{ids}) {{
            run
            cells{names_arg} {{ name preview {{ {fields} }} }}
          }}
        }}
    """


async def fetch_previews(client, fields, **kwargs):
    """Fetch the previews of every run asked for, keyed by run and variable name."""
    data = await post_query(client, preview_query(fields, **kwargs))

    return {
        run["run"]: {cell["name"]: cell["preview"] for cell in run["cells"]}
        for run in data["runs"]
    }


def decode(text, dtype):
    return np.frombuffer(base64.b64decode(text), dtype=dtype)


async def test_a_cells_preview_comes_back_for_each_run_asked_for(local_client):
    previews = await fetch_previews(
        local_client, DATA_FIELDS, runs=[1, 3], names=["trace"]
    )

    run_1, run_3 = previews[1]["trace"], previews[3]["trace"]
    assert run_1["dtype"] == "array1d"
    assert run_1["shape"] == [200]
    assert decode(run_1["data"], "<f8").shape == (200,)
    assert not np.array_equal(
        decode(run_1["data"], "<f8"), decode(run_3["data"], "<f8")
    )


async def test_a_line_keeps_its_train_ids_and_its_values_as_float64(
    local_client,
):
    previews = await fetch_previews(
        local_client, DATA_FIELDS, runs=[1], names=["pulse_energy"]
    )

    preview = previews[1]["pulse_energy"]
    assert preview["dims"] == ["trainId"]
    train_ids = decode(preview["coords"]["trainId"], "<f8")
    assert train_ids.tolist() == list(range(1_001_000, 1_001_100))
    assert 400 < decode(preview["data"], "<f8").mean() < 600


async def test_a_heatmaps_nan_rows_stay_nan_and_its_color_range_comes_along(
    local_client,
):
    previews = await fetch_previews(
        local_client, DATA_FIELDS, runs=[1], names=["narrow_heatmap"]
    )

    heatmap = previews[1]["narrow_heatmap"]
    assert heatmap["shape"] == [600, 20]
    values = decode(heatmap["data"], "<f4").reshape(600, 20)
    assert np.isnan(values[200:220]).all()
    assert not np.isnan(values[199]).any()
    assert len(heatmap["attrs"]["colormap_range"]) == 2


async def test_missing_unsupported_and_too_large_previews_come_back_apart(
    previews_in_a_thread, local_client, monkeypatch
):
    monkeypatch.setattr("damnit_api.runs.preview.PREVIEW_LIMIT_BYTES", 2000)

    previews = await fetch_previews(
        local_client,
        DATA_FIELDS,
        runs=[2],
        names=["fit", "beam_stats", "detector_image"],
    )

    assert previews[2] == {
        "fit": {
            "__typename": "PreviewUnavailable",
            "reason": "missing",
            "detail": None,
        },
        "beam_stats": {
            "__typename": "PreviewUnavailable",
            "reason": "unsupported",
            "detail": "dataset",
        },
        "detector_image": {
            "__typename": "PreviewUnavailable",
            "reason": "too_large",
            "detail": "3072 bytes, over the limit of 2000",
        },
    }


def fail_on_run_3(proposal, run_id, variable):
    if run_id[1] == 3:
        msg = "the worker died"
        raise RuntimeError(msg)
    return {"reason": "unsupported", "detail": None}


async def test_a_preview_that_fails_to_read_is_null_while_the_other_runs_answer(
    previews_in_a_thread, local_client, monkeypatch
):
    monkeypatch.setattr("damnit_api.runs.preview_pool.read_preview", fail_on_run_3)

    response = await local_client.post(
        "/graphql",
        json={"query": preview_query(DATA_FIELDS, runs=[1, 3], names=["trace"])},
    )

    payload = response.json()
    previews = {
        run["run"]: run["cells"][0]["preview"] for run in payload["data"]["runs"]
    }
    assert previews == {
        1: {
            "__typename": "PreviewUnavailable",
            "reason": "unsupported",
            "detail": None,
        },
        3: None,
    }
    assert [error["message"] for error in payload["errors"]] == ["the worker died"]


async def test_a_preview_with_no_data_selected_reads_only_the_headers(
    previews_in_a_thread, local_client, mocker
):
    read = mocker.spy(VariableData, "read")
    preview_data = mocker.spy(VariableData, "preview_data")

    previews = await fetch_previews(
        local_client, TYPE_FIELDS, runs=[1], names=["long_trace", "frame_stack"]
    )

    # The stored shape, where the data would come back downsampled to 10,000
    assert previews[1]["long_trace"]["shape"] == [12_000]
    assert previews[1]["frame_stack"]["dims"] == ["frame"]
    # The answer cannot show a read that never ran, so the spies check for one
    assert read.call_count == 0
    assert preview_data.call_count == 0


async def test_a_previews_data_carries_the_time_its_value_was_computed(local_client):
    query = f"""
        query {{
          runs(
            database: {{proposal: "{PROPOSAL}"}}
            ids: [{{proposal: "{PROPOSAL}", run: 1}}]
          ) {{
            cells(names: ["trace"]) {{
              computed_at
              preview {{ ... on PreviewData {{ computed_at }} }}
            }}
          }}
        }}
    """

    data = await post_query(local_client, query)

    cell = data["runs"][0]["cells"][0]
    assert cell["computed_at"] is not None
    assert cell["preview"]["computed_at"] == cell["computed_at"]


async def test_a_preview_selected_twice_reads_its_data_when_either_selects_it(
    local_client,
):
    query = f"""
        query {{
          runs(
            database: {{proposal: "{PROPOSAL}"}}
            ids: [{{proposal: "{PROPOSAL}", run: 1}}]
          ) {{
            cells(names: ["trace"]) {{
              preview {{ {TYPE_FIELDS} }}
              preview {{ ... on PreviewData {{ data }} }}
            }}
          }}
        }}
    """

    data = await post_query(local_client, query)

    preview = data["runs"][0]["cells"][0]["preview"]
    assert preview["dtype"] == "array1d"
    assert preview["data"] is not None


async def test_the_header_type_of_every_preview_matches_its_data_type(local_client):
    headers = await fetch_previews(local_client, TYPE_FIELDS)
    full = await fetch_previews(local_client, DATA_FIELDS)

    def types(previews):
        return {
            (run, name): preview.get("dtype") or preview["reason"]
            for run, cells in previews.items()
            for name, preview in cells.items()
        }

    assert types(headers) == types(full)
    assert types(full)[1, "shutter_open"] == "boolean"
    assert types(full)[1, "labels"] == "string"
    assert types(full)[1, "complex_spectrum"] == "unsupported"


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
        "comment",
        "added_at",
        "n_trains",
        "sample_name",
        "trace",
        "sample_x.position",
    }
