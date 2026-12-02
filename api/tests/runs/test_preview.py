import base64

import numpy as np
import xarray as xr

from damnit_api.runs.preview import Loaded, encode, encode_coord
from damnit_api.shared.const import DamnitType


def test_a_coord_of_real_train_ids_decodes_to_the_same_ids():
    train_ids = np.array([2_693_679_154, 2_693_679_155], dtype=np.uint64)

    encoded = encode_coord(train_ids)

    decoded = np.frombuffer(base64.b64decode(encoded), dtype="<f8")
    assert decoded.astype(np.uint64).tolist() == [2_693_679_154, 2_693_679_155]


def test_a_date_coord_comes_back_as_iso_text():
    dates = np.array(["2026-01-01T09:00", "2026-01-01T09:10"], dtype="datetime64[s]")

    assert encode_coord(dates) == ["2026-01-01T09:00:00", "2026-01-01T09:10:00"]


# -----------------------------------------------------------------------------
# Values on the wire


def test_a_line_of_unix_times_keeps_every_second():
    times = xr.DataArray(1_700_000_000.0 + np.arange(3), dims="index")

    encoded = encode(Loaded(times, DamnitType.ARRAY_1D), name="start")

    decoded = np.frombuffer(base64.b64decode(encoded["data"]), dtype="<f8")
    assert decoded.tolist() == [1_700_000_000.0, 1_700_000_001.0, 1_700_000_002.0]
