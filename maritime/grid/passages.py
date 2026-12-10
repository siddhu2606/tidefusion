"""Named artificial links where the grid cannot represent a real passage.

WHY THIS EXISTS
    Measured on the real grid: 18,487 ocean cells at resolution 4 fall into 17
    disconnected components. Singapore through the Red Sea is one component,
    the Mediterranean another, Biscay to Rotterdam a third. The flagship
    corridor does not exist without help.

    The cause is resolution, not geography. A resolution-4 cell is ~50 km
    across. The Suez Canal is 200 m wide and Gibraltar is ~14 km, so neither
    leaves a continuous trail of water-centred cells. Water exists on both
    sides of each; the cells simply are not adjacent.

WHY CONFIGURATION RATHER THAN A TUNED RULE
    A canal is infrastructure, not a landform. No amount of smarter geometry
    will discover it at this scale -- Suez is a ditch dug through desert, and
    at 50 km resolution the desert is what the map correctly shows.

    Listing the links explicitly means every place the router departs from the
    map is visible and reviewable. A tuned threshold that happened to bridge
    the gap would hide the same departure inside a number nobody can audit.

EACH LINK CARRIES ITS REAL TRANSIT DISTANCE
    The endpoints of the Suez link are ~170 km apart, and that is roughly the
    canal's true length. Using centroid distance would understate it, and the
    fuel model would be handed a cheaper passage than reality. The distance is
    stated, not derived.

LIMITATION, STATED PLAINLY
    This is a hand-maintained list. A voyage needing an unlisted passage --
    Panama, the Danish straits, the Bosphorus -- will fail as "no route" with
    no hint that a missing entry is why. Task 7's error taxonomy should name
    that possibility when a route request spans components. See MOD-003.
"""

from __future__ import annotations

from dataclasses import dataclass

import h3

__all__ = ["Passage", "PASSAGES", "passage_links", "apply_passages"]


@dataclass(frozen=True)
class Passage:
    """A navigable link between two cells that are not grid-adjacent.

    Attributes:
        name: human name, used in diagnostics when a route uses the link.
        lat_a/lon_a, lat_b/lon_b: points inside the ocean cells to be joined.
            Points rather than cell ids, so the table survives a resolution
            change without being silently wrong.
        transit_dist_nm: REAL distance a ship covers, not centroid separation.
        note: why this passage cannot be represented geometrically.
    """

    name: str
    lat_a: float
    lon_a: float
    lat_b: float
    lon_b: float
    transit_dist_nm: float
    note: str


# Endpoints chosen from cells confirmed present in the ocean set by the
# connectivity diagnostic, 2026-08-03. Each is verified navigable by a test
# rather than trusted.
PASSAGES: tuple[Passage, ...] = (
    Passage(
        name="Suez Canal",
        # Southern endpoint deliberately NOT the northernmost water in the
        # Gulf of Suez. That cell (843e631ffffffff, 29.57N) is an isolated
        # pocket: the Gulf narrows below cell width, so its only grid
        # neighbours are land. Linking to it connected two cells to each other
        # and nothing else -- 17 components became 16 and the corridor stayed
        # severed. The endpoint used here is the northernmost Gulf of Suez
        # cell genuinely attached to the 12,830-cell Red Sea component.
        lat_a=28.93,
        lon_a=33.05,  # Gulf of Suez, ocean cell 843e459ffffffff
        lat_b=31.13,
        lon_b=32.87,  # Port Said, ocean cell 843e657ffffffff
        transit_dist_nm=132.0,  # ~245 km: 162 km canal + Gulf of Suez approach
        note=(
            "Canal is 200 m wide, ~162 km long -- three orders of magnitude "
            "below cell width. The Gulf of Suez approach is also sub-cell, so "
            "the link spans the whole passage from open Red Sea to open "
            "Mediterranean."
        ),
    ),
    Passage(
        name="Strait of Gibraltar",
        # The western endpoint must be genuine ATLANTIC water, not a cell
        # inside the strait. An earlier attempt used 35.71N 5.11W, which is
        # still on the Mediterranean side: it linked two Med cells to each
        # other and left the Atlantic unreachable. The first cell attached to
        # the Biscay/North Sea component is at 6.71W.
        lat_a=35.11,
        lon_a=-6.71,  # Gulf of Cadiz, ocean cell 8439ad7ffffffff
        lat_b=36.06,
        lon_b=-4.81,  # Alboran Sea, ocean cell 84391bdffffffff
        transit_dist_nm=110.0,  # ~200 km, Cadiz approach through the strait
        note=(
            "~14 km at its narrowest, against a ~50 km cell. Water exists on "
            "both sides but the cells between them are land-centred, so the "
            "Atlantic and Mediterranean are separate components without this."
        ),
    ),
)


def passage_links(
    passages: tuple[Passage, ...] = PASSAGES, resolution: int = 4
) -> dict[tuple[str, str], tuple[float, str]]:
    """Resolve passages to cell pairs with their transit distance.

    Returns:
        ``{(cell_a, cell_b): (transit_dist_nm, name)}``, symmetric -- both
        directions present, because a canal is navigable both ways and a
        one-way link would silently make return voyages impossible.
    """
    links: dict[tuple[str, str], tuple[float, str]] = {}
    for passage in passages:
        cell_a = h3.latlng_to_cell(passage.lat_a, passage.lon_a, resolution)
        cell_b = h3.latlng_to_cell(passage.lat_b, passage.lon_b, resolution)
        if cell_a == cell_b:
            continue  # already adjacent at this resolution; nothing to link
        links[(cell_a, cell_b)] = (passage.transit_dist_nm, passage.name)
        links[(cell_b, cell_a)] = (passage.transit_dist_nm, passage.name)
    return links


def apply_passages(
    ocean_cells: frozenset[str],
    passages: tuple[Passage, ...] = PASSAGES,
    resolution: int = 4,
) -> dict[str, set[str]]:
    """Build the extra adjacency contributed by passages.

    Returns:
        ``{cell: {linked cells}}`` for cells that are in the ocean set. A
        passage whose endpoint is not navigable is skipped rather than
        silently inventing a cell -- and the skip is detectable, because the
        returned mapping simply will not contain it.
    """
    extra: dict[str, set[str]] = {}
    for (cell_a, cell_b), _ in passage_links(passages, resolution).items():
        if cell_a in ocean_cells and cell_b in ocean_cells:
            extra.setdefault(cell_a, set()).add(cell_b)
    return extra
