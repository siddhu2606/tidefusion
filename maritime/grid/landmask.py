"""Natural Earth coastline acquisition and caching.

Supplies the land polygons that decide which H3 cells a ship may enter.

WHY 50m SCALE
    110m cannot resolve the Malacca or Singapore Straits at all -- the
    flagship corridor would be closed by the data, not by geography. 10m is
    seven times the size for detail a 52 km H3 cell cannot represent. 50m
    (~1.64 MB as GeoJSON) resolves every strait on this route while staying
    small enough to cache without ceremony.

WHY GeoJSON RATHER THAN SHAPEFILE
    Shapefiles need fiona or geopandas, which drag in GDAL -- a genuinely
    painful Windows install for no benefit here. GeoJSON needs only shapely
    and the standard library.

SOURCE VERIFIED 2026-08-03 by HEAD request before any code was written
against it. Same discipline as the CDS probe in Task 2: four assumptions
about an external service, four wrong.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from pathlib import Path

from maritime.grid.errors import LandMaskMissingError

__all__ = ["fetch_land_polygons", "load_land_polygons", "LAND_GEOJSON_URL"]


LAND_GEOJSON_URL = (
    "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/"
    "master/geojson/ne_50m_land.geojson"
)

DEFAULT_CACHE_PATH = Path("data") / "ne_50m_land.geojson"

_SETUP_INSTRUCTIONS = f"""\
No cached coastline data, and the download failed.

The grid cannot be built without land polygons -- every cell would be
classified ocean, and routes would sail across continents.

To fix, either:

  1. Restore network access and re-run. The file is fetched automatically from
     {LAND_GEOJSON_URL}

  2. Or download it manually and save it to {DEFAULT_CACHE_PATH}:
       curl -L -o {DEFAULT_CACHE_PATH} {LAND_GEOJSON_URL}

Natural Earth is public domain; no account or credentials are required.
"""


def fetch_land_polygons(
    cache_path: str | Path = DEFAULT_CACHE_PATH, *, overwrite: bool = False
) -> Path:
    """Download the coastline GeoJSON, or return the cached copy.

    Cached by default for the same reason [S1] caches weather: this is static
    reference data that does not change between runs, and re-downloading it on
    every grid build is waste.

    Raises:
        LandMaskMissingError: no cache and the download failed. The message
            carries manual download instructions.
    """
    cache_path = Path(cache_path)

    if cache_path.is_file() and not overwrite:
        return cache_path

    cache_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        request = urllib.request.Request(
            LAND_GEOJSON_URL, headers={"User-Agent": "maritime-router/0.1"}
        )
        with urllib.request.urlopen(request, timeout=120) as response:
            payload = response.read()
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise LandMaskMissingError(
            f"{_SETUP_INSTRUCTIONS}\nUnderlying error: {type(exc).__name__}: {exc}"
        ) from exc

    cache_path.write_bytes(payload)
    return cache_path


def load_land_polygons(cache_path: str | Path = DEFAULT_CACHE_PATH):
    """Load cached coastlines as a single prepared shapely geometry.

    Returns:
        A prepared union of every land polygon. Prepared geometry builds a
        spatial index once, turning tens of thousands of point-in-polygon
        tests from minutes into seconds -- and the grid build does exactly
        that, once per cell.

    Raises:
        LandMaskMissingError: the cache is absent or unreadable.
    """
    from shapely.geometry import shape
    from shapely.ops import unary_union
    from shapely.prepared import prep

    cache_path = Path(cache_path)
    if not cache_path.is_file():
        raise LandMaskMissingError(_SETUP_INSTRUCTIONS)

    try:
        collection = json.loads(cache_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise LandMaskMissingError(
            f"{cache_path} is not readable GeoJSON ({exc}). Delete it and "
            "re-run to re-download."
        ) from exc

    features = collection.get("features")
    if not features:
        raise LandMaskMissingError(
            f"{cache_path} contains no features. Delete it and re-run."
        )

    return prep(unary_union([shape(f["geometry"]) for f in features]))
