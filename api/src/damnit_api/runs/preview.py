import base64
import io
from dataclasses import dataclass

import h5py
import numpy as np
import xarray as xr
from damnit.api import Damnit, DataType
from PIL import Image
from tsdownsample import M4Downsampler

from .. import get_logger
from ..shared.const import DamnitType, PreviewReason
from ..utils import b64image
from .sqlite import get_damnit_path

NOT_SUPPORTED_MESSAGE = "Not supported."
NOT_IN_RUN_FILE = "not in the run file"
PREVIEW_LIMIT_BYTES = 256 * 1024**2
UNSUPPORTED_TYPE_HINTS = {
    DataType.DataFrame,
    DataType.Dataset,
    DataType.PlotlyFigure,
    DataType.Series,
}

logger = get_logger()


@dataclass(frozen=True)
class Unavailable:
    reason: PreviewReason
    detail: str | None = None


@dataclass(frozen=True)
class Loaded:
    data: object
    dtype: DamnitType
    attrs: dict | None = None


def get_preview_data(proposal, run_id, variable):
    """Return the preview of one run's variable, as `extracted_data` sends it.

    `run_id` is a `(proposal, run)` pair; a proposal of None reads the
    database's active proposal.
    """
    preview = load_preview(proposal, run_id, variable)
    if isinstance(preview, Unavailable):
        return empty_preview(variable)

    return standardize(
        preview.data, name=variable, dtype=preview.dtype.value, attrs=preview.attrs
    )


def read_preview(proposal, run_id, variable):
    """Return the preview of one run's variable, or why it has none, as a dict.

    Arrays come back as base64 strings, which a worker process hands back
    whole, rather than as lists the API process would rebuild.
    """
    preview = load_preview(proposal, run_id, variable)
    if isinstance(preview, Unavailable):
        return {"reason": preview.reason.value, "detail": preview.detail}

    return encode(preview, name=variable)


def load_preview(proposal, run_id, variable):  # noqa: C901
    """Read the preview of one run's variable, or the reason it has none."""
    path = get_damnit_path(str(proposal))
    try:
        var_data = Damnit(path)[*run_id, variable]
    except KeyError:
        return Unavailable(PreviewReason.MISSING)

    data = var_data.preview_data(data_fallback=False)
    if data is not None:
        type_hint = None
    else:
        try:
            type_hint = (
                var_data.type_hint()  # FIX: # pyright: ignore[reportAttributeAccessIssue]
            )
        except KeyError:
            # A comment or another value DAMNIT keeps only in the database
            return Unavailable(PreviewReason.UNSUPPORTED, NOT_IN_RUN_FILE)
        if type_hint in UNSUPPORTED_TYPE_HINTS:
            return Unavailable(PreviewReason.UNSUPPORTED, type_hint.value)

        raw_size = read_raw_size(var_data)
        if raw_size > PREVIEW_LIMIT_BYTES:
            logger.warning(
                "Preview refused: array too large",
                proposal=proposal,
                run_id=run_id,
                variable=variable,
                raw_bytes=raw_size,
                limit_bytes=PREVIEW_LIMIT_BYTES,
            )
            return too_large(raw_size)

        data = var_data.read()  # FIX: # pyright: ignore[reportAttributeAccessIssue]

    match type(data):
        case np.ndarray:
            # We need to squeeze the data first to get the right Damnit type
            # and to set the right dimension names
            data = data.squeeze()  # FIX: # pyright: ignore[reportAttributeAccessIssue]
        case xr.DataArray:
            data = data.squeeze(  # FIX: # pyright: ignore[reportAttributeAccessIssue]
                drop=True  # FIX: # pyright: ignore[reportCallIssue]
            )

    # Masks come back as bool arrays, from read() as well, and plot as 0 and 1
    if isinstance(data, np.ndarray | xr.DataArray) and data.dtype == bool:
        data = data.astype(np.uint8)
    if isinstance(data, np.ndarray | xr.DataArray) and not is_plottable(data.dtype):
        return Unavailable(PreviewReason.UNSUPPORTED)

    try:
        dtype = get_damnit_type(data, type_hint=type_hint)
    except ValueError:
        return Unavailable(PreviewReason.UNSUPPORTED)

    attrs = None
    match dtype:
        case DamnitType.ARRAY_1D | DamnitType.ARRAY_2D:
            data = get_array(data)
        case DamnitType.IMAGE:
            attrs = {
                "shape": list(
                    data.shape[:2]  # FIX: # pyright: ignore[reportAttributeAccessIssue]
                )
            }
            data = get_png(data)

    return Loaded(data, dtype, attrs)


def too_large(raw_size):
    detail = f"{raw_size} bytes, over the limit of {PREVIEW_LIMIT_BYTES}"
    return Unavailable(PreviewReason.TOO_LARGE, detail)


def read_raw_size(var_data):
    with h5py.File(var_data.file) as f:
        return raw_size(f[var_data.name])


def raw_size(group):
    """Return the size in bytes of a group's datasets, from the HDF5 headers.

    The size is shape times itemsize, so it reads no data and ignores compression.
    """
    return sum(obj.nbytes for obj in group.values() if isinstance(obj, h5py.Dataset))


def get_png(data):
    image_obj = Image.fromarray(np.asarray(data))

    with io.BytesIO() as buffer:
        image_obj.save(buffer, format="PNG")
        return b64image(buffer.getvalue())


def get_array(data):
    array = to_dataarray(data)
    if np.issubdtype(array.dtype, np.floating):
        # The plot gets an infinity as null anyway, and one would take a block's
        # mean and the color range's top. An integer array holds none.
        finite = np.isfinite(array.values)
        if not finite.all():
            array = array.where(finite)
    array = downsample(array)

    return with_attributes(array)


# -----------------------------------------------------------------
# Types


def get_damnit_type(data, *, type_hint=None):  # noqa: C901
    match type_hint:
        case DataType.Image:
            if is_rgb(data):
                return DamnitType.IMAGE
            raise ValueError(NOT_SUPPORTED_MESSAGE)
        case DataType.Timestamp:
            return DamnitType.TIMESTAMP
        case None:
            if np.isscalar(data):
                if isinstance(data, str):
                    return DamnitType.STRING
                if isinstance(data, bool | np.bool_):
                    return DamnitType.BOOLEAN
                if isinstance(data, int | float | np.integer | np.floating):
                    return DamnitType.NUMBER
                raise ValueError(NOT_SUPPORTED_MESSAGE)
        case DataType.Dataset | DataType.PlotlyFigure:
            raise ValueError(NOT_SUPPORTED_MESSAGE)

    if not isinstance(data, xr.DataArray | np.ndarray):
        raise ValueError(NOT_SUPPORTED_MESSAGE)

    match data.ndim:
        case 1:
            return DamnitType.ARRAY_1D
        case 2:
            return DamnitType.ARRAY_2D
        case 3 if type_hint is None and is_rgb(data):
            return DamnitType.IMAGE
        case _:
            raise ValueError(NOT_SUPPORTED_MESSAGE)


def is_rgb(data):
    """Return whether `data` is a uint8 RGB or RGBA array, (H, W, 3) or (H, W, 4).

    PIL writes only uint8 color arrays as PNG.
    """
    return (
        isinstance(data, xr.DataArray | np.ndarray)
        and data.ndim == 3
        and data.shape[-1] in (3, 4)
        and data.dtype == np.uint8
    )


# -----------------------------------------------------------------
# DataArray


def to_dataarray(array):
    match type(array):
        case np.ndarray:
            array = xr.DataArray(array)
        case xr.DataArray:
            pass  # Already in the desired data type
        case _:
            raise ValueError(NOT_SUPPORTED_MESSAGE)

    array = rename_dims(array)
    array = reset_multiindexes(array)
    return fill_coords(array)


def rename_dims(array):
    match array.ndim:
        case 1:
            dims = ["index"]
        case 2:
            dims = ["y", "x"]
        case _:
            raise ValueError(NOT_SUPPORTED_MESSAGE)

    renamed = {dim: dims[i] for i, dim in enumerate(array.dims) if dim == f"dim_{i}"}
    if renamed:
        array = array.rename(renamed)
    return array


def reset_multiindexes(array):
    """Turn each stacked dim back into plain level coordinates.

    DAMNIT 0.4.1's `read()` rebuilds a saved MultiIndex, whose values would
    reach the plot as tuples. The preview plots a stacked dim against its
    position instead, as DAMNIT's GUI does.
    """
    stacked = [
        dim
        for dim in array.dims
        if isinstance(array.xindexes.get(dim), xr.indexes.PandasMultiIndex)
    ]
    if not stacked:
        return array

    return array.reset_index(stacked)


def fill_coords(array):
    missing = {
        dim: np.arange(array.sizes[dim])
        for dim in array.dims
        if dim not in array.coords
    }

    if missing:
        array = array.assign_coords(**missing)

    return array


def downsample(data_array, *, max_points_1d: int = 10_000, max_points_2d: int = 1_000):
    """Shrink each axis longer than its cap, after sorting the axes.

    A 1-D array keeps the points M4 picks for a line, each with its own
    coordinate. A 2-D array takes the mean of whole-number blocks on each axis
    over its cap, and drops the rows or columns left over at the end.
    """
    data_array = sort_axes(data_array)

    match data_array.ndim:
        case 1:
            if data_array.size <= max_points_1d:
                return data_array

            coord = data_array[data_array.dims[0]].values
            values = data_array.values
            # M4 bins x from its first to its last value, which a NaN or inf breaks
            has_x = is_numeric(coord) and np.isfinite(coord).all()
            series = (coord, values) if has_x else (values,)
            picks = M4Downsampler().downsample(
                *map(as_m4_input, series), n_out=max_points_1d
            )
            return data_array[np.unique(picks)]
        case 2:
            windows = {
                dim: int(np.ceil(size / max_points_2d))
                for dim, size in data_array.sizes.items()
                if size > max_points_2d
            }
            if not windows:
                return data_array

            # A mean of labels fails, so a block takes its first label instead.
            coord_func = {
                name: first_label
                for name, coord in data_array.coords.items()
                if not is_numeric(coord)
            }
            coarse = data_array.coarsen(windows, boundary="trim", coord_func=coord_func)
            return coarse.mean()
        case _:
            message = "Downsampling is only supported for 1D or 2D arrays"
            raise RuntimeError(message)


def first_label(values, axis):
    """Return the first label of each block, whose axes `coarsen` passes in `axis`."""
    index = tuple(0 if i in axis else slice(None) for i in range(values.ndim))
    return values[index]


def as_m4_input(values):
    """Return `values` contiguous and of a type that tsdownsample takes.

    It refuses some types, such as an int8 x or a big-endian y, so all but dates
    become float64.
    """
    if values.dtype.kind in "mM":
        return np.ascontiguousarray(values)
    return np.ascontiguousarray(values, dtype=np.float64)


def sort_axes(data_array):
    """Sort each numeric axis that is not increasing, as Plotly draws in order.

    Text labels keep the order they came in, which an alphabetical sort would
    lose. Sorting copies the array, so only the axes that need it are sorted.
    """
    unsorted = [
        dim
        for dim in data_array.dims
        if is_numeric(data_array[dim])
        and not data_array.indexes[dim].is_monotonic_increasing
    ]
    return data_array.sortby(unsorted) if unsorted else data_array


def is_numeric(values):
    """Return whether `values` are numbers, dates or durations, which have a mean."""
    return values.dtype.kind in "iufmM"


def with_attributes(array):
    match array.ndim:
        case 2:
            vmin = np.nanquantile(array, 0.01, method="nearest")
            vmax = np.nanquantile(array, 0.99, method="nearest")
            array.attrs["colormap_range"] = [vmin, vmax]

    array.attrs["shape"] = list(array.shape)

    return array


# -----------------------------------------------------------
# Standardization


def standardize(data, *, name="default", dtype=None, attrs=None):
    """This uses the xarray.DataArray format, with added dtype."""
    match type(data):
        case xr.DataArray:
            result = data.to_dict()
            result["coords"] = {
                dim: coord["data"] for dim, coord in result["coords"].items()
            }
        case _:
            result = {
                "data": data,
                "attrs": {},
            }

    if attrs:
        result["attrs"].update(attrs)

    if not result.get("name"):
        result["name"] = name

    if dtype is not None:
        result["dtype"] = dtype

    return result


def empty_preview(name):
    return standardize(None, name=name, dtype=DamnitType.NONE.value)


def is_plottable(dtype):
    """Return whether values of `dtype` plot as numbers: real numbers or bools."""
    return any(
        np.issubdtype(dtype, kind) for kind in (np.integer, np.floating, np.bool_)
    )


# -----------------------------------------------------------------------------
# Encoding


def encode(preview, *, name):
    """Return a loaded preview with its arrays as base64 of little-endian bytes.

    A line's values and numeric coords go as float64, since float32 steps by 128
    at a Unix time. A heatmap's values go as float32, finer than any color scale.
    """
    data = preview.data
    attrs = preview.attrs or {}

    match preview.dtype:
        case DamnitType.ARRAY_1D | DamnitType.ARRAY_2D:
            return {
                "dtype": preview.dtype.value,
                "name": data.name or name,
                "dims": list(data.dims),
                "shape": list(data.shape),
                "coords": {
                    coord: encode_coord(values.values)
                    for coord, values in data.coords.items()
                },
                "attrs": {**data.attrs, **attrs},
                "data": to_base64(
                    data.values,
                    "<f8" if preview.dtype is DamnitType.ARRAY_1D else "<f4",
                ),
            }
        case DamnitType.IMAGE:
            return {
                "dtype": preview.dtype.value,
                "name": name,
                "dims": ["y", "x"],
                "shape": attrs["shape"],
                "coords": None,
                "attrs": attrs,
                "data": data,
            }
        case _:
            return {
                "dtype": preview.dtype.value,
                "name": name,
                "dims": [],
                "shape": [],
                "coords": None,
                "attrs": attrs,
                "data": data.item() if isinstance(data, np.generic) else data,
            }


def encode_coord(values):
    """Return numeric coords as base64 float64, dates as ISO text, others as a list."""
    if values.dtype.kind in "iuf":
        return to_base64(values, "<f8")
    if values.dtype.kind == "M":
        return np.datetime_as_string(values).tolist()
    return values.tolist()


def to_base64(values, dtype):
    return base64.b64encode(np.ascontiguousarray(values, dtype=dtype).tobytes()).decode(
        "ascii"
    )
