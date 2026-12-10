# CLAUDE.md

Behavioral guidelines to reduce common LLM coding mistakes. Merge with project-specific instructions as needed.

**Tradeoff:** These guidelines bias toward caution over speed. For trivial tasks, use judgment.

## 1. Think Before Coding

**Don't assume. Don't hide confusion. Surface tradeoffs.**

Before implementing:
- State your assumptions explicitly. If uncertain, ask.
- If multiple interpretations exist, present them - don't pick silently.
- If a simpler approach exists, say so. Push back when warranted.
- If something is unclear, stop. Name what's confusing. Ask.

## 2. Simplicity First

**Minimum code that solves the problem. Nothing speculative.**

- No features beyond what was asked.
- No abstractions for single-use code.
- No "flexibility" or "configurability" that wasn't requested.
- No error handling for impossible scenarios.
- If you write 200 lines and it could be 50, rewrite it.

Ask yourself: "Would a senior engineer say this is overcomplicated?" If yes, simplify.

## 3. Surgical Changes

**Touch only what you must. Clean up only your own mess.**

When editing existing code:
- Don't "improve" adjacent code, comments, or formatting.
- Don't refactor things that aren't broken.
- Match existing style, even if you'd do it differently.
- If you notice unrelated dead code, mention it - don't delete it.

When your changes create orphans:
- Remove imports/variables/functions that YOUR changes made unused.
- Don't remove pre-existing dead code unless asked.

The test: Every changed line should trace directly to the user's request.

## 4. Goal-Driven Execution

**Define success criteria. Loop until verified.**

Transform tasks into verifiable goals:
- "Add validation" → "Write tests for invalid inputs, then make them pass"
- "Fix the bug" → "Write a test that reproduces it, then make it pass"
- "Refactor X" → "Ensure tests pass before and after"

For multi-step tasks, state a brief plan:
```
1. [Step] → verify: [check]
2. [Step] → verify: [check]
3. [Step] → verify: [check]
```

Strong success criteria let you loop independently. Weak criteria ("make it work") require constant clarification.

---

**These guidelines are working if:** fewer unnecessary changes in diffs, fewer rewrites due to overcomplication, and clarifying questions come before implementation rather than after mistakes.

Phase 1 Build Orchestration — Maritime Route Optimizer
How to use this document

Paste the Ground Truth Constraints section into CLAUDE.md in the repo root so it's loaded every session. Then work through Task Sequence one task at a time, pasting the Per-Task Loop prompt for each. Do not let the agent skip ahead to a later task while an earlier one has open verification items — the dependency order below is deliberate (A2 depends on A1's state shape, A3's fuel model feeds A2's edge costs, A4 depends on A2 running three ways, C1 must exist before A3/A2 write any weather-consuming code, C2 needs A1+A2's outputs to enumerate failure modes).

Ground Truth Constraints (put this in CLAUDE.md, load every session)
PROJECT: Phase 1 maritime route optimizer — weather-aware, RTA-constrained joint
speed+route optimization. Singapore↔Rotterdam is the flagship demo corridor.

LOCKED ARCHITECTURE DECISIONS (do not re-litigate these — if one seems wrong,
stop and flag it explicitly rather than silently deviating):

[S1] Weather data: static ERA5 snapshot for development, no live API calls in
     Phase 1. Fetch once, cache locally, build everything against the cached file.
[S2] Storage: Parquet/SQLite + pickled H3 cell set. No PostgreSQL/PostGIS in
     Phase 1 — nothing in this phase performs spatial queries against a database.
[S3] Ocean currents: explicitly OUT of scope for Phase 1. Wind + wave height +
     wave direction only. Do not add a currents term "since we're in there anyway."
[MAP] Leaflet, not Mapbox. No API key dependency for Phase 1.

[A1] Optimization objective: joint speed + route optimization against a
     user-supplied required-time-of-arrival (RTA). NOT pure fuel minimization
     with unconstrained speed (that trivially returns minimum legal speed and
     is a known-wrong formulation — do not implement it even as a stepping stone).

[A2] Search state is (cell, time_bucket, speed_on_last_leg) — NOT (cell) alone.
     Implementation is a time-layered DP sweep forward over discrete time
     buckets on a DAG (time only moves forward → no closed-set/priority-queue
     logic, vectorize with numpy per layer). Explicitly NOT: hand-rolled A* with
     a heuristic (heuristic admissibility bugs fail silently), NOT scipy Dijkstra
     on a materialized time-expanded graph (edge weights depend on departure
     time and cannot be cached — this rematerializes a ~12M-edge graph per query).
     H3 PENTAGON HANDLING IS MANDATORY: 12 of the grid's cells have 5 neighbors,
     not 6. Any code assuming exactly 6 neighbors is a bug. Test this explicitly —
     at minimum, confirm the corridor mask doesn't silently drop pentagon cells
     and that the neighbor-expansion step handles 5-neighbor cells correctly.
     Edge cost uses REAL great-circle distance between H3 cell centroids, not a
     fixed cell width (hex cell area varies ~2x across a single resolution).

[A3] Fuel/resistance model: Admiralty coefficient (calm-water fuel/mile) +
     Kwon's method (added resistance by Beaufort number AND relative weather
     heading — head/bow/beam/following seas, not head-seas-only). Both run off
     vessel type, deadweight, and speed — data the UI already collects. NOT
     Holtrop-Mennen (needs ~15 hull parameters we have no sourced/defensible
     values for) and NOT STAwave-1 (head-seas-only, structurally cannot
     represent the heading-change mechanism the router exists to exploit).
     Dashboard must present fuel savings as RELATIVE/DIRECTIONAL ("X% less than
     baseline, same arrival time"), never as an absolute-tonnage claim — Admiralty
     precision does not support absolute claims.

[A4] Validation baseline is a THREE-WAY decomposition, all three legs from the
     SAME solver (so none can cross land):
       1. Shortest sea route, constant service speed (no weather knowledge)
       2. Shortest sea route, optimized speed only (no route optimization)
       3. Fully optimized route + speed (the product)
     Dashboard headline number = (2) vs (3), i.e. the weather-routing-attributable
     saving specifically — NOT (1) vs (3), which bundles in slow-steaming savings
     operators already capture for free. Show the full breakdown as a secondary
     detail, not the primary claim.
     Do NOT use a raw great-circle line as any baseline — it crosses land on this
     corridor and produces a nonsense denominator.

[C1] Every physical-quantity variable name carries its unit as a suffix:
     speed_kn, speed_mps, dist_nm, fuel_t_per_h, wave_dir_from_deg, etc.
     All unit conversions live in ONE module (e.g. `units.py`) — no ad-hoc
     conversion arithmetic inline anywhere else in the codebase.
     wave_dir_from_deg is METEOROLOGICAL CONVENTION: direction the wave is
     COMING FROM, not traveling toward. This must never be silently treated as
     a heading/bearing (direction of travel) — that flip is the single highest-
     risk silent bug in this system (optimizer steers INTO storms while
     reporting savings, with no crash, no failing assertion, no visual tell).
     MANDATORY: explicit unit tests pinning the direction convention before any
     Kwon/heading code is trusted — e.g. "wave from the north (0°) hitting a
     ship heading south (180°) must register as a FOLLOWING sea," checked
     against Kwon's actual expected resistance output, not just the arithmetic.

[C2] API failures for route requests use a typed error taxonomy, not generic
     HTTP errors or silent best-effort routes with buried warnings. Minimum
     required codes:
       - RTA_INFEASIBLE → must include the earliest achievable arrival time
         (computed as a byproduct of the same DP sweep, not a separate solve)
       - PORT_NOT_NAVIGABLE → must include nearest navigable H3 cell + distance,
         with a snap threshold. THIS WILL FIRE ON THE FLAGSHIP DEMO: Singapore
         and Rotterdam are both inside land cells at the planned H3 resolution.
         This is not hypothetical edge-case handling — build and test this path
         first, against these two exact ports, before anything else in C2.
       - WEATHER_WINDOW_EXCEEDED → voyage duration exceeds available forecast
         horizon (relevant because ERA5, unlike GFS, gives headroom here — but
         still must be a real, tested code path, not an assumption)
     Every error response must give the frontend enough to render a specific,
     actionable state — never a generic failure box.

[P1] Weather serves to the frontend map straight from the native lat-lon grid
     (via xarray, in the format leaflet-velocity expects), with stride/downsample
     driven by map zoom level. H3 is INTERNAL TO THE SOLVER ONLY — there is no
     H3-to-map-overlay conversion path in this system. Do not build one.

SCOPE BOUNDARIES (Phase 2+, not Phase 1 — do not build):
- Live weather API integration (S1)
- PostgreSQL/PostGIS (S2)
- Ocean currents (S3)
- Absolute-accuracy fuel model / hull parameter library (A3)
- Deep reinforcement learning routing (A2 — DP is Phase 1's committed approach)
- Raster tile pre-rendering for the map (P1)
- Load/capacity planning, predictive maintenance, ERP integration (out of
  product scope entirely per earlier scoping)
Task Sequence (build in this order — each depends on the prior)
units.py (C1 foundation) — conversion module + direction-convention pinning tests. Nothing else gets written until this exists and its tests pass.
Weather ingestion (S1) — fetch/cache static ERA5 snapshot, expose as xarray-loadable local file.
H3 grid + corridor masking (A2 foundation, S2 storage) — build the grid, confirm pentagon cells survive masking, persist to Parquet/pickle.
Fuel/resistance model (A3) — Admiralty + Kwon, consuming units.py types, tested against hand-computed reference cases including at least one non-head-sea case.
Time-layered DP solver (A1 + A2) — the core algorithm. This is the highest-risk task; see verification requirements below.
Three-way baseline runner (A4) — same solver, three configurations, wired to real (non-great-circle) routes.
API layer + error taxonomy (C2) — including the Singapore/Rotterdam land-cell path tested explicitly.
Weather map endpoint (P1) — native grid, zoom-tied downsampling, no H3 involved.
Frontend integration — voyage form, map, results dashboard showing the (2)-vs-(3) headline number with the full breakdown available underneath.
Per-Task Loop (repeat for every task above)

Paste this structure for each task, filling in {TASK} and {CONSTRAINT_IDS}:

TASK: {TASK}
RELEVANT CONSTRAINTS: {CONSTRAINT_IDS} (re-read the matching section in
Ground Truth Constraints above before starting)

Do NOT write implementation code yet. First:

1. STATE YOUR PLAN: In 5-10 lines, describe exactly what you're about to build
   and which locked decision(s) it implements. If your plan deviates from a
   locked decision in ANY way, stop and say so explicitly — do not silently
   "improve" on it.

2. STATE YOUR TEST PLAN: Before writing implementation code, list the specific
   test cases you will write, including at minimum:
   - One hand-computable case you can verify by arithmetic, not just "it runs"
   - Any edge case named in the relevant constraint section above (pentagon
     cells, wave-direction convention, land-cell ports, RTA infeasibility, etc.)
   - A negative case (what should this correctly REJECT or FAIL on)

Wait for me to confirm the plan before implementing, unless I've told you to
proceed autonomously for this session.

3. IMPLEMENT, writing tests alongside code, not after.

4. RUN THE TESTS. Show me the output. A task is not complete because code
   exists — it is complete when its tests pass AND the tests actually exercise
   the specific risk named in the constraint (a passing test suite that never
   touches the wave-direction convention proves nothing about the wave-direction
   bug).

5. SELF-CHECK AGAINST THE CONSTRAINT TEXT: Re-read the relevant Ground Truth
   Constraints section line by line against what you built. Call out explicitly:
   "This satisfies X, X, X. I am uncertain about Y." Do not report full
   compliance if you are not confident — flag uncertainty instead of hiding it.

6. ONLY THEN mark the task complete and move to the next one in sequence.
Standing Rules for the Whole Session
If a locked decision seems wrong once you're implementing it, say so and stop — do not quietly work around it. Several of these decisions (A2's state shape especially) were chosen specifically to prevent silent-failure bugs; a workaround that seems locally reasonable can reintroduce exactly the bug class the decision was designed to prevent.
No task is "mostly done." Given this codebase's specific risk profile (bugs with zero runtime signal — wrong routes that look plausible), partial completion on core solver/physics tasks is functionally the same as not done. Flag genuinely blocked items explicitly rather than shipping a stub that passes a shallow test.
When in doubt about scope, check the Scope Boundaries list before building anything not explicitly named in a task. Building ahead of the task sequence (e.g. starting DRL groundwork, or a currents term) is scope creep even if it seems helpful.
Every fuel/dashboard number must be traceable to which of the three A4 baseline legs it came from. If you're not sure which leg a displayed number represents, don't display it yet — ask.