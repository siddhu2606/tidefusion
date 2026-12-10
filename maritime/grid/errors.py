"""Typed failures for grid construction.

Same pattern as maritime.weather.errors, and for the same reason [C2] gives:
the caller must be able to act on the failure. "Grid build failed" is not
actionable; "the corridor is disconnected between Suez and Port Said" is.
"""

from __future__ import annotations

__all__ = [
    "GridError",
    "LandMaskMissingError",
    "CorridorDisconnectedError",
    "WaypointOverLandError",
    "CellNotInGridError",
    "ResolutionMismatchError",
]


class GridError(Exception):
    """Base for every grid construction failure."""


class LandMaskMissingError(GridError):
    """No cached coastline data, and none could be downloaded.

    Carries setup instructions rather than a bare failure, matching
    CredentialsMissingError in the weather package: this is a first-run wall
    where the correct fix is not guessable.
    """


class CorridorDisconnectedError(GridError):
    """No ocean path exists between two cells in the corridor.

    THE FAILURE THIS TASK EXISTS TO CATCH. If Singapore and Rotterdam are not
    connected, every downstream task builds on a dead grid: the solver returns
    "no route" for the flagship demo and the cause is three tasks upstream.

    Must name what was unreachable, so the fix is obvious rather than a hunt.
    """


class WaypointOverLandError(GridError):
    """A corridor waypoint sits on a land cell.

    The corridor polyline is hand-specified configuration. A waypoint over
    land means the route description is wrong, not the grid.
    """


class CellNotInGridError(GridError):
    """A cell was requested that is not part of the built grid.

    Typed rather than a bare KeyError so the caller can tell "outside the
    corridor" from "genuinely absent".
    """


class ResolutionMismatchError(GridError):
    """A persisted artefact was built at a different H3 resolution.

    Silently mixing resolutions is unrecoverable: cell ids from different
    resolutions are all valid integers, so nothing downstream would raise --
    the grid would simply have holes and neighbours that are not neighbours.
    """
