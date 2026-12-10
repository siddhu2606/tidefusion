"""Task 1: download Jan+Feb 2024 ERA5 (6-hourly) and rebuild the weather table.

Run:  .\\.venv\\Scripts\\python.exe scripts\\fetch_janfeb_weather.py

Needs CDS credentials (~/.cdsapirc or CDSAPI_URL/CDSAPI_KEY); see
maritime.weather.fetch for setup. Requests can queue for hours. Re-running is
safe: fetch_era5 reuses any month file already on disk ([S1] fetch once).

Outputs
    data/corridor_janfeb.nc                  merged Jan+Feb dataset
    data/grid/weather_table.parquet          rebuilt on the 2-month window
    data/grid/weather_table_seasonal.parquet the previous table, kept untouched
Done criterion: times continuous (6 h steps, no gaps) and >= 45 days.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

import numpy as np
import xarray as xr

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from maritime.grid.build import build_ocean_grid  # noqa: E402
from maritime.grid.sampling import sample_weather_onto_cells  # noqa: E402
from maritime.grid.store import save_weather_table  # noqa: E402
from maritime.weather.fetch import fetch_era5  # noqa: E402
from maritime.weather.loader import load_era5  # noqa: E402

DATA = ROOT / "data"
GRID_DIR = DATA / "grid"
MERGED = DATA / "corridor_janfeb.nc"
TABLE = GRID_DIR / "weather_table.parquet"
TABLE_BACKUP = GRID_DIR / "weather_table_seasonal.parquet"
STEP = np.timedelta64(6, "h")
MIN_DAYS = 45


def fetch_month(month: str, last_day: int) -> Path:
    path = DATA / f"corridor_2024_{month}.nc"
    print(f"[fetch] 2024-{month}: requesting (may queue at CDS) -> {path}", flush=True)
    return fetch_era5(
        output_path=path,
        years=("2024",),
        months=(month,),
        days=tuple(f"{d:02d}" for d in range(1, last_day + 1)),
    )


def main() -> int:
    DATA.mkdir(exist_ok=True)
    jan = fetch_month("01", 31)
    feb = fetch_month("02", 29)  # 2024 is a leap year

    if not MERGED.is_file():
        print("[merge] concatenating months", flush=True)
        merged = xr.concat(
            [xr.open_dataset(jan), xr.open_dataset(feb)], dim="valid_time"
        ).sortby("valid_time")
        merged.load().to_netcdf(MERGED)
    dataset = load_era5(MERGED)

    times = dataset["valid_time"].values
    steps = np.diff(times)
    span_days = (times[-1] - times[0]) / np.timedelta64(1, "D")
    assert (steps == STEP).all(), (
        f"time axis not continuous at 6 h: steps {np.unique(steps)}"
    )
    assert span_days >= MIN_DAYS, f"window is only {span_days:.1f} days"
    print(f"[check] {len(times)} steps, {times[0]} .. {times[-1]}, {span_days:.1f} days")

    if TABLE.is_file() and not TABLE_BACKUP.is_file():
        shutil.copyfile(TABLE, TABLE_BACKUP)
        print(f"[table] kept old table as {TABLE_BACKUP.name}")

    grid = build_ocean_grid()
    sampled = sample_weather_onto_cells(dataset, grid.ocean_cells)
    path = save_weather_table(sampled, GRID_DIR)
    print(
        f"[table] wrote {path}: {sampled.n_cells} cells x {sampled.n_times} times, "
        f"{sampled.n_filled} filled, {len(sampled.cells_without_weather)} without weather"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
