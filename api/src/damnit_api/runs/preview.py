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
from .session import get_damnit_path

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

    def to_dict(self):
        return {"reason": self.reason.value, "detail": self.detail}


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
        return preview.to_dict()

    return encode(preview, name=variable)


def load_preview(proposal, run_id, variable):  # ruff: ignore[complex-structure]  # one return per reason a preview is missing
    """Read the preview of one run's variable, or the reason it has none."""
    var_data = find_variable(proposal, run_id, variable)
    if var_data is None:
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

        size, header = read_size_and_text(var_data, type_hint)
        if size > PREVIEW_LIMIT_BYTES:
            logger.warning(
                "Preview refused: array too large",
                proposal=proposal,
                run_id=run_id,
                variable=variable,
                raw_bytes=size,
                limit_bytes=PREVIEW_LIMIT_BYTES,
            )
            return too_large(size)

        # Before `read()`, which raises IndexError on an empty text array, still in
        # DAMNIT 0.4.1
        if isinstance(header, Unavailable):
            return header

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


def find_variable(proposal, run_id, variable):
    """Return DAMNIT's record of one run's variable, or None when it has none.

    A run with no run file yet, such as one with only a value typed by hand, has
    none: DAMNIT opens the file to list a run's variables.
    """
    damnit = Damnit(get_damnit_path(str(proposal)))
    try:
        return damnit[*run_id, variable]
    except (KeyError, FileNotFoundError):
        return None


def too_large(raw_bytes):
    detail = f"{raw_bytes} bytes, over the limit of {PREVIEW_LIMIT_BYTES}"
    return Unavailable(PreviewReason.TOO_LARGE, detail)


def read_size_and_text(var_data, type_hint):
    """Return a variable's raw size in bytes, and its text header or None.

    Only a plain dataset reads as text, as in `read_header`: a DataArray's `data`
    can be a coord.
    """
    with h5py.File(var_data.file) as f:
        size = raw_size(f[var_data.name])
        dset = f.get(f"{var_data.name}/data")
        if type_hint is None and isinstance(dset, h5py.Dataset) and is_text(dset):
            return size, text_header(dset)

        return size, None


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


# -----------------------------------------------------------------------------
# Types


def get_damnit_type(data, *, type_hint=None):  # ruff: ignore[complex-structure]  # one branch per type hint and shape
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
        and is_rgb_shape(data.shape)
        and data.dtype == np.uint8
    )


def is_rgb_shape(shape):
    return len(shape) == 3 and shape[-1] in (3, 4)


# -----------------------------------------------------------------------------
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
    if array.ndim not in (1, 2):
        raise ValueError(NOT_SUPPORTED_MESSAGE)

    names = default_dim_names(array.dims, array.coords)
    renamed = {
        dim: name for dim, name in zip(array.dims, names, strict=True) if dim != name
    }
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


# -----------------------------------------------------------------------------
# Header read


@dataclass(frozen=True)
class Header:
    dtype: DamnitType
    dims: list[str]
    shape: list[int]


def read_preview_type(proposal, run_id, variable):
    """Return a preview's dtype, dims and shape, or why it has none, as a dict.

    It reads the run file's headers and no data, so a plot can type every run
    before it fetches any. Its rules follow what `load_preview` decides.
    """
    var_data = find_variable(proposal, run_id, variable)
    if var_data is None:
        return Unavailable(PreviewReason.MISSING).to_dict()

    with h5py.File(var_data.file) as file:
        header = read_header(
            file,
            var_data.name,  # FIX: # pyright: ignore[reportAttributeAccessIssue]
        )
    if isinstance(header, Unavailable):
        return header.to_dict()

    return {
        "dtype": header.dtype.value,
        "name": variable,
        "dims": header.dims,
        "shape": header.shape,
    }


def read_header(file, name):
    explicit = file.get(f".preview/{name}")
    if explicit is not None:
        header = explicit_header(explicit)
        if header is not None:
            return header

    group = file.get(name)
    if not isinstance(group, h5py.Group):
        return Unavailable(PreviewReason.UNSUPPORTED, NOT_IN_RUN_FILE)

    type_hint = type_hint_of(group)
    if type_hint in UNSUPPORTED_TYPE_HINTS:
        return Unavailable(PreviewReason.UNSUPPORTED, type_hint.value)

    size = raw_size(group)
    if size > PREVIEW_LIMIT_BYTES:
        return too_large(size)

    match type_hint:
        case DataType.Image:
            return image_header(group["data"])
        case DataType.Timestamp:
            return Header(DamnitType.TIMESTAMP, [], [])
        case DataType.DataArray:
            return array_header(data_variable(group), image=False)
        case _:
            return dataset_header(group["data"])


def image_header(dset):
    """Return the header of an image-typed dataset, which must hold RGB pixels."""
    header = array_header(dset)
    if isinstance(header, Header) and header.dtype is DamnitType.IMAGE:
        return header

    return Unavailable(PreviewReason.UNSUPPORTED)


def dataset_header(dset):
    if is_text(dset):
        return text_header(dset)
    if dset.ndim == 0:
        return scalar_header(dset.dtype)

    return array_header(dset)


def is_text(dset):
    return h5py.check_string_dtype(dset.dtype) is not None


def text_header(dset):
    """Return the header of a text dataset, typed as DAMNIT's `read()` returns it.

    It reads a text array back as its first item, which is a string only in a
    1-D array that has one.
    """
    if dset.ndim == 0 or (dset.ndim == 1 and len(dset) > 0):
        return Header(DamnitType.STRING, [], [])

    return Unavailable(PreviewReason.UNSUPPORTED)


def explicit_header(obj):
    """Return the header of a `.preview/` entry, or None where DAMNIT ignores it."""
    if isinstance(obj, h5py.Group):
        datasets = [d for d in obj.values() if isinstance(d, h5py.Dataset)]
        if any(d.ndim >= 3 and not is_rgb_shape(d.shape) for d in datasets):
            return None

        dset = data_variable(obj)
        if dset.ndim == 0 or not damnit_keeps_preview(dset.dtype):
            return None

        return array_header(dset)

    match type_hint_of(obj):
        case DataType.Series | DataType.PlotlyFigure as type_hint:
            return Unavailable(PreviewReason.UNSUPPORTED, type_hint.value)

    if not damnit_keeps_preview(obj.dtype) or not (
        obj.ndim in (1, 2) or is_rgb_shape(obj.shape)
    ):
        return None

    return array_header(obj)


def type_hint_of(obj):
    """Return the DataType DAMNIT wrote on a group or dataset, or None."""
    objtype = obj.attrs.get("_damnit_objtype", "")
    return DataType(objtype) if objtype else None


def data_variable(group):
    """Return the dataset of a netCDF group that holds the values, not a coord."""
    datasets = {n: d for n, d in group.items() if isinstance(d, h5py.Dataset)}
    coords = set()
    for dset in datasets.values():
        coords.update(coord_names(dset))
    candidates = [
        d
        for n, d in datasets.items()
        if n not in coords and d.attrs.get("CLASS") != b"DIMENSION_SCALE"
    ]
    return max(candidates or datasets.values(), key=lambda d: d.ndim)


def coord_names(dset):
    """Return the coords a netCDF dataset names in its `coordinates` attribute."""
    return str(dset.attrs.get("coordinates", "")).split()


def scalar_header(dtype):
    if np.issubdtype(dtype, np.bool_):
        return Header(DamnitType.BOOLEAN, [], [])
    if np.issubdtype(dtype, np.integer) or np.issubdtype(dtype, np.floating):
        return Header(DamnitType.NUMBER, [], [])
    return Unavailable(PreviewReason.UNSUPPORTED)


def array_header(dset, *, image=True):
    """Return the header of an array, squeezed as `load_preview` squeezes it."""
    if not is_plottable(dset.dtype) or is_netcdf_time(dset):
        return Unavailable(PreviewReason.UNSUPPORTED)

    kept = [i for i, size in enumerate(dset.shape) if size != 1]
    shape = [dset.shape[i] for i in kept]
    # A plain array's dims are numbered after the squeeze, as xarray numbers them
    dims = [dim_name(dset, axis) or f"dim_{i}" for i, axis in enumerate(kept)]
    coords = coord_names(dset)

    match len(shape):
        case 1:
            return Header(DamnitType.ARRAY_1D, default_dim_names(dims, coords), shape)
        case 2:
            return Header(DamnitType.ARRAY_2D, default_dim_names(dims, coords), shape)
        # PIL writes only uint8 pixels, and `load_preview` turns bool into uint8
        case 3 if image and is_rgb_shape(shape) and dset.dtype in (np.uint8, bool):
            return Header(DamnitType.IMAGE, ["y", "x"], shape[:2])
        case _:
            return Unavailable(PreviewReason.UNSUPPORTED)


def dim_name(dset, axis):
    """Return the name netCDF gave an axis, or None for a plain dataset."""
    scales = dset.dims[axis]
    if len(scales) == 0:
        return None
    return scales[0].name.rsplit("/", 1)[-1]


def default_dim_names(dims, coords):
    """Return a 1-D or 2-D array's dims with xarray's `dim_0` names made readable.

    A readable name that a dim or a coord already has is left unused.
    """
    defaults = ["index"] if len(dims) == 1 else ["y", "x"]
    taken = {*dims, *coords}
    return [
        defaults[i] if dim == f"dim_{i}" and defaults[i] not in taken else dim
        for i, dim in enumerate(dims)
    ]


def damnit_keeps_preview(dtype):
    """Return whether DAMNIT keeps an explicit preview of `dtype`, even one that
    does not plot, such as a complex array."""
    return is_plottable(dtype) or np.issubdtype(dtype, np.complexfloating)


def is_plottable(dtype):
    """Return whether values of `dtype` plot as numbers: real numbers or bools."""
    return any(
        np.issubdtype(dtype, kind) for kind in (np.integer, np.floating, np.bool_)
    )


def is_netcdf_time(dset):
    """Return whether netCDF stored `dset` as datetimes or timedeltas, as integers."""
    units = str(dset.attrs.get("units", ""))
    return " since " in units or str(dset.attrs.get("dtype", "")).startswith(
        "timedelta"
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
            dims, shape = ["y", "x"], attrs["shape"]
        case _:
            dims, shape = [], []
            if isinstance(data, np.generic):
                data = data.item()

    return {
        "dtype": preview.dtype.value,
        "name": name,
        "dims": dims,
        "shape": shape,
        "coords": None,
        "attrs": attrs,
        "data": data,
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
