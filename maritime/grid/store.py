"""Persist the grid and its weather table. Implements [S2].

Parquet plus a pickled cell set. No PostgreSQL, no PostGIS -- [S2] is explicit
that nothing in Phase 1 performs a spatial query against a database, and
nothing here does: cell lookup is a hash on an integer key.

WHY PERSIST AT ALL
    Building the ocean set costs ~1.2 s and sampling ~0.4 s, which is cheap
    enough to look unnecessary. The reason is not speed, it is STABILITY:
    Tasks 4 through 6 must build against a fixed grid. A grid that silently
    changes between runs -- a re-downloaded coastline, a different weather
    snapshot -- would move the ground under the solver while it is being
    debugged.

RESOLUTION IS CHECKED ON LOAD, NOT ASSUMED
    Cell ids from different resolutions are all valid integers, so mixing them
    raises nothing. The grid would simply have holes, and neighbours that are
    not neighbours. That is unrecoverable and invisible, so the resolution is
    written into the artefact and verified when it is read back.
"""

from __future__ import annotations

import json
import pickle
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from maritime.grid.errors import ResolutionMismatchError

__all__ = ["save_grid", "load_grid", "save_weather_table", "load_weather_table"]


DEFAULT_GRID_DIR = Path("data") / "grid"

_MANIFEST_NAME = "manifest.json"
_OCEAN_NAME = "ocean_cells.pkl"
_LAND_NAME = "land_cells.pkl"
_WEATHER_NAME = "weather_table.parquet"


@dataclass(frozen=True)
class GridManifest:
    """Provenance for a persisted grid, so a stale artefact is detectable."""

    resolution: int
    bbox_deg: tuple[float, float, float, float]
    n_ocean_cells: int
    n_land_cells: int


def save_grid(grid, directory: str | Path = DEFAULT_GRID_DIR) -> Path:
    """Persist an OceanGrid as a pickled cell set plus a manifest."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)

    (directory / _OCEAN_NAME).write_bytes(pickle.dumps(grid.ocean_cells))
    (directory / _LAND_NAME).write_bytes(pickle.dumps(grid.land_cells))
    (directory / _MANIFEST_NAME).write_text(
        json.dumps(
            {
                "resolution": grid.resolution,
                "bbox_deg": list(grid.bbox_deg),
                "n_ocean_cells": len(grid.ocean_cells),
                "n_land_cells": len(grid.land_cells),
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return directory


def load_grid(
    directory: str | Path = DEFAULT_GRID_DIR, *, expected_resolution: int | None = None
):
    """Load a persisted OceanGrid.

    Args:
        expected_resolution: when given, a mismatch raises rather than
            returning a grid whose cells will not line up with anything else.

    Raises:
        FileNotFoundError: no persisted grid at this path.
        ResolutionMismatchError: the artefact was built at another resolution.
    """
    from maritime.grid.build import OceanGrid

    directory = Path(directory)
    manifest_path = directory / _MANIFEST_NAME
    if not manifest_path.is_file():
        raise FileNotFoundError(f"No persisted grid at {directory}")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    if expected_resolution is not None and manifest["resolution"] != expected_resolution:
        raise ResolutionMismatchError(
            f"{directory} holds a resolution-{manifest['resolution']} grid, "
            f"but resolution {expected_resolution} was requested. Cell ids "
            "from different resolutions are all valid integers, so mixing "
            "them fails silently -- rebuild rather than reuse."
        )

    return OceanGrid(
        resolution=manifest["resolution"],
        bbox_deg=tuple(manifest["bbox_deg"]),
        ocean_cells=pickle.loads((directory / _OCEAN_NAME).read_bytes()),
        land_cells=pickle.loads((directory / _LAND_NAME).read_bytes()),
    )


def save_weather_table(
    sampled, directory: str | Path = DEFAULT_GRID_DIR
) -> Path:
    """Persist the (cell, time) weather table as Parquet.

    Long format -- one row per cell per time -- because that is what the DP
    will join against, and it keeps ``fill_distance_km`` attached to the cell
    it describes rather than in a side file that can drift.
    """
    import pyarrow as pa
    import pyarrow.parquet as pq

    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)

    n_cells, n_times = sampled.n_cells, sampled.n_times
    cell_column = np.repeat(np.array(sampled.cells, dtype=object), n_times)
    time_column = np.tile(sampled.times, n_cells)

    table = pa.table(
        {
            "cell": pa.array(cell_column, type=pa.string()),
            "time": pa.array(time_column),
            "wind_speed_mps": sampled.wind_speed_mps.ravel(),
            "wind_dir_from_deg": sampled.wind_dir_from_deg.ravel(),
            "wave_height_m": sampled.wave_height_m.ravel(),
            "wave_dir_from_deg": sampled.wave_dir_from_deg.ravel(),
            "fill_distance_km": np.repeat(sampled.fill_distance_km, n_times),
        },
        metadata={
            b"resolution": str(sampled.resolution).encode(),
            b"n_cells": str(n_cells).encode(),
            b"n_times": str(n_times).encode(),
            # Provenance for the G4 fill policy and the sea-ice finding, so an
            # artefact carries its own caveats rather than relying on MOD-003.
            b"n_filled": str(sampled.n_filled).encode(),
            b"n_ice_affected": str(len(sampled.ice_affected_cells)).encode(),
        },
    )
    path = directory / _WEATHER_NAME
    pq.write_table(table, path)
    return path


def load_weather_table(
    directory: str | Path = DEFAULT_GRID_DIR, *, expected_resolution: int | None = None
):
    """Load the persisted weather table.

    Raises:
        FileNotFoundError: no table at this path.
        ResolutionMismatchError: built at a different H3 resolution.
    """
    import pyarrow.parquet as pq

    path = Path(directory) / _WEATHER_NAME
    if not path.is_file():
        raise FileNotFoundError(f"No weather table at {path}")

    table = pq.read_table(path)
    metadata = table.schema.metadata or {}
    stored_resolution = int(metadata.get(b"resolution", b"-1"))

    if expected_resolution is not None and stored_resolution != expected_resolution:
        raise ResolutionMismatchError(
            f"{path} holds a resolution-{stored_resolution} table, but "
            f"resolution {expected_resolution} was requested."
        )
    return table
