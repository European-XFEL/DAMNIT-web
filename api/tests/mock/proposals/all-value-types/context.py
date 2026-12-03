"""A DAMNIT context file for a mock proposal with every type of value.

It writes a variable for each type of value DAMNIT stores, and one for each case
the preview handles apart. Run 2 has every type of failure. `build_proposals.py`
runs it on mock runs.

The app shows columns in this file's order, and the e2e suite reads only the
columns on screen. So the sections it reads, up to the failures, come first.
"""

import numpy as np
import plotly.graph_objects as go
import xarray as xr
from damnit_ctx import Cell, Group, Variable
from extra_data import SourceNameError
from matplotlib.figure import Figure

FAILED_RUN = 2


def noise(run_number, size):
    return np.random.default_rng(run_number).normal(size=size)


# -----------------------------------------------------------------------------
# Scalars


@Variable(title="Trains", tags="Run details")
def n_trains(run, run_number: "meta#run_number"):
    return 100 + run_number


@Variable(title="Sample", tags="Run details")
def sample_name(run, run_number: "meta#run_number"):
    return f"Sample {run_number:03d}"


@Variable(title="Beam on", tags="Beam")
def beam_on(run, run_number: "meta#run_number"):
    return run_number != 3


# A numpy boolean, as a comparison of numpy values gives, beside beam_on's bool
@Variable(title="Shutter open", tags="Beam")
def shutter_open(run, run_number: "meta#run_number"):
    return np.int64(run_number) % 2 == 1


@Variable(title="Amplitude", tags="Analysis")
def amplitude(run, run_number: "meta#run_number"):
    real, imag = noise(run_number, 2)
    return complex(real, imag)


# -----------------------------------------------------------------------------
# Arrays


@Variable(title="Trace")
def trace(run, run_number: "meta#run_number"):
    return noise(run_number, 200)


@Variable(title="Pulse energy [uJ]")
def pulse_energy(run, run_number: "meta#run_number"):
    train_ids = 1_000_000 + 1000 * run_number + np.arange(100)

    # Its own seed, so its values differ from trace's and fit's
    energy = 500 + 20 * noise(run_number + 100, 100)

    return xr.DataArray(energy, dims="trainId", coords={"trainId": train_ids})


# DAMNIT stores a mask as HDF5 booleans. Not 2-D, since DAMNIT 0.4.0 fails to
# draw the thumbnail of a 2-D bool array.
@Variable(title="High energy")
def high_energy(run, energy: "var#pulse_energy"):
    return energy > 500


# Over the preview's 10,000 points, with a spike one point wide
@Variable(title="Long trace")
def long_trace(run, run_number: "meta#run_number"):
    values = noise(run_number, 12_000).astype(np.float32)
    values[3] = 50.0
    return values


# -----------------------------------------------------------------------------
# Images and figures


@Variable(title="Detector image", tags="Detector")
def detector_image(run, run_number: "meta#run_number"):
    # Not square, so a test can tell rows from columns
    return noise(run_number, (16, 24))


# Under a twentieth as wide as it is tall, with NaN rows as between a detector's
# modules. Smooth, since DAMNIT stores its thumbnail, and one of noise is 100 kB.
@Variable(title="Narrow heatmap", tags="Detector")
def narrow_heatmap(run, run_number: "meta#run_number"):
    rows = np.sin(np.arange(1_200) / 50 + run_number)
    heatmap = np.add.outer(rows, np.linspace(0, 1, 20)).astype(np.float32)
    heatmap[400:440] = np.nan
    return heatmap


# A small figure: DAMNIT stores a figure as uncompressed RGBA pixels
@Variable(title="Trace plot (matplotlib)", tags="Analysis")
def trace_matplotlib(run, run_number: "meta#run_number"):
    figure = Figure(figsize=(2, 1.5), dpi=50)
    figure.add_subplot().plot(noise(run_number, 200))
    return figure


# -----------------------------------------------------------------------------
# Failures on run 2: Error, Missing data and Missing dependency


@Variable(title="Fit", tags="Analysis")
def fit(run, run_number: "meta#run_number"):
    if run_number == FAILED_RUN:
        msg = "fit did not converge"
        raise ValueError(msg)

    return float(noise(run_number, 100).mean())


@Variable(title="Attenuator", tags="Beam")
def attenuator(run, run_number: "meta#run_number"):
    if run_number == FAILED_RUN:
        source = "FXE_XAD_ATT/MDL/ATT"
        raise SourceNameError(source)

    return 0.5


@Variable(title="Transmission", tags="Beam")
def transmission(run, attenuator: "var#attenuator"):
    return attenuator * 0.9


# -----------------------------------------------------------------------------
# Explicit previews


# Its own summary: without one, DAMNIT renders the figure with Chrome
@Variable(title="Trace with Plotly preview", tags="Analysis")
def trace_plotly(run, run_number: "meta#run_number"):
    values = noise(run_number, 200)
    return Cell(values, summary="mean", preview=go.Figure(go.Scatter(y=values)))


# The preview cannot draw a stack of frames, so the value carries its own
@Variable(title="Frame means", tags="Detector")
def frame_stack(run, run_number: "meta#run_number"):
    frames = noise(run_number, (8, 4, 5))
    means = xr.DataArray(
        frames.mean(axis=(1, 2)), dims="frame", coords={"frame": np.arange(8)}
    )
    return Cell(frames, preview=means)


# DAMNIT keeps a complex preview, which the preview cannot plot
@Variable(title="Complex spectrum")
def complex_spectrum(run, run_number: "meta#run_number"):
    values = noise(run_number, 50)
    return Cell(values, preview=values * (1 + 1j))


# -----------------------------------------------------------------------------
# Text arrays


# DAMNIT reads a text array back as its first string. It stores only bytes, since
# h5py has no native type for numpy's unicode text.
@Variable(title="Labels")
def labels(run, run_number: "meta#run_number"):
    return np.array([b"low", b"high"])


# DAMNIT reads a text grid back as its first row, which is no string
@Variable(title="Label grid")
def label_grid(run, run_number: "meta#run_number"):
    return np.array([[b"low", b"high"], [b"off", b"on"]])


# DAMNIT fails to read an empty text array back, as it takes the first string
@Variable(title="No labels")
def no_labels(run, run_number: "meta#run_number"):
    return np.array([], dtype="S4")


# -----------------------------------------------------------------------------
# Datasets


# The preview refuses a Dataset without reading it
@Variable(title="Beam stats")
def beam_stats(run, run_number: "meta#run_number"):
    train_ids = 1_000_000 + 1000 * run_number + np.arange(10)
    return xr.Dataset(
        {
            "energy": ("trainId", noise(run_number, 10)),
            "position": ("trainId", noise(run_number + 1, 10)),
        },
        coords={"trainId": train_ids},
    )


# -----------------------------------------------------------------------------
# Groups


@Group(tags="Sample")
class Stage:
    offset_mm: float

    @Variable(title="Position [mm]")
    def position(self, run, run_number: "meta#run_number"):
        return run_number * 0.1 + self.offset_mm


sample_x = Stage(title="Sample X", offset_mm=0.0)
sample_y = Stage(title="Sample Y", offset_mm=1.0)
