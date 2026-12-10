"""Sample the native weather grid onto H3 cells. Implements D5.

NEAREST-NEIGHBOUR, NOT INTERPOLATION. Two reasons, and the second is the
important one:

  1. Resolution 4 is already matched to the wave grid (D1), so interpolating
     would smooth without adding information.

  2. IT SIDESTEPS THE BEARING TRAP ENTIRELY. A bearing cannot be interpolated
     arithmetically -- the midpoint of 359 and 1 degrees is 180, the exact
     opposite of the truth. Task 2 already had to solve this once, with vector
     round-tripping in maritime.weather.archive. Nearest-neighbour performs no
     interpolation at all, so the trap cannot recur here.

THE TWO LAND MASKS DISAGREE, AND THIS IS WHERE IT SURFACES (D6)

    Navigation mask: Natural Earth coastlines, roughly 1 km resolution.
    Weather mask:    ERA5's own wave model, implicit in NaN swh, 0.5 degrees
                     -- about 55 km.

    A cell can be ocean by Natural Earth and NaN by ERA5. Because the ERA5
    wave mask is fifty times coarser, it is far more aggressive near coasts.
    No policy is hardcoded here: the sampler REPORTS the disagreement and the
    caller decides, because guessing this in advance is the mistake Task 2
    kept punishing.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import h3
import numpy as np

__all__ = ["SampledWeather", "sample_weather_onto_cells"]


@dataclass(frozen=True)
class SampledWeather:
    """Per-cell weather plus the provenance needed to audit it.

    ``cells`` and the arrays are index-aligned: row i of every array belongs
    to ``cells[i]``, and column j to ``times[j]``.

    ``cells_without_weather`` is the D6 measurement -- ocean cells by the
    navigation mask that ERA5 leaves undefined. It is reported rather than
    silently dropped, because its size and location decide the policy.
    """

    cells: tuple[str, ...]
    times: np.ndarray
    wind_speed_mps: np.ndarray
    wind_dir_from_deg: np.ndarray
    wave_height_m: np.ndarray
    wave_dir_from_deg: np.ndarray
    cells_without_weather: tuple[str, ...] = field(default=())
    resolution: int = 4

    # Per-cell provenance for the G4 fill policy. Zero where the cell had its
    # own ERA5 weather; the borrow distance in km where it did not.
    #
    # Recorded rather than assumed safe: a 46 km fill is shorter than the wave
    # model's own 55 km resolution and is effectively free, while a 280 km
    # fill is drawing from a different sea area. Both look identical to a
    # consumer that does not check, so the number travels with the data.
    fill_distance_km: np.ndarray | None = None

    # Cells where ERA5 reported no waves at SOME times but not all --
    # sea ice. Measured: 39 cells in the Baltic and Caspian, NaN at the
    # four January timesteps only. Their waves are filled so no NaN
    # reaches the physics, but they are listed because ice-covered water
    # is arguably not navigable at all, and that is Task 5's call.
    ice_affected_cells: tuple[str, ...] = field(default=())

    @property
    def n_cells(self) -> int:
        return len(self.cells)

    @property
    def n_times(self) -> int:
        return len(self.times)

    @property
    def coverage_fraction(self) -> float:
        total = self.n_cells + len(self.cells_without_weather)
        return self.n_cells / total if total else 0.0

    @property
    def n_filled(self) -> int:
        """Cells that borrowed weather from a neighbour."""
        if self.fill_distance_km is None:
            return 0
        return int((self.fill_distance_km > 0.0).sum())


def sample_weather_onto_cells(
    dataset,
    ocean_cells,
    *,
    resolution: int = 4,
    drop_cells_without_weather: bool = False,
    fill_from_nearest: bool = True,
):
    """Build a (cell, time) weather table by nearest-neighbour lookup.

    THE FILL POLICY (G4), decided by measurement rather than judgement.

    ERA5's wave model leaves ~6.7% of navigable cells undefined, concentrated
    in narrow waters: 86.7% of the Suez approach, 36.8% of Gibraltar, 31.6% of
    the Red Sea, 25.1% of Malacca. Excluding them was measured and rejected --
    it collapsed the Singapore component from 15,261 cells to 619 and removed
    both Suez endpoints. The flagship corridor did not survive.

    So those cells borrow weather from the nearest cell that has it. This is
    defensible for a specific reason: the median borrow distance is 46 km,
    while the wave model's own resolution is 55 km. The source cannot
    distinguish the two locations, so the nearest real value is the best
    available answer, not an invented one.

    ``fill_distance_km`` records the borrow distance per cell so the
    compromise stays visible. 86.5% of fills come from within one cell.

    Args:
        dataset: validated ERA5 dataset from ``maritime.weather.loader``.
        ocean_cells: navigable cells from ``maritime.grid.build``.
        drop_cells_without_weather: exclude undefined cells entirely. Measured
            to break the corridor; kept only for diagnostics.
        fill_from_nearest: apply the G4 fill policy.

    Returns:
        SampledWeather. Wind is derived from u10/v10 through
        ``maritime.units``, so the from-convention is decided in exactly one
        place ([C1]).
    """
    from maritime.units import uv_to_speed_and_dir_from_array

    cells = tuple(sorted(ocean_cells))
    centroid_lat = np.array([h3.cell_to_latlng(c)[0] for c in cells])
    centroid_lon = np.array([h3.cell_to_latlng(c)[1] for c in cells])

    # Nearest source point per centroid. searchsorted on the (monotonic) axes
    # is O(n log n) and avoids materialising a distance matrix -- which for
    # 18k cells against 281x481 grid points would be 2.4 billion entries.
    latitudes = dataset["latitude"].values
    longitudes = dataset["longitude"].values

    lat_index = _nearest_index(latitudes, centroid_lat)
    lon_index = _nearest_index(longitudes, centroid_lon)

    # (time, lat, lon) -> (cell, time)
    u10 = dataset["u10"].values[:, lat_index, lon_index].T
    v10 = dataset["v10"].values[:, lat_index, lon_index].T
    swh = dataset["swh"].values[:, lat_index, lon_index].T
    mwd = dataset["mwd"].values[:, lat_index, lon_index].T

    wind_speed_mps, wind_dir_from_deg = uv_to_speed_and_dir_from_array(u10, v10)

    # A cell has no usable weather if ERA5 leaves waves undefined at EVERY
    # time step. Undefined at some steps but not others would be a different
    # problem, and one this dataset does not exhibit.
    missing = np.all(np.isnan(swh), axis=1)
    without_weather = tuple(c for c, m in zip(cells, missing) if m)

    fill_distance_km = np.zeros(len(cells))

    if drop_cells_without_weather and without_weather:
        keep = ~missing
        cells = tuple(c for c, k in zip(cells, keep) if k)
        wind_speed_mps = wind_speed_mps[keep]
        wind_dir_from_deg = wind_dir_from_deg[keep]
        swh = swh[keep]
        mwd = mwd[keep]
        fill_distance_km = fill_distance_km[keep]

    elif fill_from_nearest and without_weather:
        source = _nearest_cell_with_weather(
            centroid_lat, centroid_lon, missing
        )
        # Wind is defined over land in ERA5 and needs no fill -- only the wave
        # fields do. Copying wind as well would overwrite real measurements
        # with borrowed ones for no reason.
        swh[missing] = swh[source[missing]]
        mwd[missing] = mwd[source[missing]]
        fill_distance_km[missing] = _haversine_km(
            centroid_lat[missing],
            centroid_lon[missing],
            centroid_lat[source[missing]],
            centroid_lon[source[missing]],
        )

    # SEA ICE: a second, different gap the first pass cannot see.
    #
    # The fill above treats a cell as missing only when it is NaN at EVERY
    # time step. But ERA5 also reports no waves under ICE, which comes and
    # goes: measured here, 39 cells are NaN at exactly the four January
    # timesteps and valid the rest of the year -- the Baltic and the Caspian
    # freezing over.
    #
    # Those cells passed the first pass and still carried NaN, which would
    # have reached the fuel model. Filling per timestep closes it.
    #
    # NOT silently treated as calm water. Ice damps waves, so zero would even
    # be defensible physics -- but ice-covered water is also not navigable for
    # most vessels, and that is a routing decision belonging to Task 5, not a
    # data-cleaning one. The affected cells are recorded so that decision can
    # be made on evidence.
    # Computed AFTER the whole-series fill, and deliberately NOT excluding
    # cells that pass filled. An earlier version used `& ~missing` and left 64
    # NaN behind: a cell filled from a partially-frozen donor INHERITS that
    # donor's ice gaps, so it needs the per-timestep pass too.
    ice_affected = np.flatnonzero(np.isnan(swh).any(axis=1))
    if fill_from_nearest and ice_affected.size:
        for index in ice_affected:
            gaps = np.isnan(swh[index])
            for time_index in np.flatnonzero(gaps):
                donor = _nearest_valid_at_time(
                    centroid_lat, centroid_lon, swh[:, time_index], index
                )
                if donor is None:
                    continue
                swh[index, time_index] = swh[donor, time_index]
                mwd[index, time_index] = mwd[donor, time_index]
                fill_distance_km[index] = max(
                    fill_distance_km[index],
                    float(
                        _haversine_km(
                            centroid_lat[index],
                            centroid_lon[index],
                            centroid_lat[donor],
                            centroid_lon[donor],
                        )
                    ),
                )

    return SampledWeather(
        cells=cells,
        times=dataset["time"].values,
        wind_speed_mps=wind_speed_mps,
        wind_dir_from_deg=wind_dir_from_deg,
        wave_height_m=swh,
        wave_dir_from_deg=mwd,
        cells_without_weather=without_weather,
        resolution=resolution,
        fill_distance_km=fill_distance_km,
        ice_affected_cells=tuple(cells[i] for i in ice_affected),
    )


def _haversine_km(
    lat_a: np.ndarray, lon_a: np.ndarray, lat_b: np.ndarray, lon_b: np.ndarray
) -> np.ndarray:
    """Great-circle distance between coordinate arrays, kilometres."""
    earth_radius_km = 6371.0
    phi_a, phi_b = np.radians(lat_a), np.radians(lat_b)
    delta_phi = phi_b - phi_a
    delta_lambda = np.radians(lon_b - lon_a)
    haversine = (
        np.sin(delta_phi / 2.0) ** 2
        + np.cos(phi_a) * np.cos(phi_b) * np.sin(delta_lambda / 2.0) ** 2
    )
    return 2.0 * earth_radius_km * np.arcsin(np.sqrt(haversine))


def _nearest_cell_with_weather(
    centroid_lat: np.ndarray, centroid_lon: np.ndarray, missing: np.ndarray
) -> np.ndarray:
    """For every cell, the index of the nearest cell that HAS weather.

    Cells with their own weather map to themselves, so callers can index
    unconditionally without branching.
    """
    source = np.arange(len(centroid_lat))
    have = np.flatnonzero(~missing)
    if have.size == 0:
        return source

    have_lat = centroid_lat[have]
    have_lon = centroid_lon[have]

    for index in np.flatnonzero(missing):
        distance_km = _haversine_km(
            centroid_lat[index], centroid_lon[index], have_lat, have_lon
        )
        source[index] = have[int(np.argmin(distance_km))]
    return source


def _nearest_index(axis: np.ndarray, targets: np.ndarray) -> np.ndarray:
    """Index of the nearest axis value for each target.

    Handles descending axes, which matters: ERA5 publishes latitude north to
    south, and searchsorted on a descending array silently returns nonsense.
    """
    descending = axis[0] > axis[-1]
    ordered = axis[::-1] if descending else axis

    position = np.searchsorted(ordered, targets)
    position = np.clip(position, 1, len(ordered) - 1)
    left = ordered[position - 1]
    right = ordered[position]
    nearest = np.where(targets - left <= right - targets, position - 1, position)

    return (len(axis) - 1 - nearest) if descending else nearest


def _nearest_valid_at_time(
    centroid_lat: np.ndarray,
    centroid_lon: np.ndarray,
    values_at_time: np.ndarray,
    index: int,
) -> int | None:
    """Nearest cell with a valid value at ONE time step.

    Used for sea-ice gaps, where a cell has weather at most times but not all,
    so the whole-series fill cannot help it.
    """
    valid = np.flatnonzero(~np.isnan(values_at_time))
    if valid.size == 0:
        return None
    distance_km = _haversine_km(
        centroid_lat[index], centroid_lon[index],
        centroid_lat[valid], centroid_lon[valid],
    )
    return int(valid[int(np.argmin(distance_km))])
