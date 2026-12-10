# MOD-002: maritime.weather

**Document ID:** MOD-002
**Version:** 2.1
**Status:** APPROVED — live path VERIFIED against a real download
**Owner:** Engineering
**Date:** 2026-08-03
**Supersedes:** —
**Implements:** `[S1]` (static cached ERA5), `[S3]` (no currents), `[P1]` (native grid to the map)

---

## 1. Purpose

Owns the boundary between raw ERA5 files and the rest of the system: fetching
one snapshot, caching it, validating it on the way in, and exposing it both as
a native-grid dataset and as a validated scalar value type.

The loader does not trust the file. A cached snapshot is an input from outside
the system, and the defect this project exists to avoid — a plausible number
carrying the wrong unit or the wrong convention — arrives through data as
readily as through code. MOD-001 pinned the convention in our arithmetic; this
module pins it where real data crosses the boundary.

## 2. Scope

**In scope:** CDS fetch and cache, file validation, synthetic fixtures, the
`WeatherState` value type, and the wind/wave convention check.

**Out of scope:**

| Concern | Owner |
|---|---|
| H3 regridding | Task 3, `grid/`. **H3 appears nowhere in this package** per `[P1]` |
| Deciding which cells are navigable | Task 3 — "is this water" is a grid question |
| Ocean currents | `[S3]`, Phase 1.5. Rejected at ingest here |
| Serving weather over HTTP | Task 8 |

## 3. Definitions and Conventions

**Native grid** — ERA5's lat-lon grid, latitude **descending** (north to
south). Preserved unchanged. Per `[P1]` this is what the frontend map consumes
and it is never converted to H3.

**`mwd` / `wave_dir_from_deg`** — METEOROLOGICAL convention: the bearing waves
come FROM. Confirmed against ECMWF documentation, and it matches MOD-001.

> **Trap for Phase 1.5.** ERA5's **2D wave spectra** use the *oceanographic*
> convention, where 0° means propagating TOWARD the north — the opposite. Two
> contradictory conventions live in the same product family. Any future work
> reaching for spectra to improve the resistance model will get a silently
> inverted direction from the same source.

**NaN policy** — the split is the design:

| Layer | NaN | Why |
|---|---|---|
| Dataset on disk | **preserved** | Wave height is genuinely undefined over land and ice. Filling it invents wave heights for dry land and leaves Task 3 unable to tell water from not-water |
| `WeatherState` | **rejected** | Every comparison against NaN is False, so the cost function would mis-rank a cell instead of failing |

## 4. Interface Specification

| Symbol | Signature | Returns | Raises |
|---|---|---|---|
| `WeatherState` | frozen dataclass | validated scalar weather | `ValueError` on NaN, negative magnitude, bearing off `[0,360)` |
| `load_era5` | `(path, *, required_start=None, required_end=None)` | `xr.Dataset`, native grid, time coord named `time` | `FileNotFoundError`, `OutOfScopeVariableError`, `MissingVariableError`, `UnexpectedUnitsError`, `WaveConventionError`, `WeatherWindowExceededError` |
| `check_wind_wave_alignment` | `(dataset, *, source)` | `AlignmentResult` | `WaveConventionError` |
| `AlignmentResult` | frozen dataclass | `status`, `coverage_fraction`, `qualifying_cells`, `water_cells`, `median_separation_deg` | — |
| `synthetic_era5` | keyword-only, seeded | ERA5-shaped `xr.Dataset` | — |
| `fetch_era5` | keyword-only, `output_path` required | `Path` to a validated, merged file | `CredentialsMissingError`, any `WeatherDataError` |
| `is_cds_archive` | `(path)` | `bool` — ZIP or bare NetCDF | — |
| `merge_cds_archive` | `(path)` | merged `xr.Dataset` on the wind grid | `ValueError` if a stream is absent |
| `synthetic_cds_archive` | `(path, ...)` | two-member ZIP mirroring real CDS | — |

Errors are typed, seeding the taxonomy `[C2]` requires in Task 7.

## 5. Requirement Traceability Matrix

| Clause | Implementing symbol | Verifying test | Status |
|---|---|---|---|
| `[S1]` static snapshot, no live calls in normal operation | `fetch_era5` cache short-circuit | `test_cached_file_short_circuits_without_needing_credentials` | ✅ |
| `[S1]` fetch once, cache locally | `fetch_era5(overwrite=False)` | `test_cached_file_is_still_validated` | ✅ |
| `[S1]` expose as xarray-loadable local file | `load_era5` | `test_roundtrips_a_cached_file` | ✅ |
| `[S1]` live fetch from CDS | `fetch_era5` request payload | **real download, 2026-08-03** (not automatable — needs credentials + network) | ✅ |
| CDS returns a per-stream ZIP | `merge_cds_archive` | `test_merge_yields_all_four_variables_on_the_wind_grid` | ✅ |
| Wave grid is coarser and must be reconciled (W1) | `_interpolate_waves_onto` | `test_TRUE_WAVE_RESOLUTION_IS_RECORDED` | ✅ |
| Bearings must interpolate circularly | `bearing_to_unit_vector_array` | `test_BEARING_INTERPOLATION_HANDLES_THE_WRAP_POINT` | ✅ |
| Convention check must not pass vacuously | fixture wind amplitude | `test_FIXTURE_HAS_ENOUGH_WIND_SEA_TO_EXERCISE_THE_CHECK` | ✅ |
| `[S3]` no ocean currents | `OUT_OF_SCOPE_VARIABLES`, `ERA5_VARIABLES` | `test_14_OCEAN_CURRENTS_ARE_REJECTED`, `test_request_excludes_currents_per_S3` | ✅ |
| `[P1]` native lat-lon grid preserved | `load_era5` returns unregridded | `test_latitude_is_descending_like_real_era5` | ✅ |
| `[P1]` no H3-to-map conversion path | H3 imported nowhere in this package | — (structural) | ✅ |
| Units must not silently drift | `ACCEPTED_UNITS` | `test_08_WRONG_UNITS_FAIL_LOUDLY`, `test_08a_accepts_equivalent_spellings_of_the_same_unit` | ✅ |
| Wave convention must match MOD-001 | `check_wind_wave_alignment` | `test_flipped_wave_direction_IS_REJECTED` | ✅ |
| NaN must not reach the physics | `WeatherState.__post_init__` | `test_REJECTS_NAN_WAVE_HEIGHT` | ✅ |
| NaN must survive on disk | `load_era5` | `test_06c_PRESERVES_nan_rather_than_filling_it` | ✅ |

## 6. Verification Record

**Command:** `.venv\Scripts\python.exe -m pytest`

**Result:** **107 passed, 1 skipped** — real run, 2026-08-03.

**Skipped:** `test_TASK4_kwon_resistance_ordering_confirms_the_convention` (MOD-001 OI-2).

### Live verification against Copernicus CDS — 2026-08-03

20°×20° North Atlantic probe (20-40°N, 40-20°W), 2024-01-01 00Z, 4 variables.
Completed in **43 s**; full `load_era5` validation passed.

**Four assumptions broken.** Every one would have surfaced later and more
expensively:

| Assumed | Actual |
|---|---|
| One NetCDF file | **ZIP, one member per ERA5 stream.** `download_format: "unarchived"` means "not zipped *if single file*", and a wind+wave request never is |
| Waves interpolated to 0.25° | **Waves are natively 0.5°.** CDS reconciles nothing. 81×81 wind vs 41×41 waves over one box |
| Time coordinate `time` | **`valid_time`.** The defensive both-names handling was the only reason this did not break |
| `mwd` units `'degrees'` | **`'Degree true'`.** Passed only because `"degree true"` was speculatively listed in `ACCEPTED_UNITS` — luck, not foresight |

**A fifth failure preceded all of these:** a 403 on the first attempt. The
account authenticated correctly; the dataset licence had not been accepted.
Licences do not migrate from the legacy service.

### Threshold calibration — the check was rejecting valid data

`check_wind_wave_alignment` was written with a 5 m/s wind filter, chosen by
judgement. Measured against the real probe (6561 cells):

| wind ≥ | median separation | if inverted | margin to the 90° limit |
|---|---|---|---|
| 0 m/s | **96.9°** | 83.1° | 6.9° — **rejects valid ERA5** |
| 5 m/s *(original)* | 81.7° | 98.3° | 8.3° |
| 8 m/s | 48.0° | 132.0° | 42.0° |
| **10 m/s** *(adopted)* | **30.7°** | **149.3°** | **59.3°** |
| 12 m/s | 23.3° | 156.7° | 66.7° |

Unfiltered, the check **fails on correct data**. At 5 m/s it passed with 8° of
margin — valid at 81.7 and inverted at 98.3, both a hair from the limit, which
is not a detector. The cause is physical: below roughly 8 m/s the sea is
swell-dominated, and swell from distant storms is decoupled from local wind,
so those cells carry no information about the convention.

Raised to 10 m/s. Only ~6% of cells qualify; `ALIGNMENT_MIN_SAMPLES` keeps the
check silent rather than guessing when too few do.

### Mutation checks — two run, and the second one initially FAILED

**Mutation A — sign flip in `uv_to_speed_and_dir_from`.** Caught by 2 tests.

But only the north/south cases failed. `atan2(0, ±1)` is 0 or 180, where
`270+x` and `270−x` coincide, so the **east/west cases are structurally blind
to this defect** — and `test_w5`, the integration test, was using `u=1, v=0`.
It would have passed against a reversed wind convention. Changed to a diagonal
flow (`u=1, v=1` → 225°), which is not blind. Recorded because the lesson
generalises: convention tests must not sit on the axes where the error cancels.

**Mutation B — 180° flip of `mwd` at the ingest boundary. INITIALLY PASSED ALL
91 TESTS.**

The cause is circularity, not an oversight in test selection. Every test
derived its expectation *from the loaded value*: take `d`, assert course `d` is
a head sea. Flip `d` to `d+180` and the expectation flips with it,
self-consistently. No test over synthetic data could catch it, because the
synthetic convention is one we authored.

Closed by `check_wind_wave_alignment`. Wind raises waves, so in a wind-driven
sea the two directions broadly agree; if they are broadly opposed, one is
inverted. Physics supplies the external reference the tests could not. This
required making synthetic `mwd` derive from synthetic wind, so the fixture has
a real wind/wave relationship — which is also higher fidelity to actual ERA5.

**Mutation B re-run after the fix: caught by 12 tests.**

## 7. Known Limitations

1. ~~THE LIVE FETCH PATH HAS NEVER RUN.~~ **Closed in v2.0.** Verified
   2026-08-03: 20°×20° North Atlantic probe, 43 s, full validation passed.
2. ~~The CDS request payload is unverified.~~ **Verified 2026-08-03.**
3. ~~ERA5 unit strings are unverified.~~ **Verified:** `'m s**-1'`, `'m'`,
   `'Degree true'`.
4. ~~Time coordinate name is unverified.~~ **Verified: `valid_time`.**
   Both names still accepted, since older cached files use `time`.
4a. **The live fetch path is verified but not automatically tested.** It needs
   credentials and network, so CI cannot run it. `synthetic_cds_archive`
   covers the unpack-and-merge logic; the network call itself does not regress
   silently only because the request payload is now known-good.
4b. **Interpolating waves onto the wind grid adds no information.** The merged
   file looks like 0.25° data. `true_wave_resolution_deg` records that it is
   not. Task 3 must read that attribute, not the grid spacing.
5. **The alignment check is statistical, not per-cell.** Swell travels
   independently of local wind. Median across cells with wind ≥ **10 m/s**
   (calibrated, not chosen — see §6), silent below 50 usable samples.
   Only ~6% of cells in the probe qualified; that is the intended trade.
6. **THE CHECK IS DATASET-LEVEL, NOT REGION-LEVEL, AND IS SILENT OVER ROUGHLY
   HALF THE CORRIDOR.** Measured on the approved box (lat -10…60, lon -10…110)
   across four seasons, 2026-08-03:

   | | |
   |---|---|
   | Whole-dataset median separation | **8.2°** (limit 90°), margin 81.8° — ACTIVE, passes |
   | Qualifying cells | 56,018 of 650,608 water cells (**8.6%**) |
   | Region-seasons SILENT | **19 of 40** |

   `load_era5` computes ONE median across the whole file. It never evaluates a
   region individually, so it passes on the strength of windy legs while
   having no coverage at all over calm ones.

   **Malacca Strait / Singapore is SILENT in all four seasons** (0-19
   qualifying cells of 1,892 water cells; peak coverage 1.0%). The Arabian Sea
   is silent in both inter-monsoons; the Bay of Bengal in Jan and Apr; the Red
   Sea in three of four.

   **This is accepted, deliberately.** An inverted wave convention is a
   file-format property and would apply to every cell equally, so a
   dataset-level median with 81.8° of margin catches it decisively. There is
   no realistic failure in which one region is inverted and another is not.

   The silence is also honest rather than a gap: Malacca is swell- and
   tide-dominated with light winds year-round, so there is no wind-sea signal
   to check against. Buying coverage by lowering the threshold reintroduces
   the false positive that closed OI-8 — at 0 m/s the check rejects valid
   ERA5 at 96.9°.

   **What this does NOT protect against:** a region-specific data anomaly in a
   calm region. Nothing in the system would detect that.

   **Made visible at runtime (v2.1).** Every loaded dataset now carries
   `alignment_status`, `alignment_coverage_fraction` and
   `alignment_min_wind_mps`. The silence is recorded in the file itself, not
   only in this document, so an engineer inspecting a weather file can see how
   much of it the convention check could speak for.

7. **Carried to Tasks 5-6 — a product consequence, not a defect.** Malacca has
   0-1% of cells above 10 m/s in every season measured. Weather there is light
   year-round, so routing through that leg is governed by land constraints and
   channel geometry rather than added resistance. Fuel savings on the flagship
   Singapore-Rotterdam corridor will come from the Arabian Sea (SW monsoon),
   Mediterranean and Biscay/North Sea legs. Worth knowing before a demo
   narrative is built around the Malacca end of the route.

8. **It cannot detect a small angular bias**, only a gross inversion. A
   systematic 30° offset would pass. Gross inversion is the failure that
   matters; a 30° bias degrades routing quality rather than reversing it.

## 8. Open Items

| ID | Item | Owner | Status | Risk if unresolved |
|---|---|---|---|---|
| OI-6 | Run a real CDS fetch and confirm payload, unit strings, time coordinate | Task 2 | **CLOSED 2026-08-03** — probe succeeded in 43 s; four assumptions broken, see §6 | — |
| OI-7 | Confirm ERA5 wave resolution | Task 3 | **CLOSED 2026-08-03** — waves are natively 0.5°, wind 0.25°, and CDS does **not** reconcile them. Decision W1: interpolate at ingest, record true resolution as metadata | **Carried to Task 3:** effective wave resolution is ~55 km. H3 res 4 (~22 km edge) means ~6 cells share one genuine wave value. Choose H3 resolution against 0.5°, not 0.25° |
| OI-8 | Re-check alignment thresholds against real ERA5 | Task 2 | **CLOSED 2026-08-03** — the concern was real. The unfiltered check **rejects valid ERA5** (96.9° vs a 90° limit), and the initial 5 m/s filter passed with only 8° of margin. Raised to 10 m/s on measured data: valid 30.7°, inverted 149.3° | — |

## 9. References

| Source | Status |
|---|---|
| `CLAUDE.md` `[S1]`, `[S3]`, `[P1]` | Authoritative |
| [ECMWF: mean wave direction follows the atmospheric (from) convention; 2D spectra use the oceanographic (toward) convention](https://www.ecmwf.int/en/forecasts/documentation-and-support/2d-wave-spectra) | **Verified** — the basis of the whole convention chain |
| [CDS API setup, post-migration](https://cds.climate.copernicus.eu/how-to-api) | **Verified** — endpoint and two-line `.cdsapirc` format |
| [Legacy CDS decommissioned 2024-09-26](https://forum.ecmwf.int/t/sep-2024-new-cds-api-error/5693) | **Verified** |
| ERA5 variable unit strings | **Verified 2026-08-03** by inspecting a real download: `u10`/`v10` `'m s**-1'`, `swh` `'m'`, `mwd` `'Degree true'` |
| `reanalysis-era5-single-levels` request schema | **Verified 2026-08-03** — the payload in `fetch.py` returned usable data in 43 s |
| CDS packages multi-stream requests as a ZIP | **Verified 2026-08-03** — two members, `data_stream-oper_*` and `data_stream-wave_*` |
| ERA5 wave grid is 0.5°, atmospheric 0.25°, unreconciled | **Verified 2026-08-03** — 41×41 vs 81×81 over one box |

---

## Revision History

| Version | Date | Author | Change |
|---|---|---|---|
| 2.1 | 2026-08-03 | Engineering | Alignment provenance recorded on every loaded dataset: `alignment_status` (active/silent), `alignment_coverage_fraction`, `alignment_qualifying_cells`, `alignment_water_cells`, `alignment_median_separation_deg`, `alignment_min_wind_mps`. A check that passed and a check that never ran were previously indistinguishable, which matters because roughly half of all corridor region-seasons have no coverage. The threshold is recorded per-file because it is calibrated and has already moved once (5 -> 10 m/s). Measured corridor values: status `active`, coverage 8.6%, median 8.2 deg. |
| 2.0 | 2026-08-03 | Engineering | Live path verified against a real CDS download. Four assumptions broken: CDS returns a ZIP of per-stream files, not one NetCDF; wind 0.25° and waves 0.5° with no reconciliation; time coordinate is `valid_time`; `mwd` units are `'Degree true'`. Added `archive.py` to unpack and merge, with circular (vector) interpolation for wave direction — a plain numeric interpolation puts the midpoint of 359° and 1° at 180°. Alignment threshold recalibrated on measured data from 5 to 10 m/s; the unfiltered form was rejecting valid ERA5. OI-6, OI-7, OI-8 all closed. |
| 1.0 | 2026-08-03 | Engineering | Initial issue. Task 2 complete on synthetic data; live-fetch path unverified. Mutation B exposed and closed a convention hole that had passed 91 tests. |
