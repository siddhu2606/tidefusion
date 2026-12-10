"""Typed failures for weather ingestion.

Seeds the error taxonomy [C2] requires at the API layer in Task 7. Typed here
rather than generic, for the reason [C2] gives: the caller must be able to act
on the failure, and "something went wrong loading weather" is not actionable.
"""

from __future__ import annotations

__all__ = [
    "WeatherDataError",
    "MissingVariableError",
    "UnexpectedUnitsError",
    "OutOfScopeVariableError",
    "WeatherWindowExceededError",
    "CredentialsMissingError",
    "WaveConventionError",
]


class WeatherDataError(Exception):
    """Base for every weather ingestion failure."""


class MissingVariableError(WeatherDataError):
    """The cached file lacks a variable the system requires."""


class UnexpectedUnitsError(WeatherDataError):
    """A variable's declared units are not what we assume.

    The most dangerous failure this module can catch. A file whose wind is in
    knots, read as metres per second, yields a system that runs, produces
    plausible routes, and is wrong by a factor of about two.
    """


class OutOfScopeVariableError(WeatherDataError):
    """The file carries a variable [S3] puts out of scope for Phase 1.

    Ocean currents specifically. Rejected at ingest because that is the
    cheapest place to hold the line: if a currents field can be loaded,
    someone eventually uses it 'since we are in there anyway', which is the
    exact wording [S3] prohibits.
    """


class WeatherWindowExceededError(WeatherDataError):
    """The cached snapshot does not cover the requested time range.

    Becomes the WEATHER_WINDOW_EXCEEDED code in [C2].
    """


class CredentialsMissingError(WeatherDataError):
    """No Copernicus CDS credentials are configured.

    Carries setup instructions rather than a bare failure, because this is
    the first wall a new developer hits and the correct fix is not guessable.
    Note the format changed when the legacy CDS was decommissioned in
    September 2024: the file now holds only a url and a key, with no UID.
    """


class WaveConventionError(WeatherDataError):
    """The file's wave direction convention is not the one we assume.

    Detected by comparing mean wave direction against wind direction. In
    wind-driven seas the two broadly agree, because the wind is what raises
    the waves. If they are broadly OPPOSED instead, one field is inverted --
    almost certainly because the source publishes wave direction in the
    oceanographic convention (direction of travel) rather than the
    meteorological one (direction of origin).

    This is the only automated check in the system capable of catching an
    inverted wave convention. Nothing downstream can: an inverted route looks
    entirely plausible. See MOD-002.
    """
