"""Load and VALIDATE a cached ERA5 snapshot. Implements [S1], [S3].

The loader does not trust the file. A cached snapshot is an input from outside
the system, and the defect this project exists to avoid -- a plausible number
carrying the wrong unit or the wrong convention -- arrives through data as
readily as through code. Task 1 pinned the convention in our arithmetic; this
module pins it where real data crosses the boundary.

WAVE DIRECTION CONVENTION
    ERA5 ``mean_wave_direction`` is METEOROLOGICAL: the bearing the waves come
    FROM. Confirmed against ECMWF documentation, and it matches
    ``maritime.units.wave_dir_from_deg``.

    Note the trap for later: ERA5's 2D WAVE SPECTRA use the opposite
    (oceanographic) convention, where 0 degrees means propagating TOWARD the
    north. Two contradictory conventions live in the same product family. If
    Phase 1.5 reaches for spectra to improve the resistance model, it will get
    a silently inverted direction from the same source.

    See MOD-002 for why this particular assumption cannot be verified from the
    data itself.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import xarray as xr

from maritime.units import (
    relative_wave_angle_deg_array,
    uv_to_speed_and_dir_from_array,
)
from maritime.weather.errors import (
    MissingVariableError,
    WaveConventionError,
    OutOfScopeVariableError,
    UnexpectedUnitsError,
    WeatherWindowExceededError,
)

__all__ = [
    "load_era5",
    "REQUIRED_VARIABLES",
    "ACCEPTED_UNITS",
    "check_wind_wave_alignment",
    "AlignmentResult",
]


# In wind-driven seas, waves come from roughly where the wind comes from.
# Swell travels independently, so the relationship is statistical, not exact
# -- hence a median over many cells rather than a per-cell assertion.
#
# 90 degrees is the natural discriminator: agreeing conventions cluster well
# below it, an inverted convention clusters well above it. There is no
# calibration to tune, which is what makes the check safe to enforce.
WIND_SEA_ALIGNMENT_LIMIT_DEG = 90.0

# CALIBRATED AGAINST REAL ERA5, not chosen. Measured on a 20x20 degree North
# Atlantic probe, 2024-01-01 00Z (6561 cells):
#
#     wind >=      median separation      if inverted     margin
#        0 m/s          96.9 deg             83.1 deg        6.9   <- REJECTS VALID DATA
#        5 m/s          81.7 deg             98.3 deg        8.3
#        8 m/s          48.0 deg            132.0 deg       42.0
#       10 m/s          30.7 deg            149.3 deg       59.3   <- chosen
#       12 m/s          23.3 deg            156.7 deg       66.7
#
# The first row is the important one: with no wind filter this check FAILS on
# perfectly good ERA5. An initial guess of 5 m/s passed with 8 degrees of
# margin, which is not a detector -- valid data scored 81.7 and inverted data
# would score 98.3, both within a hair of the limit.
#
# The physics is that below roughly 8 m/s the sea is swell-dominated. Swell
# arrives from distant storms and is genuinely decoupled from local wind, so
# those cells carry no information about the convention. Only a wind-driven
# sea does, and 10 m/s is where that dominance is clear.
#
# The cost is coverage: only about 6% of cells in that probe qualified. That
# is fine -- ALIGNMENT_MIN_SAMPLES makes the check stay silent when too few
# qualify, which is the correct behaviour for a check that cannot tell.
ALIGNMENT_MIN_WIND_MPS = 10.0
ALIGNMENT_MIN_SAMPLES = 50


REQUIRED_VARIABLES: tuple[str, ...] = ("u10", "v10", "swh", "mwd")

# Spellings that all denote the same physical unit. Accepting several is not
# looseness: the check exists to catch a file in KNOTS being read as metres
# per second, and punctuation variants do not weaken that at all. Rejecting a
# spelling variant would be a false alarm, and a check that cries wolf is a
# check somebody switches off.
#
# VERIFIED against a real download 2026-08-03: ERA5 publishes 'm s**-1' for
# u10/v10, 'm' for swh, and 'Degree true' for mwd. The other spellings are
# kept because they cost nothing and cover older or re-exported files.
ACCEPTED_UNITS: dict[str, frozenset[str]] = {
    "u10": frozenset({"m s**-1", "m s-1", "m/s", "metres per second", "meters per second"}),
    "v10": frozenset({"m s**-1", "m s-1", "m/s", "metres per second", "meters per second"}),
    "swh": frozenset({"m", "metres", "meters", "metre", "meter"}),
    "mwd": frozenset({"degrees", "degree", "degrees_true", "degree true", "deg"}),
}

# Ocean current variables across the common conventions. [S3] puts currents
# out of Phase 1 scope; this is where that is enforced.
OUT_OF_SCOPE_VARIABLES: frozenset[str] = frozenset(
    {
        "uo",
        "vo",
        "ucur",
        "vcur",
        "water_u",
        "water_v",
        "sea_water_x_velocity",
        "sea_water_y_velocity",
        "eastward_sea_water_velocity",
        "northward_sea_water_velocity",
    }
)

# VERIFIED 2026-08-03: the current CDS emits 'valid_time'. 'time' is still
# accepted because merged and synthetic files use it, and because a cached
# snapshot written before this was known would otherwise stop loading.
TIME_COORDINATE_NAMES: tuple[str, ...] = ("time", "valid_time")


def _normalise_units(units: object) -> str:
    return str(units).strip().lower().replace("  ", " ")


def load_era5(
    path: str | Path,
    *,
    required_start: str | np.datetime64 | None = None,
    required_end: str | np.datetime64 | None = None,
) -> xr.Dataset:
    """Open a cached ERA5 snapshot, validating it on the way in.

    Args:
        path: NetCDF file written by :func:`maritime.weather.fetch.fetch_era5`
            or by the synthetic generator.
        required_start: earliest instant the caller needs covered.
        required_end: latest instant the caller needs covered.

    Returns:
        Dataset on ERA5's NATIVE lat-lon grid, with the time coordinate named
        ``time``. Per [P1] this grid is what the frontend map consumes; it is
        never converted to H3 here.

        NaN is PRESERVED. Significant wave height is genuinely undefined over
        land and ice, and filling it would invent wave heights for dry land
        and leave Task 3 unable to tell water from not-water. The rejection of
        NaN happens later and deliberately, in
        :class:`maritime.weather.state.WeatherState`.

    Raises:
        FileNotFoundError: no file at ``path``.
        OutOfScopeVariableError: file carries ocean currents ([S3]).
        MissingVariableError: a required variable is absent.
        UnexpectedUnitsError: a variable's units are not what we assume.
        WeatherWindowExceededError: coverage is shorter than requested.
    """
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"No cached ERA5 snapshot at {path}")

    with xr.open_dataset(path) as opened:
        dataset = opened.load()

    for name in TIME_COORDINATE_NAMES:
        if name in dataset.dims:
            if name != "time":
                dataset = dataset.rename({name: "time"})
            break
    else:
        raise MissingVariableError(
            f"No time coordinate found in {path}. Expected one of "
            f"{TIME_COORDINATE_NAMES}, got dims {tuple(dataset.dims)}."
        )

    present = set(dataset.data_vars)

    out_of_scope = sorted(present & OUT_OF_SCOPE_VARIABLES)
    if out_of_scope:
        raise OutOfScopeVariableError(
            f"{path} carries out-of-scope variable(s) {out_of_scope}. "
            "[S3] puts ocean currents outside Phase 1. Re-fetch without them "
            "rather than loading and ignoring them."
        )

    missing = [name for name in REQUIRED_VARIABLES if name not in present]
    if missing:
        raise MissingVariableError(
            f"{path} is missing required variable(s) {missing}. "
            f"Required: {list(REQUIRED_VARIABLES)}."
        )

    for name in REQUIRED_VARIABLES:
        declared = dataset[name].attrs.get("units")
        if declared is None:
            raise UnexpectedUnitsError(
                f"{name} in {path} declares no units. Refusing to guess -- "
                "a wrong guess here is undetectable downstream."
            )
        if _normalise_units(declared) not in {
            _normalise_units(u) for u in ACCEPTED_UNITS[name]
        }:
            raise UnexpectedUnitsError(
                f"{name} in {path} declares units {declared!r}, expected one "
                f"of {sorted(ACCEPTED_UNITS[name])}. Loading this would give a "
                "system that runs and is silently wrong."
            )

    alignment = check_wind_wave_alignment(dataset, source=str(path))

    # Record what was actually verified, not just that nothing raised. A check
    # that passed and a check that never ran are indistinguishable otherwise,
    # and over the approved corridor roughly half of all region-seasons have
    # no coverage at all (MOD-002 section 7). Anyone inspecting a weather file
    # can now see how much of it the convention check could speak for.
    dataset.attrs["alignment_status"] = alignment.status
    dataset.attrs["alignment_coverage_fraction"] = alignment.coverage_fraction
    dataset.attrs["alignment_qualifying_cells"] = alignment.qualifying_cells
    dataset.attrs["alignment_water_cells"] = alignment.water_cells
    dataset.attrs["alignment_median_separation_deg"] = (
        alignment.median_separation_deg
    )
    # Provenance: the threshold is calibrated and may change. A file records
    # the value it was actually checked against.
    dataset.attrs["alignment_min_wind_mps"] = ALIGNMENT_MIN_WIND_MPS

    if required_start is not None or required_end is not None:
        available = dataset["time"].values
        coverage_start, coverage_end = available.min(), available.max()

        if required_start is not None:
            wanted_start = np.datetime64(required_start)
            if wanted_start < coverage_start:
                raise WeatherWindowExceededError(
                    f"Requested start {wanted_start} precedes coverage, which "
                    f"begins {coverage_start}."
                )
        if required_end is not None:
            wanted_end = np.datetime64(required_end)
            if wanted_end > coverage_end:
                raise WeatherWindowExceededError(
                    f"Requested end {wanted_end} exceeds coverage, which ends "
                    f"{coverage_end}. A voyage cannot be optimised past the "
                    "edge of the cached snapshot."
                )

    return dataset


@dataclass(frozen=True)
class AlignmentResult:
    """What the convention check actually managed to verify.

    Returned so the outcome can be recorded on the dataset rather than left
    implicit. A check that passes silently and a check that never ran look
    identical from the outside, and the difference matters: over the approved
    corridor only about 8.6% of cells qualify, and roughly half of all
    region-seasons have no coverage at all. See MOD-002 section 7.
    """

    status: str  # "active" | "silent"
    coverage_fraction: float
    qualifying_cells: int
    water_cells: int
    median_separation_deg: float  # NaN when silent


def check_wind_wave_alignment(
    dataset: xr.Dataset, *, source: str = "dataset"
) -> AlignmentResult:
    """Verify the wave direction convention against the wind direction.

    THE ONLY AUTOMATED DEFENCE against an inverted wave convention.

    Task 1 pinned the convention inside our arithmetic, and a mutation test
    proved those guards work. But they cannot check what the DATA means: flip
    every wave direction by 180 degrees at ingest and every test that derives
    its expectation from the data flips with it, self-consistently. That
    mutation passed 91 tests.

    Physics breaks the circularity. Wind raises waves, so in a wind-driven sea
    the wave direction and the wind direction broadly agree. Swell adds
    spread, so the check is a median across many cells rather than a per-cell
    rule, and it only looks at cells with enough wind to have raised a sea.

    If the median separation exceeds a right angle, the two fields disagree
    about which way is upwind, and one of them is inverted.

    COVERAGE IS PARTIAL AND THAT IS DELIBERATE. This is a whole-dataset
    median, not a per-region one, and calm regions contribute nothing. Over
    the approved corridor the Malacca Strait never qualifies in any season.
    That is acceptable because an inverted convention is a file-format
    property affecting every cell equally -- but it is recorded rather than
    assumed, which is what the return value is for.

    Returns:
        AlignmentResult describing what was actually verified.

    Raises:
        WaveConventionError: wave and wind directions are broadly opposed.
    """
    speed_mps, wind_dir_from_deg = uv_to_speed_and_dir_from_array(
        dataset["u10"].values, dataset["v10"].values
    )
    wave_dir_from_deg = dataset["mwd"].values

    is_water = ~np.isnan(wave_dir_from_deg) & ~np.isnan(speed_mps)
    usable = is_water & (speed_mps >= ALIGNMENT_MIN_WIND_MPS)

    water_cells = int(is_water.sum())
    qualifying_cells = int(usable.sum())
    coverage_fraction = qualifying_cells / water_cells if water_cells else 0.0

    if qualifying_cells < ALIGNMENT_MIN_SAMPLES:
        # Too little wind-sea to judge. Staying silent beats guessing.
        return AlignmentResult(
            status="silent",
            coverage_fraction=coverage_fraction,
            qualifying_cells=qualifying_cells,
            water_cells=water_cells,
            median_separation_deg=float("nan"),
        )

    separation_deg = relative_wave_angle_deg_array(
        wind_dir_from_deg[usable], wave_dir_from_deg[usable]
    )
    median_separation_deg = float(np.median(separation_deg))

    if median_separation_deg > WIND_SEA_ALIGNMENT_LIMIT_DEG:
        raise WaveConventionError(
            f"In {source}, wave direction and wind direction are broadly "
            f"OPPOSED (median separation {median_separation_deg:.1f} deg, "
            f"limit {WIND_SEA_ALIGNMENT_LIMIT_DEG:.0f}). Wind raises waves, so "
            "in wind-driven seas they should broadly agree. One field is "
            "inverted -- most likely the wave direction is published in the "
            "oceanographic convention (direction of travel) rather than the "
            "meteorological one (direction of origin) this system assumes. "
            "Loading this would produce a router that steers INTO weather "
            "while reporting a saving."
        )

    return AlignmentResult(
        status="active",
        coverage_fraction=coverage_fraction,
        qualifying_cells=qualifying_cells,
        water_cells=water_cells,
        median_separation_deg=median_separation_deg,
    )
