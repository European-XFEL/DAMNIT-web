from dataclasses import dataclass

import numpy as np
import plotly.graph_objects as go
import pytest
import xarray as xr
from damnit.api import DataType
from numpy.testing import assert_array_equal

from damnit_api.runs.preview import (
    NOT_SUPPORTED_MESSAGE,
    downsample,
    get_array,
    get_damnit_type,
    get_preview_data,
    standardize,
    to_dataarray,
)
from damnit_api.shared.const import DamnitType

# -----------------------------------------------------------------------------
# get_damnit_type


@dataclass
class ExtractedData:
    value: object
    dtype: DamnitType | None = None
    type_hint: DataType | None = None


scalars = [
    pytest.param(ExtractedData(value="foo", dtype=DamnitType.STRING), id="a string"),
    pytest.param(ExtractedData(value=1234, dtype=DamnitType.NUMBER), id="an int"),
    pytest.param(ExtractedData(value=False, dtype=DamnitType.BOOLEAN), id="a bool"),
]
images = [
    pytest.param(
        ExtractedData(
            value=np.random.randint(0, 256, (2, 3, 4), dtype=np.uint8),
            type_hint=DataType.Image,
            dtype=DamnitType.IMAGE,
        ),
        id="an image-typed array",
    ),
    pytest.param(
        ExtractedData(
            value=xr.DataArray(np.random.randint(0, 256, (2, 3, 4), dtype=np.uint8)),
            dtype=DamnitType.IMAGE,
        ),
        id="an RGB DataArray with no type hint",
    ),
]
ndarrays = [
    pytest.param(
        ExtractedData(value=np.random.rand(10), dtype=DamnitType.ARRAY_1D),
        id="a 1-D array",
    ),
    pytest.param(
        ExtractedData(value=np.random.rand(4, 3), dtype=DamnitType.ARRAY_2D),
        id="a 2-D array",
    ),
]
dataarrays = [
    pytest.param(
        ExtractedData(
            value=xr.DataArray(np.random.rand(10)),
            type_hint=DataType.DataArray,
            dtype=DamnitType.ARRAY_1D,
        ),
        id="a 1-D DataArray",
    ),
    pytest.param(
        ExtractedData(
            value=xr.DataArray(np.random.rand(4, 3)),
            type_hint=DataType.DataArray,
            dtype=DamnitType.ARRAY_2D,
        ),
        id="a 2-D DataArray",
    ),
]
datasets = [
    pytest.param(
        ExtractedData(
            value=xr.Dataset(
                {
                    "a": ("x", np.random.rand(10)),
                    "b": ("x", np.random.rand(10)),
                },
                coords={"x": np.arange(10)},
            ),
            type_hint=DataType.Dataset,
        ),
        id="a Dataset",
    ),
]
figures = [
    pytest.param(
        ExtractedData(value=go.Figure(go.Scatter(y=np.random.rand(10)))),
        id="a plotly figure",
    ),
]
images_not_rgb = [
    pytest.param(
        ExtractedData(value="not an image", type_hint=DataType.Image),
        id="an image-typed string",
    ),
    pytest.param(
        ExtractedData(value=np.arange(10, dtype=np.uint8), type_hint=DataType.Image),
        id="an image-typed 1-D array",
    ),
    pytest.param(
        ExtractedData(value=np.random.rand(2, 3, 3), type_hint=DataType.Image),
        id="an image-typed float RGB-shaped array",
    ),
]


@pytest.mark.parametrize(
    "data",
    scalars + images + ndarrays + dataarrays,
)
def test_get_damnit_type_valid(data):
    assert get_damnit_type(data.value, type_hint=data.type_hint) is data.dtype


@pytest.mark.parametrize(
    "data",
    datasets + figures + images_not_rgb,
)
def test_get_damnit_type_unsupported(data):
    with pytest.raises(ValueError, match=NOT_SUPPORTED_MESSAGE):
        get_damnit_type(data.value, type_hint=data.type_hint)


# -----------------------------------------------------------------------------
# to_dataarray


def test_to_dataarray_1d_ndarray():
    data = np.random.rand(10)
    assert to_dataarray(data).equals(
        xr.DataArray(data, dims=["index"], coords={"index": np.arange(data.shape[0])})
    )


def test_to_dataarray_2d_ndarray():
    data = np.random.rand(4, 3)
    assert to_dataarray(data).equals(
        xr.DataArray(
            data,
            dims=["y", "x"],
            coords={
                "y": np.arange(data.shape[0]),
                "x": np.arange(data.shape[1]),
            },
        )
    )


def test_to_dataarray_1d_dataarray_no_coords():
    data = xr.DataArray(
        np.random.rand(10),
    )
    assert to_dataarray(data).equals(
        xr.DataArray(
            data.values,
            dims=["index"],
            coords={"index": np.arange(data.shape[0])},
        )
    )


def test_to_dataarray_1d_dataarray_with_coords():
    data = xr.DataArray(
        np.random.rand(4),
        dims=["trains"],
        coords={"trains": [1000, 1001, 1002, 1003]},
    )
    assert to_dataarray(data).equals(data)  # No change


def test_to_dataarray_2d_dataarray_no_coords():
    data = xr.DataArray(
        np.random.rand(4, 3),
    )
    assert to_dataarray(data).equals(
        xr.DataArray(
            data.values,
            dims=["y", "x"],
            coords={
                "y": np.arange(data.shape[0]),
                "x": np.arange(data.shape[1]),
            },
        )
    )


def test_to_dataarray_2d_dataarray_with_coords():
    data = xr.DataArray(
        np.random.rand(4, 3),
        dims=["trains", "pulses"],
        coords={
            "trains": [1000, 1001, 1002, 1003],
            "pulses": [
                0,
                1,
                2,
            ],
        },
    )
    assert to_dataarray(data).equals(data)  # No change


@pytest.mark.parametrize("data", scalars + datasets)
def test_to_data_array_unsupported(data):
    with pytest.raises(ValueError, match=NOT_SUPPORTED_MESSAGE):
        to_dataarray(data.value)


# -----------------------------------------------------------------------------
# downsample


def test_downsample_keeps_a_narrow_spike_and_dip_of_a_long_trace():
    data = np.random.default_rng(0).normal(0, 0.1, 12_000)
    data[3] = 5.0
    data[9] = -2.0

    actual = downsample(to_dataarray(data))

    assert actual.size <= 10_000
    assert actual.max() == pytest.approx(5.0)
    assert actual.min() == pytest.approx(-2.0)


def test_downsample_keeps_each_point_of_a_flat_trace_once():
    # M4 picks a flat bin's first point as its lowest and highest too
    actual = downsample(to_dataarray(np.zeros(12_000)))

    assert actual.size <= 10_000
    assert actual.indexes["index"].is_unique


def test_downsample_keeps_the_spike_of_a_long_trace_labeled_with_text():
    data = np.zeros(12_000)
    data[3] = 5.0
    labels = [f"pulse {i:05d}" for i in range(12_000)]

    actual = downsample(xr.DataArray(data, dims=["pulse"], coords={"pulse": labels}))

    assert actual.size <= 10_000
    assert actual.sel(pulse="pulse 00003") == pytest.approx(5.0)


def test_downsample_keeps_a_gap_of_a_long_trace_that_spans_a_bin():
    # A narrower gap goes, as the preview is too coarse to draw it
    data = np.ones(12_000)
    data[6_000:6_020] = np.nan

    actual = downsample(to_dataarray(data))

    assert np.isnan(actual).any()


def test_downsample_keeps_the_spike_of_a_long_trace_with_a_missing_coordinate():
    data = np.zeros(12_000)
    data[3] = 5.0
    positions = np.arange(12_000, dtype=float)
    positions[50] = np.nan

    actual = downsample(
        xr.DataArray(data, dims=["position"], coords={"position": positions})
    )

    assert actual.max() == pytest.approx(5.0)


def test_downsample_keeps_the_spike_of_a_long_big_endian_trace():
    # HDF5 keeps the byte order a file was written in
    data = np.zeros(12_000, dtype=">i4")
    data[3] = 5
    positions = np.arange(12_000, dtype=">f8")

    actual = downsample(
        xr.DataArray(data, dims=["position"], coords={"position": positions})
    )

    assert actual.max() == 5


def test_downsample_sorts_a_trace_whose_points_came_out_of_order():
    data = xr.DataArray(
        [30.0, 10.0, 20.0], dims=["trains"], coords={"trains": [3, 1, 2]}
    )

    actual = downsample(data)

    assert_array_equal(actual.coords["trains"], [1, 2, 3])
    assert_array_equal(actual, [10.0, 20.0, 30.0])


def test_downsample_keeps_the_order_of_a_trace_labeled_with_text():
    data = xr.DataArray(
        [1.0, 2.0, 3.0], dims=["level"], coords={"level": ["low", "medium", "high"]}
    )

    actual = downsample(data)

    assert_array_equal(actual.coords["level"], ["low", "medium", "high"])


def test_downsample_averages_whole_blocks_of_the_long_axis_of_a_narrow_array():
    data = xr.DataArray(
        np.arange(1_201 * 20).reshape(1_201, 20),
        dims=["y", "x"],
        coords={"y": np.arange(1_201) * 0.5 + 100, "x": np.arange(20)},
    )

    actual = downsample(data)

    # Blocks of 2 rows, so the last row is left over and dropped
    assert actual.shape == (600, 20)
    assert_array_equal(actual.coords["y"][:2], [100.25, 101.25])
    assert_array_equal(actual[0, :3], [10.0, 11.0, 12.0])


def test_downsample_averages_a_heatmap_after_sorting_its_rows():
    rows = np.concatenate([np.arange(600, 1_200), np.arange(600)])
    data = xr.DataArray(
        rows[:, np.newaxis] * np.ones(20),
        dims=["y", "x"],
        coords={"y": rows, "x": np.arange(20)},
    )

    actual = downsample(data)

    assert_array_equal(actual.coords["y"][:3], [0.5, 2.5, 4.5])
    assert_array_equal(actual[:3, 0], [0.5, 2.5, 4.5])


def test_downsample_labels_a_block_of_text_rows_with_its_first_label():
    labels = [f"train {i:04d}" for i in reversed(range(1_200))]
    data = xr.DataArray(
        np.ones((1_200, 20)),
        dims=["train", "x"],
        coords={"train": labels, "x": np.arange(20)},
    )

    actual = downsample(data)

    assert_array_equal(actual.coords["train"][:2], ["train 1199", "train 1197"])


def test_downsample_averages_a_block_over_its_finite_values_only():
    data = xr.DataArray(
        [
            [np.nan, np.nan, 1.0, 5.0],
            [np.nan, np.nan, 3.0, np.nan],
            [2.0, 4.0, 6.0, 8.0],
            [2.0, 4.0, 6.0, 8.0],
        ],
        dims=["y", "x"],
    )

    actual = downsample(to_dataarray(data), max_points_2d=2)

    assert_array_equal(actual, [[np.nan, 3.0], [3.0, 7.0]])


def test_downsample_keeps_the_gaps_between_the_modules_of_a_detector_image():
    # Shaped like an assembled AGIPD frame, with NaN where no module sits
    image = np.ones((1_352, 1_196))
    image[512:520, :] = np.nan
    image[:, 600:610] = np.nan

    actual = downsample(to_dataarray(image))

    assert actual.shape == (676, 598)
    assert np.isnan(actual[256:260, :]).all()
    assert np.isnan(actual[:, 300:305]).all()
    assert np.isnan(actual).sum() == 4 * 598 + 5 * 676 - 4 * 5


def test_get_array_takes_the_color_range_of_a_heatmap_from_its_finite_values():
    data = np.arange(10_000, dtype=float).reshape(100, 100)
    data[:2] = np.inf

    actual = get_array(data)

    # The 1st and 99th percentiles of the 9,800 finite values, 200 to 9,999
    assert actual.attrs["colormap_range"] == [298.0, 9901.0]


# -----------------------------------------------------------------------------
# standardize


def test_standardize_dataarray():
    name = "some_array"
    dtype = DamnitType.ARRAY_2D
    data = xr.DataArray(
        data=np.random.rand(4, 3),
        name=name,
        dims=["y", "x"],
        coords={
            "y": [0, 1, 2, 3],
            "x": [
                0,
                1,
                2,
            ],
        },
        attrs={},
    )

    actual = standardize(data, dtype=dtype.value)
    assert actual["name"] == name
    assert actual["dtype"] == dtype.value
    assert actual["data"] == data.data.tolist()
    assert actual["dims"] == data.dims
    assert_coords(actual["coords"], data.coords)
    assert actual["attrs"] == data.attrs

    # assert actual == expected


def test_standardize_image():
    name = "some_image"
    dtype = DamnitType.IMAGE
    data = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAoAAAAKCAIAAAACUFjqAAABQUlEQVR4nAE2Acn+ARvURClMomT2KO"  # noqa: E501

    assert standardize(data, name=name, dtype=dtype.value) == {
        "data": data,
        "name": name,
        "dtype": dtype.value,
        "attrs": {},
    }


# -----------------------------------------------------------------------------
# get_preview_data

DAMNIT_CLASS_PATH = "damnit_api.runs.preview.Damnit"


def mock_damnit_class(mocker, *, data, type_hint):
    mocker.patch("damnit_api.runs.preview.get_damnit_path", return_value="/mock/path")
    mocker.patch(
        "damnit_api.runs.preview.read_raw_size", return_value=getattr(data, "nbytes", 0)
    )
    mock_variable = mocker.Mock(
        preview_data=mocker.Mock(return_value=None),
        type_hint=mocker.Mock(return_value=type_hint),
        read=mocker.Mock(return_value=data),
    )
    mock_damnit_cls = mocker.patch(DAMNIT_CLASS_PATH)
    mock_damnit_cls.return_value.__getitem__.return_value = mock_variable


@pytest.mark.parametrize(
    ("dims", "dtype"),
    [
        (["trainId", "pulseId"], DamnitType.ARRAY_1D),
        (["trainId", "pulseId", "pixel"], DamnitType.ARRAY_2D),
    ],
    ids=["a 1-D array", "a 2-D array"],
)
def test_get_preview_data_plots_a_stacked_array_against_its_position(
    mocker, dims, dtype
):
    shape = [2, 3, 4][: len(dims)]
    data = xr.DataArray(
        np.arange(np.prod(shape), dtype=float).reshape(shape),
        dims=dims,
        coords={"trainId": [1000, 1001], "pulseId": [0, 1, 2]},
    ).stack(pulse=["trainId", "pulseId"])

    mock_damnit_class(mocker, data=data, type_hint=DataType.DataArray)
    actual = get_preview_data(proposal=1234, run_id=(None, 1), variable="pulse_energy")

    assert actual["dtype"] == dtype.value
    assert actual["coords"]["pulse"] == [0, 1, 2, 3, 4, 5]
    assert actual["coords"]["trainId"] == [1000, 1000, 1000, 1001, 1001, 1001]
    assert actual["coords"]["pulseId"] == [0, 1, 2, 0, 1, 2]


# -----------------------------------------------------------------------------
# helpers


def assert_coords(actual, expected):
    assert len(actual) == len(expected)
    for (actual_dim, actual_coord), (expected_dim, expected_coord) in zip(
        actual.items(), expected.items(), strict=True
    ):
        assert actual_dim == expected_dim
        assert_array_equal(actual_coord, expected_coord)
