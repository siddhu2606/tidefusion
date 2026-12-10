"""Build the navigable ocean cell set. Implements [A2], and D4 (no buffer).

THE CONTAINMENT RULE
    A cell is navigable if its CENTRE is over water. Nothing else.

    The alternative -- treating a cell as land if any land touches it -- is
    more conservative and would close the Singapore and Malacca Straits
    outright, because both are narrower than a single resolution-4 cell
    (~50 km across). That does not make the router safer; it makes the
    flagship corridor nonexistent.

    The accepted consequence is that a navigable cell may be up to half land,
    so a route is a strategic track a navigator refines, not a pilotage line.
    Decision D4, taken deliberately.

PENTAGONS ARE NOT SPECIAL HERE
    Land classification asks only where a centroid falls, and a pentagon has a
    centroid like any other cell. Nothing in this module branches on pentagon
    status -- which is correct, and is verified rather than assumed.
"""

from __future__ import annotations

from dataclasses import dataclass

import h3

from maritime.grid.landmask import load_land_polygons
from maritime.units import require_finite

__all__ = ["OceanGrid", "build_ocean_grid", "cells_in_bbox"]


@dataclass(frozen=True)
class OceanGrid:
    """Navigable cells over a bounding box, with the provenance to audit them.

    ``ocean_cells`` is the searchable space. ``land_cells`` is kept rather than
    discarded so a route that appears to cross land can be diagnosed as either
    a solver bug or a classification one, without rebuilding.
    """

    resolution: int
    bbox_deg: tuple[float, float, float, float]  # lat_min, lat_max, lon_min, lon_max
    ocean_cells: frozenset[str]
    land_cells: frozenset[str]

    @property
    def total_cells(self) -> int:
        return len(self.ocean_cells) + len(self.land_cells)

    @property
    def ocean_fraction(self) -> float:
        return len(self.ocean_cells) / self.total_cells if self.total_cells else 0.0

    def pentagons(self) -> frozenset[str]:
        """Pentagon cells that survived into the ocean set.

        [A2] requires proof that pentagons are not silently dropped. This is
        how that proof is obtained rather than asserted.
        """
        return self.ocean_cells & frozenset(h3.get_pentagons(self.resolution))


def cells_in_bbox(
    lat_min_deg: float,
    lat_max_deg: float,
    lon_min_deg: float,
    lon_max_deg: float,
    resolution: int,
) -> set[str]:
    """Every H3 cell covering a lat-lon box.

    Uses h3's own polygon fill rather than a manual sweep, so no cell is
    missed at box edges and pentagons are included by construction.
    """
    for name, value in (
        ("lat_min_deg", lat_min_deg),
        ("lat_max_deg", lat_max_deg),
        ("lon_min_deg", lon_min_deg),
        ("lon_max_deg", lon_max_deg),
    ):
        require_finite(value, name)

    if lat_min_deg >= lat_max_deg or lon_min_deg >= lon_max_deg:
        raise ValueError(
            f"degenerate bbox: lat {lat_min_deg}..{lat_max_deg}, "
            f"lon {lon_min_deg}..{lon_max_deg}"
        )

    # h3.LatLngPoly takes (lat, lng) pairs, closed automatically.
    polygon = h3.LatLngPoly(
        [
            (lat_min_deg, lon_min_deg),
            (lat_min_deg, lon_max_deg),
            (lat_max_deg, lon_max_deg),
            (lat_max_deg, lon_min_deg),
        ]
    )
    return set(h3.h3shape_to_cells(polygon, resolution))


def build_ocean_grid(
    *,
    lat_min_deg: float = -10.0,
    lat_max_deg: float = 60.0,
    lon_min_deg: float = -10.0,
    lon_max_deg: float = 110.0,
    resolution: int = 4,
    land_geometry=None,
) -> OceanGrid:
    """Classify every cell in a bbox as ocean or land.

    Args:
        land_geometry: prepared shapely geometry. Defaults to the cached
            Natural Earth coastlines. Injectable so tests can substitute a
            synthetic continent without touching the network.

    Returns:
        OceanGrid. Cells are classified by CENTRE containment (D4).
    """
    from shapely.geometry import Point

    if land_geometry is None:
        land_geometry = load_land_polygons()

    all_cells = cells_in_bbox(
        lat_min_deg, lat_max_deg, lon_min_deg, lon_max_deg, resolution
    )

    ocean: set[str] = set()
    land: set[str] = set()
    for cell in all_cells:
        latitude, longitude = h3.cell_to_latlng(cell)
        # shapely is (x, y) = (longitude, latitude). Reversing this is a
        # classic silent error: it would classify by mirrored coordinates and
        # still return a plausible-looking ocean set.
        if land_geometry.contains(Point(longitude, latitude)):
            land.add(cell)
        else:
            ocean.add(cell)

    return OceanGrid(
        resolution=resolution,
        bbox_deg=(lat_min_deg, lat_max_deg, lon_min_deg, lon_max_deg),
        ocean_cells=frozenset(ocean),
        land_cells=frozenset(land),
    )
