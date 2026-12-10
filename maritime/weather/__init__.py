"""Weather ingestion. Implements CLAUDE.md [S1], [S3], [P1].

Owns the boundary between raw ERA5 files and the rest of the system.

Two representations exist here on purpose, per [P1]:

  * the NATIVE lat-lon grid, which is what ERA5 ships and what the frontend
    map consumes directly. It never becomes H3.
  * WeatherState, a validated scalar value type consumed by the fuel model.

H3 appears nowhere in this package. Task 3 regrids the native file for the
solver's benefit; the map path does not go anywhere near it.
"""

from maritime.weather.state import WeatherState

__all__ = ["WeatherState"]
