"""Unit conversion and angle convention. The single place either happens.

Implements CLAUDE.md [C1]. No other module in this codebase may perform unit
conversion arithmetic inline -- if a conversion is needed and is not here, add
it here.

WAVE DIRECTION CONVENTION -- READ THIS BEFORE USING relative_wave_angle_deg
==========================================================================

``wave_dir_from_deg`` is METEOROLOGICAL convention: the compass bearing the
waves are COMING FROM. It is NOT a heading and NOT the direction the waves
travel toward.

Waves recorded as 000 are coming FROM the north, which means they are
travelling southward.

This distinction has no runtime signal. Reverse it and the optimizer routes
INTO heavy weather while reporting a fuel saving: no exception, no failing
assertion, and a perfectly smooth-looking line on the map. It is the highest
severity silent defect in this system, which is why this module and its tests
were written before any code that consumes weather.

                          N (000)
                             |
              waves FROM 000 travel SOUTHWARD
                             |
                             v
                        +---------+
                        |   bow   |
            W (270) --- |  SHIP   | --- E (090)
                        |  stern  |
                        +---------+
                             |
                      course 000 = ship
                      travels NORTHWARD

    rel = |wrap180( wave_dir_from_deg - course_deg )|      -> [0, 180]

      rel = 000   waves strike the bow        HEAD        most resistance
      rel = 090   waves strike the side       BEAM
      rel = 180   waves overtake from astern  FOLLOWING   least resistance

    Worked example (CLAUDE.md [C1] line 140):
      ship on course 180 (steaming south), waves from 000 (out of the north).
      The waves travel south, the same way the ship is going, so they
      overtake it from behind.
        rel = |wrap180(000 - 180)| = 180  ->  FOLLOWING.
"""

from __future__ import annotations

import math
from enum import StrEnum

__all__ = [
    "require_finite",
    "require_non_negative",
    "M_PER_NM",
    "KM_PER_NM",
    "MPS_PER_KN",
    "SeaSector",
    "SECTOR_UPPER_BOUNDS_DEG_UNVERIFIED",
    "kn_to_mps",
    "mps_to_kn",
    "nm_to_km",
    "km_to_nm",
    "normalize_bearing_deg",
    "normalize_bearing_deg_array",
    "relative_wave_angle_deg",
    "sea_sector",
    "beaufort_from_wind_mps",
    "uv_to_speed_and_dir_from",
    "uv_to_speed_and_dir_from_array",
    "relative_wave_angle_deg_array",
]


# --------------------------------------------------------------------------
# Anchor constants
#
# The nautical mile is defined as exactly 1852 metres by international
# agreement. Everything else in this module derives from that one number.
# --------------------------------------------------------------------------

M_PER_NM: float = 1852.0
KM_PER_NM: float = 1.852
MPS_PER_KN: float = 1852 / 3600


# --------------------------------------------------------------------------
# Input guards
# --------------------------------------------------------------------------


def require_finite(value: float, name: str) -> float:
    """Reject NaN and infinity.

    NaN is not hypothetical here. ERA5 leaves significant wave height and some
    wind fields undefined over land and ice, so NaN arrives from real data.
    Every comparison against NaN evaluates False, so an unguarded NaN does not
    raise -- it silently biases whatever consumes it. Catching it at the
    boundary is the only cheap place to catch it at all.
    """
    v = float(value)
    if math.isnan(v):
        raise ValueError(f"{name} must be a finite number, got NaN")
    if math.isinf(v):
        raise ValueError(f"{name} must be a finite number, got {v}")
    return v


def require_non_negative(value: float, name: str) -> float:
    v = require_finite(value, name)
    if v < 0.0:
        raise ValueError(f"{name} must be non-negative, got {v}")
    return v


# --------------------------------------------------------------------------
# Speed
# --------------------------------------------------------------------------


def kn_to_mps(speed_kn: float) -> float:
    """Knots to metres per second."""
    return require_non_negative(speed_kn, "speed_kn") * MPS_PER_KN


def mps_to_kn(speed_mps: float) -> float:
    """Metres per second to knots."""
    return require_non_negative(speed_mps, "speed_mps") / MPS_PER_KN


# --------------------------------------------------------------------------
# Distance
#
# H3 reports great-circle distance in kilometres; routing works in nautical
# miles. This pair is that boundary.
# --------------------------------------------------------------------------


def nm_to_km(dist_nm: float) -> float:
    """Nautical miles to kilometres."""
    return require_non_negative(dist_nm, "dist_nm") * KM_PER_NM


def km_to_nm(dist_km: float) -> float:
    """Kilometres to nautical miles."""
    return require_non_negative(dist_km, "dist_km") / KM_PER_NM


# --------------------------------------------------------------------------
# Angles
# --------------------------------------------------------------------------


def normalize_bearing_deg(deg: float) -> float:
    """Fold any angle onto the compass rose, [0, 360).

    The upper bound is exclusive, and enforcing that takes an explicit check.
    For a very small negative input the true result is just under 360 -- for
    example ``-6e-207 % 360`` is mathematically ``360 - 6e-207`` -- which is
    not representable in float64 and rounds up to exactly 360.0. Returning
    that would put a bearing outside the compass rose and hand every
    downstream range check a value it was told could not occur.

    Found by the hypothesis property test, not by inspection.
    """
    result = require_finite(deg, "deg") % 360.0
    if result >= 360.0:
        return 0.0
    return result


def normalize_bearing_deg_array(deg: "np.ndarray") -> "np.ndarray":
    """Vectorised twin of :func:`normalize_bearing_deg`.

    Exists because gridded weather needs the same fold, and reimplementing it
    at the call site would put the 360-rounding guard in two places -- which
    [C1] forbids and which the subtlety of that guard makes a genuinely bad
    idea. ``test_scalar_and_array_normalisation_agree`` pins the two together
    so they cannot drift.

    ONE DELIBERATE DIFFERENCE: NaN passes through here instead of raising.
    Gridded fields legitimately carry NaN -- ERA5 leaves wave height undefined
    over land -- and rejecting it would make an ordinary ocean grid unloadable.
    The scalar version still rejects NaN, because scalars feed the physics.
    That asymmetry is the same one WeatherState makes, for the same reason.
    """
    import numpy as np

    result = np.asarray(deg, dtype=float) % 360.0
    return np.where(result >= 360.0, 0.0, result)


def relative_wave_angle_deg(course_deg: float, wave_dir_from_deg: float) -> float:
    """Encounter angle between a ship's course and the sea it is meeting.

    See the module docstring for the convention and a worked example. In
    short: ``wave_dir_from_deg`` is where the waves come FROM.

    Args:
        course_deg: compass bearing the ship TRAVELS TOWARD.
        wave_dir_from_deg: compass bearing the waves COME FROM (meteorological).

    Returns:
        Angle in [0, 180]. 0 is a head sea, 180 is a following sea.

        The result is folded to [0, 180] rather than [0, 360): waves square on
        the port side and waves square on the starboard side punish the hull
        identically, so which side they arrive from is not part of the
        resistance question and is deliberately discarded.

    Raises:
        ValueError: if either argument is NaN or infinite.
    """
    course = require_finite(course_deg, "course_deg")
    wave_from = require_finite(wave_dir_from_deg, "wave_dir_from_deg")

    # Fold the difference onto [-180, 180), then discard the sign.
    wrapped = (wave_from - course + 180.0) % 360.0 - 180.0
    return abs(wrapped)


# --------------------------------------------------------------------------
# Sea sector
# --------------------------------------------------------------------------


class SeaSector(StrEnum):
    """Encounter sector, ordered from most to least added resistance."""

    HEAD = "head"
    BOW = "bow"
    BEAM = "beam"
    FOLLOWING = "following"


# UNVERIFIED. See docs/adr/ADR-INDEX.md "Pending".
#
# The CONVENTION is certain: 0 degrees is a head sea and 180 is a following
# sea. Where the partition points sit between them is not. These values are
# the commonly cited Kwon partition but have not been checked against Kwon
# (2008) itself, and the search performed during Task 1 did not surface the
# table.
#
# Task 4 (A3) MUST confirm these against the paper before the fuel model is
# trusted. Tests that depend on the exact placement are marked
# @pytest.mark.boundary_sensitive so they can be found:
#     pytest -m boundary_sensitive
SECTOR_UPPER_BOUNDS_DEG_UNVERIFIED: tuple[tuple[float, SeaSector], ...] = (
    (30.0, SeaSector.HEAD),
    (60.0, SeaSector.BOW),
    (150.0, SeaSector.BEAM),
    (180.0, SeaSector.FOLLOWING),
)


def sea_sector(rel_wave_angle_deg: float) -> SeaSector:
    """Classify an encounter angle into a sector.

    Consumes the output of :func:`relative_wave_angle_deg`, which is already
    folded to [0, 180]. A value outside that range means the caller skipped
    the fold and would otherwise receive a confidently wrong sector, so it is
    rejected rather than clamped.

    Raises:
        ValueError: if the angle is NaN, infinite, or outside [0, 180].
    """
    rel = require_finite(rel_wave_angle_deg, "rel_wave_angle_deg")
    if not 0.0 <= rel <= 180.0:
        raise ValueError(
            f"rel_wave_angle_deg must be in [0, 180], got {rel}. "
            "Pass the output of relative_wave_angle_deg()."
        )

    for upper_bound, sector in SECTOR_UPPER_BOUNDS_DEG_UNVERIFIED:
        if rel < upper_bound:
            return sector
    # rel == 180.0 exactly: dead astern.
    return SeaSector.FOLLOWING


# --------------------------------------------------------------------------
# Wind
# --------------------------------------------------------------------------


def uv_to_speed_and_dir_from(
    u_mps: float, v_mps: float
) -> tuple[float, float]:
    """Wind vector components to speed and the bearing it blows FROM.

    ERA5 publishes wind as ``u10``/``v10`` components rather than as speed and
    direction, so this conversion sits between ingestion and everything that
    consumes weather. It lives here, and not in ``weather/``, because it
    produces a ``*_dir_from_deg`` value: putting it beside the loader would
    create a second place where the from/toward question gets decided, which
    is precisely what this module exists to prevent.

    Unlike the speed converters above, u and v are SIGNED. They are vector
    components, not magnitudes, and a negative u simply means the flow runs
    westward. Only finiteness is checked.

    Args:
        u_mps: eastward component, m/s. Positive is toward the east.
        v_mps: northward component, m/s. Positive is toward the north.

    Returns:
        ``(speed_mps, dir_from_deg)``. The direction is meteorological -- the
        bearing the wind blows FROM -- matching ``wave_dir_from_deg`` and
        directly usable as the second argument to
        :func:`relative_wave_angle_deg`.

        Worked check: a purely eastward flow (u=1, v=0) is a wind blowing
        toward the east, which is a wind coming FROM the west, so
        ``dir_from_deg`` is 270.

    Dead calm returns ``(0.0, 0.0)``. Direction is genuinely undefined at zero
    wind speed; 0.0 is a placeholder, not a claim that the wind is out of the
    north. It is safe because added resistance is zero at zero wind, so no
    consumer reads the direction. If a future model does read it, revisit --
    see MOD-002.

    Raises:
        ValueError: if either component is NaN or infinite.
    """
    u = require_finite(u_mps, "u_mps")
    v = require_finite(v_mps, "v_mps")

    speed_mps = math.hypot(u, v)
    if speed_mps == 0.0:
        return 0.0, 0.0

    # atan2(v, u) is the mathematical bearing the flow travels TOWARD,
    # measured counter-clockwise from east. The 270-minus form converts it in
    # one step to a clockwise-from-north bearing pointing the other way, i.e.
    # the direction the wind comes FROM.
    dir_from_deg = normalize_bearing_deg(270.0 - math.degrees(math.atan2(v, u)))
    return speed_mps, dir_from_deg


def uv_to_speed_and_dir_from_array(
    u_mps: "np.ndarray", v_mps: "np.ndarray"
) -> tuple["np.ndarray", "np.ndarray"]:
    """Vectorised twin of :func:`uv_to_speed_and_dir_from`.

    Pinned to the scalar version by
    ``test_scalar_and_array_uv_conversion_agree``. NaN passes through, same
    asymmetry and same reason as :func:`normalize_bearing_deg_array`.
    """
    import numpy as np

    u = np.asarray(u_mps, dtype=float)
    v = np.asarray(v_mps, dtype=float)

    speed_mps = np.hypot(u, v)
    dir_from_deg = normalize_bearing_deg_array(
        270.0 - np.degrees(np.arctan2(v, u))
    )
    # Direction is undefined at zero speed; match the scalar placeholder.
    dir_from_deg = np.where(speed_mps == 0.0, 0.0, dir_from_deg)
    return speed_mps, dir_from_deg


def bearing_to_unit_vector_array(
    bearing_deg: "np.ndarray",
) -> tuple["np.ndarray", "np.ndarray"]:
    """Bearing to unit vector components, so bearings can be interpolated.

    A BEARING CANNOT BE INTERPOLATED ARITHMETICALLY. The mean of 359 and 001
    is 180 -- the exact opposite of the truth, which is 000. The error is
    silent, worst at the wrap point, and produces a direction field that looks
    entirely reasonable everywhere except where it is catastrophically wrong.

    Converting to a vector, interpolating the components, and converting back
    is the standard fix. This pair exists here rather than at the call site
    because it is a convention-bearing angular operation, which is what [C1]
    puts in this module.

    NaN propagates through both components, so land cells stay land cells.
    """
    import numpy as np

    radians = np.deg2rad(np.asarray(bearing_deg, dtype=float))
    return np.cos(radians), np.sin(radians)


def unit_vector_to_bearing_array(
    x_component: "np.ndarray", y_component: "np.ndarray"
) -> "np.ndarray":
    """Inverse of :func:`bearing_to_unit_vector_array`.

    Folded through :func:`normalize_bearing_deg_array` so the result lands on
    the compass rose with the 360-rounding guard applied.
    """
    import numpy as np

    return normalize_bearing_deg_array(
        np.rad2deg(np.arctan2(np.asarray(y_component), np.asarray(x_component)))
    )


def relative_wave_angle_deg_array(
    course_deg: "np.ndarray", wave_dir_from_deg: "np.ndarray"
) -> "np.ndarray":
    """Vectorised twin of :func:`relative_wave_angle_deg`.

    Also serves as a general smallest-angle-between-two-bearings helper, which
    is what the wind/wave alignment check in the weather loader needs. Pinned
    to the scalar version by ``test_scalar_and_array_relative_angle_agree``.
    """
    import numpy as np

    course = np.asarray(course_deg, dtype=float)
    wave_from = np.asarray(wave_dir_from_deg, dtype=float)

    wrapped = (wave_from - course + 180.0) % 360.0 - 180.0
    return np.abs(wrapped)


def beaufort_from_wind_mps(wind_speed_mps: float) -> float:
    """Wind speed in m/s to Beaufort number, as a float.

    Inverts the standard Beaufort relation ``v = 0.836 * B**1.5``.

    Returns a FLOAT, not an integer, and this is a live decision rather than
    an oversight -- see docs/adr/ADR-INDEX.md "Pending".

    Kwon's coefficients are tabulated at integer Beaufort numbers, so an
    integer return would be more faithful to the source. But it would also
    make the solver's cost surface a step function: every cell inside one
    Beaufort band would cost exactly the same, leaving the DP unable to
    distinguish between them in precisely the marginal cases weather routing
    exists to find. A float preserves the gradient at the price of
    interpolating between coefficients Kwon never validated.

    Task 4 (A3) owns the final call, and owns whether to clamp the top of the
    scale, once Kwon's table is in hand. This module deliberately does not
    clamp: clamping is a physics decision, and this module only converts.

    Raises:
        ValueError: if wind speed is negative, NaN, or infinite.
    """
    v = require_non_negative(wind_speed_mps, "wind_speed_mps")
    return (v / 0.836) ** (2.0 / 3.0)
