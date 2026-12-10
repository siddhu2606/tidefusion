"""H3 adjacency and distance. Implements [A2].

Two rules, both from [A2], both silent when broken:

PENTAGONS
    Twelve cells per resolution have FIVE neighbours, not six. Uber placed
    them over water, so a maritime router is the one application guaranteed to
    meet them. At resolution 4 one sits at 10.45N 58.16E -- the Arabian Sea,
    on the Singapore-Rotterdam route.

    Nothing here hardcodes six. ``neighbours()`` returns whatever h3 reports,
    and callers must not assume a length.

REAL DISTANCE
    Cell size is not constant. Measured at resolution 4, neighbour separation
    ranges 38.6-47.4 km across the grid and varies by up to 4.4 km between
    neighbours of a single cell. Edge cost therefore uses the great-circle
    distance between centroids. A fixed cell width is wrong by roughly ten
    percent per edge, and an 8,300 nm voyage is several hundred edges.

All distances leave this module in NAUTICAL MILES, converted through
``maritime.units``. h3 reports kilometres; [C1] permits exactly one module to
convert, and it is not this one.
"""

from __future__ import annotations

import h3

from maritime.units import km_to_nm

__all__ = [
    "neighbours",
    "navigable_neighbours",
    "edge_distance_nm",
    "cell_distance_nm",
    "cell_centroid",
    "cell_resolution",
    "is_pentagon",
    "pentagons_at",
]


def neighbours(cell: str) -> list[str]:
    """Adjacent cells. FIVE for a pentagon, six for a hexagon.

    Returns the ring at distance one, excluding the cell itself. The length is
    deliberately not asserted: code that needs exactly six is code that breaks
    in the Arabian Sea.
    """
    return list(h3.grid_ring(cell, 1))


def cell_centroid(cell: str) -> tuple[float, float]:
    """(latitude, longitude) of the cell centre, in degrees."""
    return h3.cell_to_latlng(cell)


def cell_distance_nm(cell_a: str, cell_b: str) -> float:
    """Great-circle distance between two cell centroids, nautical miles.

    THE REAL DISTANCE, not a nominal cell width. See the module docstring for
    why the difference matters.
    """
    return km_to_nm(
        h3.great_circle_distance(
            h3.cell_to_latlng(cell_a), h3.cell_to_latlng(cell_b), unit="km"
        )
    )


def cell_resolution(cell: str) -> int:
    """H3 resolution of a cell."""
    return h3.get_resolution(cell)


def is_pentagon(cell: str) -> bool:
    """True if this cell has five neighbours rather than six."""
    return h3.is_pentagon(cell)


def pentagons_at(resolution: int) -> set[str]:
    """The twelve pentagon cells at a resolution."""
    return set(h3.get_pentagons(resolution))


def navigable_neighbours(
    cell: str,
    ocean_cells: frozenset[str],
    passage_adjacency: dict[str, set[str]] | None = None,
) -> list[str]:
    """Cells a ship may actually move to from here.

    Grid adjacency restricted to the ocean set, plus any named passage links
    (Suez, Gibraltar) that start here. See maritime.grid.passages for why
    passages cannot be derived geometrically at this resolution.

    This -- not ``neighbours`` -- is what the solver expands. ``neighbours``
    is raw H3 topology and knows nothing about water or canals.
    """
    reachable = [n for n in neighbours(cell) if n in ocean_cells]
    if passage_adjacency:
        # De-duplicated: a passage endpoint can also be a grid neighbour, and
        # a repeated cell would let the solver relax the same edge twice --
        # harmless for reachability, but it would double-count in any
        # per-neighbour aggregation downstream.
        already = set(reachable)
        reachable.extend(
            linked
            for linked in passage_adjacency.get(cell, ())
            if linked in ocean_cells and linked not in already
        )
    return reachable


def edge_distance_nm(
    cell_a: str,
    cell_b: str,
    passage_links: dict[tuple[str, str], tuple[float, str]] | None = None,
) -> float:
    """Distance for a single move, nautical miles.

    Ordinary moves use the real centroid separation. A passage move uses its
    STATED transit distance instead: the Suez endpoints are ~90 nm apart as
    the crow flies, and that is roughly the canal's real length, but the two
    numbers are not the same thing and conflating them would hand the fuel
    model a passage cheaper than reality.
    """
    if passage_links:
        entry = passage_links.get((cell_a, cell_b))
        if entry is not None:
            return entry[0]
    return cell_distance_nm(cell_a, cell_b)
