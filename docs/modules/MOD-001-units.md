# MOD-001: maritime.units

**Document ID:** MOD-001
**Version:** 1.3
**Status:** APPROVED
**Owner:** Engineering
**Date:** 2026-08-03
**Supersedes:** —
**Implements:** `[C1]` (CLAUDE.md lines 129-141)

---

## 1. Purpose

Holds every unit conversion in the system, and defines the wave-direction
convention that the fuel model and solver depend on.

It was built first, before any code that consumes weather, because a reversed
wave-direction convention has no runtime signal. The optimizer would route
into heavy weather while reporting a fuel saving: no exception, no failing
assertion, no visual tell on the map. Nothing downstream can detect it, so it
has to be pinned here.

## 2. Scope

**In scope:** scalar unit conversion (speed, distance), compass-angle
normalisation, wave encounter-angle computation, encounter-sector
classification, wind-speed-to-Beaufort conversion.

**Out of scope:**

| Concern | Owner |
|---|---|
| Added-resistance physics; the coefficients attached to each sector | Task 4 (A3), `vessel/` |
| Whether Beaufort is clamped at the top of the scale | Task 4 (A3) — a physics call, not a conversion |
| Great-circle distance between H3 centroids | Task 3, `grid/` (consumes `km_to_nm`) |
| Time-bucket arithmetic | Task 5, `routing/` |

## 3. Definitions and Conventions

**`course_deg`** — compass bearing the ship TRAVELS TOWARD. 0 = north, clockwise.

**`wave_dir_from_deg`** — METEOROLOGICAL convention: the compass bearing the
waves COME FROM. Waves recorded as 000 are coming out of the north, therefore
travelling southward.

**Encounter angle** — `|wrap180(wave_dir_from_deg - course_deg)|`, folded to
`[0, 180]`. 0 is a head sea; 180 is a following sea.

The fold to `[0, 180]` deliberately discards which side the sea arrives on.
Waves square on the port side punish the hull the same as waves square on the
starboard side, so port/starboard is not part of the resistance question.

**Worked example** (the case named in `[C1]` line 140): ship on course 180
steaming south, waves from 000 out of the north. The waves travel south, the
same way as the ship, and overtake it from astern.
`|wrap180(0 - 180)| = 180` → `FOLLOWING`.

## 4. Interface Specification

| Symbol | Signature | Domain | Returns | Raises |
|---|---|---|---|---|
| `M_PER_NM` | `float` | — | `1852.0` exactly | — |
| `KM_PER_NM` | `float` | — | `1.852` exactly | — |
| `MPS_PER_KN` | `float` | — | `1852/3600` | — |
| `kn_to_mps` | `(speed_kn) -> float` | finite, ≥ 0 | m/s | `ValueError` on negative, NaN, inf |
| `mps_to_kn` | `(speed_mps) -> float` | finite, ≥ 0 | knots | `ValueError` on negative, NaN, inf |
| `nm_to_km` | `(dist_nm) -> float` | finite, ≥ 0 | km | `ValueError` on negative, NaN, inf |
| `km_to_nm` | `(dist_km) -> float` | finite, ≥ 0 | nm | `ValueError` on negative, NaN, inf |
| `normalize_bearing_deg` | `(deg) -> float` | finite | `[0, 360)` | `ValueError` on NaN, inf |
| `relative_wave_angle_deg` | `(course_deg, wave_dir_from_deg) -> float` | both finite | `[0, 180]` | `ValueError` on NaN, inf |
| `SeaSector` | `StrEnum` | — | `HEAD`/`BOW`/`BEAM`/`FOLLOWING` | — |
| `SECTOR_UPPER_BOUNDS_DEG_UNVERIFIED` | `tuple` | — | partition points | — |
| `sea_sector` | `(rel_wave_angle_deg) -> SeaSector` | finite, `[0, 180]` | sector | `ValueError` outside domain, NaN, inf |
| `beaufort_from_wind_mps` | `(wind_speed_mps) -> float` | finite, ≥ 0 | Beaufort, unclamped float | `ValueError` on negative, NaN, inf |
| `require_finite` / `require_non_negative` | `(value, name) -> float` | any | validated float | `ValueError` |
| `uv_to_speed_and_dir_from` | `(u_mps, v_mps) -> tuple` | signed, finite | `(speed_mps, dir_from_deg)` | `ValueError` on NaN, inf |
| `normalize_bearing_deg_array` | `(deg) -> ndarray` | any array | `[0,360)`, NaN passes through | — |
| `uv_to_speed_and_dir_from_array` | `(u_mps, v_mps) -> tuple[ndarray, ndarray]` | any arrays | as scalar twin | — |
| `relative_wave_angle_deg_array` | `(course_deg, wave_dir_from_deg) -> ndarray` | any arrays | `[0,180]` | — |

Speeds and distances are treated as magnitudes. A negative value means the
caller has confused a magnitude with a velocity component, which is surfaced
rather than propagated.

## 5. Requirement Traceability Matrix

| `[C1]` clause | Implementing symbol | Verifying test | Status |
|---|---|---|---|
| L129-130 — unit suffix on every physical-quantity name | all signatures in this module | `test_OI5_no_ambiguous_physical_parameter_names` (AST scan of `maritime/`) | ✅ |
| L131-132 — all conversions in ONE module | this module | `test_OI4_no_conversion_literals_outside_units_module` (AST scan of `maritime/`) | ✅ |
| L133-135 — `wave_dir_from_deg` is meteorological | `relative_wave_angle_deg` | `test_06`, `test_07`, `test_08`, `test_09`, `test_11`, `test_11a` | ✅ |
| L135-137 — must never be silently read as a travel bearing | `relative_wave_angle_deg` | `test_12`, `test_12a` (bidirectional guards) + mutation check §6 | ✅ |
| L138-140 — explicit test pinning the convention, wave from 000 vs course 180 → FOLLOWING | `sea_sector ∘ relative_wave_angle_deg` | `test_06_MANDATED_...` | ✅ |
| L140-141 — checked against Kwon's actual resistance output, not just arithmetic | *(Kwon does not exist until Task 4)* | `test_TASK4_kwon_resistance_ordering_confirms_the_convention` — **SKIPPED** | **OI-2** |
| NaN must not propagate (ERA5 `swh`/wind undefined over land and ice) | `require_finite` | `test_13`, `test_13a`, `test_14`, `test_15b`, `test_16a`, `test_17b` | ✅ |

## 6. Verification Record

**Command:** `.venv\Scripts\python.exe -m pytest`

**Result:** **36 passed, 1 skipped** — from a real run on 2026-08-03.

**Skipped tests:**

| Test | Reason |
|---|---|
| `test_TASK4_kwon_resistance_ordering_confirms_the_convention` | Deliberate carry-forward. Discharges `[C1]` L140-141, which requires Kwon's resistance output; Kwon does not exist until Task 4 (A3). Marked do-not-delete. |

**Defect found during verification.** The hypothesis property test
`test_20a` found a real bug that no tabled case would have reached:
`normalize_bearing_deg(-6.05e-207)` returned exactly `360.0`, violating the
`[0, 360)` contract. The true result `360 - 6.05e-207` is not representable in
float64 and rounds up. Fixed with an explicit upper-bound check.

**Mutation check** (DOC-000 §8):

| Field | Value |
|---|---|
| Defect introduced | 180° flip in `relative_wave_angle_deg` — simulates reinterpreting `wave_dir_from_deg` as a travel bearing |
| Result | **7 tests failed**, including all three anti-flip guards (`test_06`, `test_12`, `test_12a`) |
| Reverted | Yes — verified by re-reading the line and re-running to 36 passed |

**Mutation not detectable, by design:** swapping the subtraction order
(`course - wave_from`) does **not** fail, because the function is provably
symmetric in its arguments — which is what `test_18a` asserts. This is
correct behaviour, recorded here so a future reader does not mistake it for a
coverage gap.

## 7. Known Limitations

1. **Sector boundaries are `UNVERIFIED`.** The constant is named
   `SECTOR_UPPER_BOUNDS_DEG_UNVERIFIED` so the uncertainty cannot be read past.
   The convention (0° head, 180° following) is certain; the partition points
   are not. A web search during Task 1 confirmed Kwon's coefficient is a
   function of encounter angle, loading condition and ship type, and that the
   literature evaluates 30/60/90/120/150/180, but did not surface the table.
2. **`beaufort_from_wind_mps` is unclamped.** Real Beaufort tops out at 12;
   this returns whatever the formula gives. Clamping is a physics decision and
   belongs to Task 4.
3. ~~Clauses L129-132 are review-enforced, not tool-enforced.~~ **Closed in
   v1.1** by `tests/test_c1_enforcement.py`, an AST scan of `maritime/`.
   Superseded text retained per DOC-000 lifecycle. Original concern: nothing
   currently prevents a later module from doing `speed * 0.5144` inline. See
   OI-4/OI-5.
4. **Only one test is boundary-sensitive.** Run
   `pytest -m "not boundary_sensitive"` to exercise only assertions that hold
   under any partition.

## 8. Open Items

| ID | Item | Owner task | Status | Risk if unresolved |
|---|---|---|---|---|
| OI-1 | Confirm Kwon sector boundaries against a primary source | Task 4 (A3) | **OPEN — and now more suspect, see below** | Encounters mis-sectored near partition points; fuel model applies the wrong coefficient and route quality degrades silently |
| OI-2 | Unskip `test_TASK4_...` and assert HEAD > BOW > BEAM > FOLLOWING at fixed Beaufort | Task 4 (A3) | **OPEN — blocked on source acquisition** | `[C1]` L140-141 not discharged; convention pinned semantically but never checked against physics |
| OI-3 | Decide Beaufort int vs float, and clamping | Task 4 (A3) | **CLOSED** — [ADR-0001](../adr/ADR-0001-beaufort-as-float.md), float, approved 2026-08-03 | — |
| OI-4 | Enforcement for the single-conversion-module rule | Task 1 | **CLOSED** — `tests/test_c1_enforcement.py::test_OI4_...`, AST scan of `maritime/` | — |
| OI-5 | Enforcement for unit-suffix naming | Task 1 | **CLOSED** — `tests/test_c1_enforcement.py::test_OI5_...`, AST scan of `maritime/` | — |

**OI-1 counter-evidence found 2026-08-03.** Kim et al. (2017), *Ocean
Engineering* 141:465-476, p.473, describes speed loss by weather direction
using a partition of **head-to-bow 0-60 deg, beam 60-120 deg, following
above 120 deg**:

> "the speed loss for the wave and wind directions from head to bow seas
> (θ = 0-60°) is higher than the speed loss from beam directions
> (θ = 60-120°) and following sea"

This is Kim's own partition, not a reproduction of Kwon's, so it does not
settle OI-1. But it disagrees with the assumed
`SECTOR_UPPER_BOUNDS_DEG_UNVERIFIED` at the beam/following boundary --
120 deg versus the assumed 150 deg. Two published partitions differ, which
raises rather than lowers the odds that the constant in the code is wrong.
Do not treat 30/60/150 as probably-right pending confirmation.

**Sources checked and ruled out for the coefficient table:** Kim et al. (2017)
cites Kwon only as a comparison baseline. `sustainability-17-08466.pdf` in the
project's own research folder mentions Kwon once, in passing. Neither carries
the table.

**Source acquisition (OI-1, OI-2).** Kwon (2008) is a three-page article in
*The Naval Architect* (RINA), pp 14-16. It is paywalled and no open-access
full text was located. Task 4 cannot begin until the direction-reduction
coefficient table is in hand from that paper or a credible reproduction of it.
This is a procurement task with an unknown lead time, and it must run in
parallel with Tasks 2-3 rather than gating them. Candidate substitutes are
listed in §9.

## 9. References

| Source | Status |
|---|---|
| `CLAUDE.md` "Ground Truth Constraints" `[C1]`, lines 129-141 | Authoritative |
| Nautical mile = 1852 m exactly (international definition) | Verified |
| Beaufort relation `v = 0.836 · B^1.5` | Commonly cited; not checked against a primary source |
| Kwon, Y.J. (2008), *Speed loss due to added resistance in wind and waves*, The Naval Architect (RINA), pp 14-16 | **NOT OBTAINED.** Paywalled; no open-access full text located. Blocks OI-1, OI-2 and the ADR-0001 verification step |

**Candidate substitutes for the Kwon coefficient table** (none yet verified to
actually contain it — each needs opening and checking):

| Candidate | Why it might carry the table |
|---|---|
| [Townsin & Kwon, *Approximate formulae for the speed loss due to added resistance in wind and waves*](https://www.semanticscholar.org/paper/APPROXIMATE-FORMULAE-FOR-THE-SPEED-LOSS-DUE-TO-IN-Townsin-Kwon/b59f3dbc35a98f499ae503916bd0eb8cb9b6b86a) | The earlier work Kwon (2008) revises. Likely carries the original direction coefficients |
| [Kim et al. (2017), *Estimation of added resistance and ship speed loss in a seaway*](https://strathprints.strath.ac.uk/61349/1/Kim_etal_OE_2017_Estimation_of_added_resistance_and_ship_speed_loss.pdf) | Open-access via Strathprints; applies Kwon's method and papers of this kind usually reproduce the table |
| [Lu et al. (2015), *The influence of route choice and operating conditions on fuel consumption and CO2 emission of ships*](https://link.springer.com/article/10.1007/s00773-015-0367-5) | Weather-routing application of Kwon; same reasoning |

---

## Revision History

| Version | Date | Author | Change |
|---|---|---|---|
| 1.0 | 2026-08-03 | Engineering | Initial issue. Task 1 complete: module implemented, 36 tests passing, mutation check performed, 5 open items carried to Task 4. |
| 1.2 | 2026-08-03 | Engineering | Task 2 extensions. Added `uv_to_speed_and_dir_from` (ERA5 publishes wind as components; the from-convention must be decided in exactly one place). Added three vectorised twins for gridded data, each pinned to its scalar original by a property test so they cannot drift; twins pass NaN through where scalars reject it, matching the WeatherState split. Promoted `require_finite`/`require_non_negative` to public API so MOD-002 reuses the guard rather than reimplementing it. |
| 1.1 | 2026-08-03 | Engineering | Post-review. OI-3 closed by ADR-0001 (Beaufort as float). OI-4/OI-5 closed by `tests/test_c1_enforcement.py`; traceability matrix rows for L129-132 now carry verifying tests. OI-1/OI-2 marked blocked on source acquisition, with candidate substitutes listed. Suite now 46 passed, 1 skipped. |
