# TODOS

Deferred work captured during `/plan-eng-review` of `implementation_plan_1.md` on 2026-08-03.
Each item was explicitly considered and deferred, not forgotten.

---

## 1. Forecast horizon handling for the live weather swap

**What:** When ERA5 is replaced with live GFS or ECMWF forecasts in Phase 1.5, the forecast
runs out around day 16. Singapore → Rotterdam takes ~25 days at 14 knots. The final third of
every long route would have no weather data.

**Why:** ERA5 hides this completely — historical reanalysis covers any window you request. The
defect appears at the exact moment you switch to live data, which is also the moment you are
demoing to real customers.

**Pros of doing it:** Makes the "swapping in a live API is a data-source change, not an
architecture change" claim in `implementation_plan_1.md:42` actually true.

**Cons:** Requires picking and staging a climatology dataset that Phase 1 does not otherwise
need.

**Context:** Standard practice is to optimize on forecast for the first N days and fall back to
climatology or a seasonal mean beyond it, then re-optimize underway as new forecast cycles land.
The time-layered DP already indexes weather by time bucket, so the fix lives inside
`get_weather()` as a data-source concern — the solver does not change. Candidate climatology
sources: ERA5 monthly means, or the WMO/NOAA marine climatological atlases.

**Depends on / blocked by:** Nothing. **Blocks:** live weather integration (Phase 1.5).

---

## 2. Acquire real historical voyage data for back-testing

**What:** `implementation_plan_1.md:124-126` marks historical back-testing as stretch, dependent
on data availability. Nobody owns actually getting that data.

**Why:** This is the only validation in the entire plan that proves anything about the real
world. The sanity-check suite in 1.4.1 compares the model against itself — it verifies the
solver works, but cannot verify the savings are real. Phase 1.4.3 then puts a "Savings Evidence"
panel in the product. Without this item, that panel displays self-referential numbers.

**Pros:** Even one real voyage changes the claim from "our model says so" to "we checked."
Strongest possible evidence for investor and customer conversations.

**Cons:** Depends on people outside the team, so it can sit blocked and look unactionable.

**Context:** Candidate sources — published noon-report datasets; AIS-derived actual tracks paired
with published voyage fuel figures; or a single friendly operator sharing one voyage. Because
ERA5 is reanalysis, you can reconstruct the exact weather that ship experienced, which is
precisely why S3 locked ERA5 over GFS. Long lead time — **start outreach in parallel with the
build, not after it.**

**Depends on / blocked by:** External data partner. **Blocks:** TODO-4, and the credibility of
Phase 1.4.3.

---

## 3. Containerization and deployment target

**What:** No deployment target, no containerization, no story for how a second person gets the
system running.

**Why:** Two runtimes (Python + Node), a scientific stack with compiled geospatial dependencies,
and a multi-gigabyte staged dataset is a genuinely hard onboarding. Without this, the app runs on
exactly one laptop and every demo depends on that laptop working.

**Pros:** A live URL is worth a lot in investor conversations, and removes single-machine risk.

**Cons:** Infrastructure effort spent before knowing whether the router produces a result worth
deploying.

**Context:** Minimum viable version is a `docker-compose` bringing up API + frontend, plus a
deployment target decision. **Note the split:** the CI job (pytest + Playwright) and the cached
Parquet weather table were pulled *into* Phase 1 as task T12 — the property tests and
brute-force oracle only pay off if something runs them automatically, and a cached weather table
turns a multi-hour Copernicus queue into a fast setup step for everyone after the first person.
Only containerization and the deploy target are deferred here.

**Depends on / blocked by:** Nothing technical. Deploy target undecided.

---

## 4. Benchmark against commercial weather routing

**What:** The three-way baseline decomposition (decision A4) compares the optimizer against its
own unoptimized configurations. It never compares against what operators use today.

**Why:** Commercial weather routing is an established category — StormGeo, WNI, DTN. Large
operators already buy it. The question a buyer asks is not "do you beat a naive route," it is
"do you beat what I already pay for." Internal baselines cannot answer that, and the three-way
decomposition may produce a strong number against a straw man.

**Pros:** Determines whether the savings percentage the dashboard is built around is the right
metric at all. Better to learn this before the UI hardens around it.

**Cons:** Not actionable until historical voyage data exists.

**Context:** Cheapest approach is to route historical voyages where the actual sailed track is
known from AIS, then compare the recommendation against what the ship actually did under
presumably-routed conditions. Overlaps heavily with TODO-2 — solving that largely solves this.
This is a positioning and evidence question, not an engineering blocker.

**Depends on / blocked by:** TODO-2 (historical voyage data).

---

## Flagged during review, not scoped

- **Shallow-draft / under-keel clearance.** `implementation_plan_1.md:69` makes shallow cells
  impassable for deep-draft vessels, but the plan never names a bathymetry source. Would need
  GEBCO or similar. Currently there is no way to compute the `shallow` flag the routing
  constraint depends on.
