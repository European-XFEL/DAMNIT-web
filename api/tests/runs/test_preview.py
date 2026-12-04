import base64
import shutil

import h5py
import numpy as np
import pytest
import xarray as xr

from damnit_api.runs.preview import (
    Header,
    Loaded,
    Unavailable,
    encode,
    encode_coord,
    read_header,
    read_preview,
    read_preview_type,
)
from damnit_api.shared.const import DamnitType, PreviewReason

from ..conftest import ALL_VALUE_TYPES_DIR


def test_a_coord_of_real_train_ids_decodes_to_the_same_ids():
    train_ids = np.array([2_693_679_154, 2_693_679_155], dtype=np.uint64)

    encoded = encode_coord(train_ids)

    decoded = np.frombuffer(base64.b64decode(encoded), dtype="<f8")
    assert decoded.astype(np.uint64).tolist() == [2_693_679_154, 2_693_679_155]


def test_a_date_coord_comes_back_as_iso_text():
    dates = np.array(["2026-01-01T09:00", "2026-01-01T09:10"], dtype="datetime64[s]")

    assert encode_coord(dates) == ["2026-01-01T09:00:00", "2026-01-01T09:10:00"]


@pytest.fixture
def proposal_copy(tmp_path, monkeypatch):
    """Return a copy of the mock proposal, which the preview reads in its place."""
    damnit_dir = shutil.copytree(ALL_VALUE_TYPES_DIR, tmp_path / "damnit")
    monkeypatch.setattr(
        "damnit_api.runs.preview.get_damnit_path", lambda proposal: str(damnit_dir)
    )
    return damnit_dir


def test_a_run_with_no_run_file_has_no_such_variable(proposal_copy):
    (proposal_copy / "extracted_data" / "p999001_r1.h5").unlink()

    preview = read_preview_type(999001, (999001, 1), "trace")

    assert preview == {"reason": "missing", "detail": None}


@pytest.fixture
def all_value_types(monkeypatch):
    monkeypatch.setattr(
        "damnit_api.runs.preview.get_damnit_path",
        lambda proposal: str(ALL_VALUE_TYPES_DIR),
    )


@pytest.mark.usefixtures("all_value_types")
def test_a_text_array_previews_as_its_first_string_in_both_reads():
    header = read_preview_type(999001, (999001, 1), "labels")
    preview = read_preview(999001, (999001, 1), "labels")

    assert header == {"dtype": "string", "name": "labels", "dims": [], "shape": []}
    assert preview["dtype"] == "string"
    assert preview["data"] == "low"


@pytest.mark.usefixtures("all_value_types")
def test_a_complex_explicit_preview_is_unsupported_in_both_reads():
    header = read_preview_type(999001, (999001, 1), "complex_spectrum")
    preview = read_preview(999001, (999001, 1), "complex_spectrum")

    assert header == {"reason": "unsupported", "detail": None}
    assert preview == {"reason": "unsupported", "detail": None}


@pytest.mark.usefixtures("all_value_types")
def test_a_grid_of_text_is_unsupported_in_both_reads():
    header = read_preview_type(999001, (999001, 1), "label_grid")
    preview = read_preview(999001, (999001, 1), "label_grid")

    assert header == {"reason": "unsupported", "detail": None}
    assert preview == {"reason": "unsupported", "detail": None}


@pytest.mark.usefixtures("all_value_types")
def test_an_empty_text_array_is_unsupported_in_both_reads():
    header = read_preview_type(999001, (999001, 1), "no_labels")
    preview = read_preview(999001, (999001, 1), "no_labels")

    assert header == {"reason": "unsupported", "detail": None}
    assert preview == {"reason": "unsupported", "detail": None}


@pytest.fixture
def save_trace(proposal_copy):
    """Return a function that saves a DataArray as run 1's `trace`, as DAMNIT does."""
    path = proposal_copy / "extracted_data" / "p999001_r1.h5"

    def save(array):
        with h5py.File(path, "a") as file:
            del file["trace"]
        array.to_netcdf(path, mode="a", engine="h5netcdf", group="trace")
        with h5py.File(path, "a") as file:
            file["trace"].attrs["_damnit_objtype"] = "dataarray"

    return save


def test_a_text_coord_named_data_leaves_a_heatmap_in_both_reads(save_trace):
    labels = np.full((3, 4), "label")
    save_trace(
        xr.DataArray(
            np.ones((3, 4)), dims=("a", "b"), coords={"data": (("a", "b"), labels)}
        )
    )

    header = read_preview_type(999001, (999001, 1), "trace")
    preview = read_preview(999001, (999001, 1), "trace")

    assert header["dtype"] == "array2d"
    assert preview["dtype"] == "array2d"


def test_an_unnamed_dim_keeps_its_name_when_a_coord_is_named_index(save_trace):
    save_trace(
        xr.DataArray(
            np.arange(3.0), dims="dim_0", coords={"index": ("dim_0", [9, 8, 7])}
        )
    )

    header = read_preview_type(999001, (999001, 1), "trace")
    preview = read_preview(999001, (999001, 1), "trace")

    assert header["dims"] == ["dim_0"]
    assert preview["dims"] == ["dim_0"]


# -----------------------------------------------------------------------------
# Headers of plain datasets, as DAMNIT writes an ndarray


@pytest.fixture
def run_file(tmp_path):
    with h5py.File(tmp_path / "p1_r1.h5", "w") as file:
        yield file


def test_a_plain_array_squeezed_to_one_axis_is_typed_against_its_index(run_file):
    run_file.create_dataset("trace/data", data=np.zeros((1, 500)))

    header = read_header(run_file, "trace")

    assert header == Header(DamnitType.ARRAY_1D, ["index"], [500])


def test_a_float_array_of_three_channels_is_no_image(run_file):
    run_file.create_dataset("rgb/data", data=np.zeros((8, 8, 3)))

    header = read_header(run_file, "rgb")

    assert header == Unavailable(PreviewReason.UNSUPPORTED)


def test_a_dataarray_of_datetimes_has_no_preview(tmp_path):
    path = tmp_path / "p1_r1.h5"
    times = np.array(["2026-01-01T09:00", "2026-01-01T09:10"], dtype="M8[ns]")
    xr.DataArray(times, dims="trainId").to_netcdf(
        path, engine="h5netcdf", group="times"
    )

    with h5py.File(path, "a") as file:
        file["times"].attrs["_damnit_objtype"] = "dataarray"
        header = read_header(file, "times")

    assert header == Unavailable(PreviewReason.UNSUPPORTED)


# -----------------------------------------------------------------------------
# Values on the wire


def test_a_line_of_unix_times_keeps_every_second():
    times = xr.DataArray(1_700_000_000.0 + np.arange(3), dims="index")

    encoded = encode(Loaded(times, DamnitType.ARRAY_1D), name="start")

    decoded = np.frombuffer(base64.b64decode(encoded["data"]), dtype="<f8")
    assert decoded.tolist() == [1_700_000_000.0, 1_700_000_001.0, 1_700_000_002.0]
