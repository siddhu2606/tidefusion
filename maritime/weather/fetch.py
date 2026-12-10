"""Fetch the static ERA5 snapshot from Copernicus CDS. Implements [S1], [S3].

[S1] is "fetch once, cache locally, build everything against the cached file".
So this module runs rarely -- ideally once per corridor -- and everything else
in the system reads what it wrote.

STATUS: VERIFIED against a real download on 2026-08-03.
    A 20x20 degree probe over the North Atlantic completed in 43 seconds and
    returned usable data. The endpoint, the two-line .cdsapirc format, the
    dataset id, and this request payload are all confirmed working.

    What that probe CHANGED:
      * CDS returns a ZIP, not a NetCDF, whenever the request spans more than
        one ERA5 stream -- which ours always does. `download_format:
        "unarchived"` means "not zipped IF SINGLE FILE", and ours never is.
      * Wind arrives on a 0.25 degree grid, waves on 0.5 degrees, and CDS
        reconciles nothing. See maritime.weather.archive.
      * The time coordinate is `valid_time`, not `time`.
      * `mwd` declares units 'Degree true', not 'degrees'.

    Licences do NOT migrate from the legacy service. An account that
    authenticates fine still gets a 403 until the dataset licence is accepted
    on its download page.
"""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

from maritime.weather.archive import is_cds_archive, merge_cds_archive
from maritime.weather.errors import CredentialsMissingError
from maritime.weather.loader import load_era5

__all__ = ["fetch_era5", "CDS_API_URL", "CDS_DATASET", "ERA5_VARIABLES"]


CDS_API_URL = "https://cds.climate.copernicus.eu/api"
CDS_DATASET = "reanalysis-era5-single-levels"

# Wind, wave height, wave direction. NO CURRENTS -- [S3] puts them out of
# Phase 1 scope, and ERA5 does not carry them anyway (they live in CMEMS
# GLORYS). Both facts point the same way, so the omission is deliberate twice
# over.
ERA5_VARIABLES = (
    "10m_u_component_of_wind",
    "10m_v_component_of_wind",
    "significant_height_of_combined_wind_waves_and_swell",
    "mean_wave_direction",
)

_SETUP_INSTRUCTIONS = f"""\
No Copernicus CDS credentials found.

  1. Register (free): https://cds.climate.copernicus.eu
  2. Accept the licence for the '{CDS_DATASET}' dataset on its download page.
     Licences were NOT carried over from the legacy service, so an existing
     account still needs this step.
  3. Copy your Personal Access Token from your CDS profile page.
  4. Create {Path.home() / ".cdsapirc"} containing exactly two lines:

         url: {CDS_API_URL}
         key: <your-personal-access-token>

Note the format: url and key only, two lines. The older form that combined a
numeric user id with the API key stopped working when the legacy CDS was
decommissioned on 2024-09-26. If you have an existing .cdsapirc from before
then, replace it rather than editing it.

Alternatively set the CDSAPI_URL and CDSAPI_KEY environment variables.
"""


def _credentials_present() -> bool:
    if os.environ.get("CDSAPI_URL") and os.environ.get("CDSAPI_KEY"):
        return True
    rc_path = os.environ.get("CDSAPI_RC")
    if rc_path and Path(rc_path).is_file():
        return True
    return (Path.home() / ".cdsapirc").is_file()


def fetch_era5(
    *,
    output_path: str | Path,
    lat_min_deg: float = -10.0,
    lat_max_deg: float = 60.0,
    lon_min_deg: float = -10.0,
    lon_max_deg: float = 110.0,
    years: tuple[str, ...] = ("2024",),
    months: tuple[str, ...] = ("01",),
    days: tuple[str, ...] = tuple(f"{d:02d}" for d in range(1, 32)),
    hours: tuple[str, ...] = ("00:00", "06:00", "12:00", "18:00"),
    overwrite: bool = False,
) -> Path:
    """Download one ERA5 snapshot and validate it, or return the cached file.

    Defaults cover the Singapore-Rotterdam corridor for January 2024 at
    6-hourly resolution -- roughly 215 MB at ERA5's native 0.25 degrees.

    Args:
        output_path: where the NetCDF lands. Becomes the cached snapshot.
        overwrite: re-download even if the file already exists. Off by
            default, because [S1] says fetch once and a CDS request can queue
            for hours.

    Returns:
        Path to a file that has been through :func:`load_era5` validation.

        Validating here rather than only at read time is deliberate: if the
        real service publishes different unit strings or a different time
        coordinate name than assumed, this surfaces it at the moment of
        download with a specific error, instead of days later inside the
        solver.

    Raises:
        CredentialsMissingError: no CDS credentials configured. The message
            carries full setup instructions in the current format.
        WeatherDataError: the downloaded file failed validation.
    """
    output_path = Path(output_path)

    if output_path.is_file() and not overwrite:
        # [S1]: fetch once, cache locally. Still validated, so a truncated or
        # stale cache cannot quietly become the basis of everything.
        load_era5(output_path)
        return output_path

    if not _credentials_present():
        raise CredentialsMissingError(_SETUP_INSTRUCTIONS)

    # Imported lazily so that reading cached weather never pulls in the
    # network client. Most of the system only ever reads.
    import cdsapi

    request = {
        "product_type": ["reanalysis"],
        "variable": list(ERA5_VARIABLES),
        "year": list(years),
        "month": list(months),
        "day": list(days),
        "time": list(hours),
        # CDS orders the bounding box North, West, South, East.
        "area": [lat_max_deg, lon_min_deg, lat_min_deg, lon_max_deg],
        "data_format": "netcdf",
        "download_format": "unarchived",
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)

    # Download to scratch first. CDS returns a ZIP whenever the request spans
    # more than one ERA5 stream, which ours always does (atmospheric + wave),
    # regardless of download_format. Confirmed against a real download; see
    # maritime.weather.archive. output_path is always a single merged NetCDF.
    with tempfile.TemporaryDirectory() as scratch:
        raw_path = Path(scratch) / "cds_download"
        cdsapi.Client().retrieve(CDS_DATASET, request, str(raw_path))

        if is_cds_archive(raw_path):
            merge_cds_archive(raw_path).to_netcdf(output_path)
        else:
            shutil.copyfile(raw_path, output_path)

    load_era5(output_path)
    return output_path
