"""Deterministic ERA5-shaped datasets for development and CI.

This is NOT a convenience stand-in for the real download. It is a required
deliverable, for three reasons that do not go away once credentials exist:

  1. CI cannot hold Copernicus credentials.
  2. A CDS request queues, sometimes for hours. No test suite can wait.
  3. The corridor snapshot is ~215 MB. It is not going in the repository.

FIDELITY RULE
    This generator must imitate real ERA5 as closely as possible, including
    its awkward parts -- descending latitude, NaN wave fields over land, the
    exact variable names and unit strings. The loader's validation tests are
    only meaningful if passing against synthetic data predicts passing against
    the real file. Every place this diverges from real ERA5 is a place those
    tests lie, so divergences are listed in MOD-002 rather than being quietly
    convenient.
"""

from __future__ import annotations

import numpy as np
import xarray as xr

from maritime.units import (
    normalize_bearing_deg_array,
    uv_to_speed_and_dir_from_array,
)

__all__ = ["synthetic_era5", "synthetic_cds_archive", "DEFAULT_LAND_BOX_DEG"]


# A rectangle treated as land, where wave fields are NaN exactly as ERA5
# leaves them. Wind fields stay valid over land, which is also what ERA5 does.
DEFAULT_LAND_BOX_DEG = (20.0, 40.0, 20.0, 50.0)  # lat_min, lat_max, lon_min, lon_max


def synthetic_era5(
    *,
    lat_min_deg: float = -10.0,
    lat_max_deg: float = 60.0,
    lon_min_deg: float = -10.0,
    lon_max_deg: float = 110.0,
    resolution_deg: float = 5.0,
    start_time: str = "2024-01-01T00:00:00",
    n_time_steps: int = 8,
    time_step_hours: int = 6,
    seed: int = 0,
    land_box_deg: tuple[float, float, float, float] | None = DEFAULT_LAND_BOX_DEG,
) -> xr.Dataset:
    """Build an ERA5-shaped dataset over the Singapore-Rotterdam corridor.

    Defaults are coarse (5 degrees) so tests stay fast. Real use passes the
    0.25 degree resolution ERA5 actually publishes.

    Fields are smooth low-frequency functions of position and time rather than
    white noise. Plausible structure costs almost nothing here and makes the
    routing tests in Tasks 5-6 meaningful -- an optimiser given pure noise has
    nothing to route around.

    Args:
        resolution_deg: grid spacing. ERA5 atmospheric fields are 0.25.
        n_time_steps: number of time slices.
        time_step_hours: spacing between slices.
        seed: fixed for reproducibility. The same seed must always give a
            byte-identical dataset, or every downstream test becomes flaky.
        land_box_deg: (lat_min, lat_max, lon_min, lon_max) where wave fields
            are NaN. Pass None for an all-water grid.

    Returns:
        Dataset with u10, v10, swh, mwd over (time, latitude, longitude),
        carrying ERA5's variable names, unit strings and descending latitude.
    """
    rng = np.random.default_rng(seed)

    # ERA5 publishes latitude in DESCENDING order, north to south. Code that
    # assumes ascending will silently mirror the world.
    latitude_deg = np.arange(
        lat_max_deg, lat_min_deg - resolution_deg / 2.0, -resolution_deg
    )
    longitude_deg = np.arange(
        lon_min_deg, lon_max_deg + resolution_deg / 2.0, resolution_deg
    )
    time = np.datetime64(start_time) + np.arange(n_time_steps) * np.timedelta64(
        time_step_hours, "h"
    )

    lat_grid, lon_grid = np.meshgrid(latitude_deg, longitude_deg, indexing="ij")
    lat_rad = np.deg2rad(lat_grid)
    lon_rad = np.deg2rad(lon_grid)

    shape = (n_time_steps, latitude_deg.size, longitude_deg.size)
    u10 = np.empty(shape)
    v10 = np.empty(shape)
    swh = np.empty(shape)
    mwd = np.empty(shape)

    for step in range(n_time_steps):
        phase = 2.0 * np.pi * step / max(n_time_steps, 1)

        # Noise is applied here, before mwd is derived, so the wave direction
        # tracks the wind that actually ends up in the file.
        u10[step] = 8.0 * np.sin(2.0 * lat_rad + phase) * np.cos(
            lon_rad
        ) + rng.normal(0.0, 0.25, lat_grid.shape)
        v10[step] = 8.0 * np.cos(lat_rad) * np.sin(
            2.0 * lon_rad + phase
        ) + rng.normal(0.0, 0.25, lat_grid.shape)

        # Wave height tracks wind energy loosely and can never be negative.
        swh[step] = np.clip(
            1.0 + 2.5 * np.abs(np.sin(lat_rad + phase) * np.cos(0.5 * lon_rad)),
            0.0,
            None,
        )

        # Mean wave direction, meteorological convention, on [0, 360).
        #
        # Derived FROM the wind rather than independently, because that is
        # what real seas do: wind-driven waves come from roughly the direction
        # the wind comes from. Generating mwd independently would leave the
        # fixture with no wind/wave relationship, and the loader's alignment
        # check -- the only thing that can catch an inverted wave convention
        # -- would have nothing to verify against.
        #
        # The spread represents swell, which travels independently of the
        # local wind. It keeps the relationship statistical rather than exact,
        # as it is in real data.
        _, wind_dir_from_deg = uv_to_speed_and_dir_from_array(u10[step], v10[step])
        swell_spread_deg = 35.0 * np.sin(3.0 * lon_rad + 2.0 * lat_rad + phase)
        mwd[step] = normalize_bearing_deg_array(
            wind_dir_from_deg + swell_spread_deg
        )

    # A little noise so no two cells are exactly equal, which would let a
    # broken tie-break in the solver look correct. Wind noise was applied
    # above, before mwd was derived from it.
    swh = np.clip(swh + rng.normal(0.0, 0.1, shape), 0.0, None)

    if land_box_deg is not None:
        land_lat_min, land_lat_max, land_lon_min, land_lon_max = land_box_deg
        is_land = (
            (lat_grid >= land_lat_min)
            & (lat_grid <= land_lat_max)
            & (lon_grid >= land_lon_min)
            & (lon_grid <= land_lon_max)
        )
        # Wave fields are undefined over land; wind fields are not. This
        # asymmetry is real ERA5 behaviour, and it is the whole reason
        # WeatherState refuses NaN while the dataset preserves it.
        swh[:, is_land] = np.nan
        mwd[:, is_land] = np.nan

    dataset = xr.Dataset(
        data_vars={
            "u10": (("time", "latitude", "longitude"), u10),
            "v10": (("time", "latitude", "longitude"), v10),
            "swh": (("time", "latitude", "longitude"), swh),
            "mwd": (("time", "latitude", "longitude"), mwd),
        },
        coords={
            "time": time,
            "latitude": latitude_deg,
            "longitude": longitude_deg,
        },
    )

    dataset["u10"].attrs = {
        "units": "m s**-1",
        "long_name": "10 metre U wind component",
    }
    dataset["v10"].attrs = {
        "units": "m s**-1",
        "long_name": "10 metre V wind component",
    }
    dataset["swh"].attrs = {
        "units": "m",
        "long_name": "Significant height of combined wind waves and swell",
    }
    # 'Degree true' is what a real ERA5 file declares, confirmed by download.
    # An earlier guess of 'degrees' passed only because ACCEPTED_UNITS happened
    # to list this spelling too.
    dataset["mwd"].attrs = {
        "units": "Degree true",
        "long_name": "Mean wave direction",
    }
    dataset["latitude"].attrs = {"units": "degrees_north"}
    dataset["longitude"].attrs = {"units": "degrees_east"}

    # Provenance carried by real merged files. Task 3 reads
    # true_wave_resolution_deg to pick an H3 resolution the wave data can
    # actually support; without it here, Task 3's tests would pass against a
    # fixture that never sets it.
    dataset.attrs["grid_resolution_deg"] = float(resolution_deg)
    dataset.attrs["true_wave_resolution_deg"] = float(resolution_deg * 2.0)
    dataset.attrs["wave_grid_interpolated"] = 1

    return dataset


def synthetic_cds_archive(
    path: "str | Path",
    *,
    wind_resolution_deg: float = 0.25,
    wave_resolution_deg: float = 0.5,
    lat_min_deg: float = 20.0,
    lat_max_deg: float = 40.0,
    lon_min_deg: float = -40.0,
    lon_max_deg: float = -20.0,
    n_time_steps: int = 2,
    seed: int = 0,
) -> "Path":
    """Write a two-member ZIP shaped exactly like a real CDS download.

    Mirrors what a real 20x20 degree probe returned on 2026-08-03:

        data_stream-oper_stepType-instant.nc   u10, v10   0.25 deg
        data_stream-wave_stepType-instant.nc   swh, mwd   0.50 deg

    including the awkward parts -- the `valid_time` coordinate name and the
    vestigial `number` and `expver` coordinates.

    Exists so the archive merge path is covered by tests rather than only by
    live downloads. Without it, the code that unpacks and reconciles two grids
    would be exercised solely by a network call requiring credentials, which
    is to say never in CI.
    """
    import zipfile
    from pathlib import Path

    path = Path(path)

    def _stream(resolution_deg: float, keep: tuple[str, ...]) -> xr.Dataset:
        dataset = synthetic_era5(
            lat_min_deg=lat_min_deg,
            lat_max_deg=lat_max_deg,
            lon_min_deg=lon_min_deg,
            lon_max_deg=lon_max_deg,
            resolution_deg=resolution_deg,
            n_time_steps=n_time_steps,
            seed=seed,
            land_box_deg=None,
        )[list(keep)]
        # Real CDS files name the time axis `valid_time` and carry two
        # coordinates that mean nothing to us.
        dataset = dataset.rename({"time": "valid_time"})
        dataset = dataset.assign_coords(number=0, expver="0001")
        dataset.attrs = {}
        return dataset

    wind = _stream(wind_resolution_deg, ("u10", "v10"))
    waves = _stream(wave_resolution_deg, ("swh", "mwd"))

    scratch = path.parent
    wind_member = scratch / "data_stream-oper_stepType-instant.nc"
    wave_member = scratch / "data_stream-wave_stepType-instant.nc"
    wind.to_netcdf(wind_member)
    waves.to_netcdf(wave_member)

    with zipfile.ZipFile(path, "w") as archive:
        archive.write(wind_member, wind_member.name)
        archive.write(wave_member, wave_member.name)

    wind_member.unlink()
    wave_member.unlink()
    return path
