"""H3 grid construction and corridor masking. Implements [A2], [S2], [P1].

Builds the discrete space the router searches: which ocean cells exist, which
a ship may enter, which lie in the corridor, and what the weather is in each.

TWO THINGS THIS PACKAGE MUST NEVER GET WRONG
------------------------------------------------------------------------
1. PENTAGONS. H3 has exactly 12 cells with FIVE neighbours, not six. Uber
   positioned them over water, so a maritime router is the one application
   guaranteed to meet them -- and at resolution 4 one sits at 10.45N 58.16E,
   in the Arabian Sea, directly on the Singapore-Rotterdam route. Any code
   assuming six neighbours is a bug that fires on the flagship corridor.

2. DISTANCE. Cell size varies across the grid: neighbour separation measured
   at resolution 4 ranges from 38.6 to 47.4 km, and differs by up to 4.4 km
   between neighbours of a single cell. Edge cost uses the real great-circle
   distance between centroids. A fixed cell width is wrong by roughly ten
   percent per edge and compounds over an 8,300 nm voyage.

[P1]: H3 IS INTERNAL TO THE SOLVER. Nothing here is ever served to the map --
the frontend consumes the native lat-lon weather grid directly.
"""

from maritime.grid.errors import (
    CellNotInGridError,
    CorridorDisconnectedError,
    GridError,
    LandMaskMissingError,
    ResolutionMismatchError,
    WaypointOverLandError,
)

__all__ = [
    "GridError",
    "LandMaskMissingError",
    "CorridorDisconnectedError",
    "WaypointOverLandError",
    "CellNotInGridError",
    "ResolutionMismatchError",
]
