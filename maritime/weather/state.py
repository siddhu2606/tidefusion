"""WeatherState: the validated value type between ingestion and physics."""

from __future__ import annotations

from dataclasses import dataclass

from maritime.units import require_finite, require_non_negative

__all__ = ["WeatherState"]


@dataclass(frozen=True, slots=True)
class WeatherState:
    """Weather at one place at one time, validated and finite.

    Every field carries its unit in its name, per [C1].

    NaN POLICY -- the important part
    -------------------------------
    This type refuses NaN. The stored ERA5 dataset does NOT: significant wave
    height is genuinely undefined over land and ice, so NaN there is honest
    data and gets preserved on disk exactly as ERA5 published it.

    The two rules are deliberately different, and the split is the whole
    design:

        Dataset  -> preserves NaN, because deleting real data is lying
        WeatherState -> rejects NaN, because the fuel model cannot survive it

    A land cell simply never produces a WeatherState. Task 3 excludes those
    cells when it builds the navigable grid, which is the correct place for
    that decision -- "is this water" is a grid question, not a weather one.

    Without this split, a NaN wave height would flow into the cost function,
    where every comparison against it evaluates False and the DP quietly
    mis-ranks the cell instead of failing.

    ``wind_dir_from_deg`` and ``wave_dir_from_deg`` are both METEOROLOGICAL:
    the bearing the wind or waves come FROM. See maritime.units.
    """

    wind_speed_mps: float
    wind_dir_from_deg: float
    wave_height_m: float
    wave_dir_from_deg: float

    def __post_init__(self) -> None:
        require_non_negative(self.wind_speed_mps, "wind_speed_mps")
        require_non_negative(self.wave_height_m, "wave_height_m")

        for name, bearing_deg in (
            ("wind_dir_from_deg", self.wind_dir_from_deg),
            ("wave_dir_from_deg", self.wave_dir_from_deg),
        ):
            require_finite(bearing_deg, name)
            if not 0.0 <= bearing_deg < 360.0:
                raise ValueError(
                    f"{name} must be on the compass rose [0, 360), "
                    f"got {bearing_deg}. Pass it through "
                    "maritime.units.normalize_bearing_deg first."
                )
