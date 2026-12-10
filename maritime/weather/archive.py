"""Unpack what CDS actually returns. Verified against a real download.

CDS does NOT return one NetCDF file. A request spanning more than one ERA5
stream comes back as a ZIP with one member per stream, even with
``download_format: "unarchived"`` -- the form's own wording is "not zipped IF
SINGLE FILE", and ours never is.

Confirmed on 2026-08-03 by a real 20x20 degree probe:

    data_stream-oper_stepType-instant.nc   u10, v10   81x81   0.25 deg
    data_stream-wave_stepType-instant.nc   swh, mwd   41x41   0.50 deg

THE GRID MISMATCH IS REAL AND IT IS NOT INTERPOLATED FOR US.
    Wind comes on ERA5's 0.25 degree atmospheric grid. Waves come on the wave
    model's native 0.5 degree grid. CDS reconciles nothing.

    Per decision W1 we interpolate waves onto the wind grid here, so that
    everything downstream sees one grid. This adds NO INFORMATION. The true
    wave resolution stays 0.5 degrees, about 55 km, and it is recorded on the
    merged dataset as ``true_wave_resolution_deg`` precisely so Task 3 picks
    an H3 resolution against the real limit rather than the apparent one.

    For scale: H3 resolution 4 has roughly a 22 km edge, so about six H3 cells
    would share one genuine wave value. A solver told otherwise would make
    confident distinctions the physics cannot support.
"""

from __future__ import annotations

import tempfile
import zipfile
from pathlib import Path

import xarray as xr

from maritime.units import (
    bearing_to_unit_vector_array,
    unit_vector_to_bearing_array,
)

__all__ = ["is_cds_archive", "merge_cds_archive", "WIND_VARIABLES", "WAVE_VARIABLES"]


WIND_VARIABLES = ("u10", "v10")
WAVE_VARIABLES = ("swh", "mwd")

# Coordinates CDS attaches that carry no meaning for us. Real files have them;
# the synthetic fixture mirrors them so the drop path is actually exercised.
DROPPABLE_COORDS = ("number", "expver")

TIME_COORDINATE_NAMES = ("time", "valid_time")


def is_cds_archive(path: str | Path) -> bool:
    """True if the download is a ZIP rather than a bare NetCDF."""
    return zipfile.is_zipfile(Path(path))


def _tidy(dataset: xr.Dataset) -> xr.Dataset:
    """Normalise the time coordinate name and drop CDS bookkeeping coords."""
    for name in TIME_COORDINATE_NAMES:
        if name in dataset.dims:
            if name != "time":
                dataset = dataset.rename({name: "time"})
            break

    present = [c for c in DROPPABLE_COORDS if c in dataset.coords]
    if present:
        dataset = dataset.drop_vars(present)
    return dataset


def _interpolate_waves_onto(
    waves: xr.Dataset, wind_grid: xr.Dataset
) -> xr.Dataset:
    """Put the coarse wave fields on the fine wind grid.

    ``swh`` is a scalar magnitude and interpolates directly.

    ``mwd`` is a BEARING and must not. Interpolating 359 and 001 arithmetically
    gives 180, the exact opposite of the truth. It is converted to unit vector
    components, those are interpolated, and the bearing is recovered -- the
    standard circular-quantity treatment.
    """
    target = {"latitude": wind_grid["latitude"], "longitude": wind_grid["longitude"]}

    interpolated = xr.Dataset(coords=wind_grid.coords)

    swh_attrs = waves["swh"].attrs
    interpolated["swh"] = waves["swh"].interp(**target, method="linear")
    interpolated["swh"].attrs = swh_attrs

    mwd_attrs = waves["mwd"].attrs
    x_component, y_component = bearing_to_unit_vector_array(waves["mwd"].values)

    as_vector = xr.Dataset(
        {
            "x": (waves["mwd"].dims, x_component),
            "y": (waves["mwd"].dims, y_component),
        },
        coords=waves["mwd"].coords,
    ).interp(**target, method="linear")

    interpolated["mwd"] = (
        as_vector["x"].dims,
        unit_vector_to_bearing_array(as_vector["x"].values, as_vector["y"].values),
    )
    interpolated["mwd"].attrs = mwd_attrs

    return interpolated


def merge_cds_archive(path: str | Path) -> xr.Dataset:
    """Merge a CDS ZIP into one dataset on the wind grid.

    Returns:
        Dataset carrying u10, v10, swh and mwd on ERA5's 0.25 degree
        atmospheric grid, time coordinate named ``time``.

        Two attributes record what the interpolation cannot change:

        ``true_wave_resolution_deg``
            The resolution the wave data was actually published at. Task 3
            must choose H3 resolution against THIS, not against the grid
            spacing it can see.
        ``wave_grid_interpolated``
            Marks that swh and mwd were resampled, so nobody mistakes the fine
            grid for fine data.

    Raises:
        ValueError: the archive does not contain both a wind and a wave stream.
    """
    path = Path(path)

    with tempfile.TemporaryDirectory() as scratch:
        with zipfile.ZipFile(path) as archive:
            archive.extractall(scratch)

        wind: xr.Dataset | None = None
        waves: xr.Dataset | None = None

        for member in sorted(Path(scratch).glob("*.nc")):
            with xr.open_dataset(member) as opened:
                part = _tidy(opened.load())
            if all(name in part.data_vars for name in WIND_VARIABLES):
                wind = part
            elif all(name in part.data_vars for name in WAVE_VARIABLES):
                waves = part

    if wind is None or waves is None:
        raise ValueError(
            f"{path} does not contain both an atmospheric and a wave stream. "
            f"Found wind={wind is not None}, waves={waves is not None}. "
            "A CDS request for wind and wave variables should return one "
            "member per stream."
        )

    wave_resolution_deg = float(
        abs(waves["latitude"].values[1] - waves["latitude"].values[0])
    )
    wind_resolution_deg = float(
        abs(wind["latitude"].values[1] - wind["latitude"].values[0])
    )

    merged = xr.merge([wind, _interpolate_waves_onto(waves, wind)])

    merged.attrs["true_wave_resolution_deg"] = wave_resolution_deg
    merged.attrs["grid_resolution_deg"] = wind_resolution_deg
    merged.attrs["wave_grid_interpolated"] = int(
        wave_resolution_deg != wind_resolution_deg
    )
    return merged
