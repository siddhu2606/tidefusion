# TideFusion – handoff (state as of 2026-12-10)

Repo root = this folder. Python: `.\.venv\Scripts\python.exe` (Python 3.12; the
`.venv` is NOT in the zip, recreate it: see step A).

## Where we are

| Task | Status |
|---|---|
| 0. Packaging + requirements + baseline tests | DONE. 164 passed, 1 skipped (~3.4 min). Committed. |
| 1. Jan+Feb 2024 weather window | BLOCKED on CDS credentials. Script ready: `scripts/fetch_janfeb_weather.py` (not yet run). |
| 2. Fuel model (Admiralty + Kwon) | BLOCKED on a source for C_U and C_Form. C_beta is verified. Nothing written. |
| 3-9 | Not started. They depend on 1 and 2. |

Git: local repo, branch `main`, 2 commits. No remote yet. No Claude attribution
on commits (your saved preference).

## What YOU need to do (about 20 minutes total)

### A. Recreate the venv (2 min)
```powershell
cd <repo folder>
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install pypdf
```

### B. CDS credentials for the ERA5 download (5-10 min, free)
1. Register at https://cds.climate.copernicus.eu and verify your email.
2. Open https://cds.climate.copernicus.eu/datasets/reanalysis-era5-single-levels?tab=download
   and accept the licence at the bottom. An existing account still needs this.
3. Copy the Personal Access Token from your profile page.
4. Create `C:\Users\<you>\.cdsapirc` with exactly two lines:
   ```
   url: https://cds.climate.copernicus.eu/api
   key: <your-personal-access-token>
   ```
   (Do not paste the token into chat. Writing the file yourself is enough.)
5. Optional, to start the download yourself (may queue for hours):
   ```powershell
   .\.venv\Scripts\python.exe scripts\fetch_janfeb_weather.py
   ```
   Done when it prints 6-hour steps, >= 45 days, and writes
   `data/corridor_janfeb.nc` and a rebuilt `data/grid/weather_table.parquet`
   (the old one is kept as `weather_table_seasonal.parquet`).

### C. A source for the Kwon coefficients C_U and C_Form
The thesis PDF named in the original brief is NOT in `research_docs/`. The six
papers there do not tabulate these coefficients. Lang and Mao (2021) Table 5
(PDF page 11 of 17) confirms C_beta only, and says to see Kwon (2008) for the
rest. Notation map: Lang&Mao C_f = Kwon C_Form (ship type, displacement);
Lang&Mao C_alpha = Kwon C_U (block coefficient, Froude number, loading).

Provide ONE of these (put the file in `research_docs/` and note the filename):
- the thesis PDF, or
- Kwon (2008), "Speed loss due to added resistance in wind and waves",
  The Naval Architect, March 2008, or
- any other paper that tabulates Kwon's C_U and C_Form with page numbers.

Do NOT let anyone fill these from memory. The brief forbids invented coefficients.

### D. Hosting (answer to "can we host on GitHub?")
GitHub Pages serves static files only. It can host the built dashboard but not
the API (FastAPI + solver), so most features would not work there. Plan:
- API: Render (a Python web service). You used the free Render tier for NIRODH.
  Caveat: free tier has 512 MB RAM and sleeps when idle. The DP's peak memory is
  reported at Task 3; if it exceeds ~400 MB use a paid instance or a coarser grid.
  `data/` is git-ignored (large binaries), so the deploy needs the grid and
  weather files built or fetched at build time, or kept in a Release/LFS.
- Dashboard: Render static site or Vercel, pointing at the API URL.
- Mobile: the app only needs the API base URL in Settings. With a Render URL the
  phone works from anywhere and the Windows firewall / LAN IP step is not needed.
Decide this before Task 5 so CORS and the API base URL are set correctly.

## Prompt to paste into a new session

Open the repo folder in Claude Code and paste everything between the lines.

------------------------------------------------------------------------
You are completing TideFusion, a maritime weather-routing product, in this
repository. Read HANDOFF.md first, then CLAUDE.md, TODOS.md, docs/README.md,
docs/modules/*, docs/adr/*, and the code under maritime/ and tests/.
CLAUDE.md "Ground Truth Constraints" stays binding. If anything below conflicts
with it, stop and tell me. Work autonomously. Windows + PowerShell; use
.\.venv\Scripts\python.exe. No Claude co-author lines in commits.

HOW TO WORK
- Per task: short plan and test plan, implement, run tests and show output,
  commit, continue.
- Stop and ask only if: a locked decision is wrong, a coefficient has no source,
  a download needs credentials I have not set up, or you would have to fake data.
- Never invent coefficients, results or savings figures. Never mark a task done
  with a stub or a skipped core test.
- Docs process: one MOD document per new module with a verification record and
  one mutation check.
- Do NOT build AIS, risk zones, news ingestion, port congestion or any
  risk-to-congestion engine.

STATE (verify before relying on it)
- Done: units.py, weather ingestion, H3 grid (Suez, Gibraltar), packaging fix.
  Tests: 164 passed, 1 skipped (the skipped one is the Kwon ordering test).
- Task 1 script exists (scripts/fetch_janfeb_weather.py). I have now set up CDS
  credentials: run it. Tell me while it runs (it may queue). Done when times are
  continuous and span >= 45 days.
- Singapore (1.264, 103.84) -> Rotterdam (51.95, 4.14): shortest grid path about
  8991 nm vs about 8300 nm expected. Measure and report the grid zig-zag error.
  No correction factor.
- Test the real land/ocean behaviour of both ports at resolution 4 (Rotterdam
  looks like land, Singapore like ocean); CLAUDE.md says both are land.
- data/corridor_seasonal.nc has only 4 separate days; cannot cover 27+ days.

TASKS, IN ORDER (continue from 1)
1. Weather window: run the script; verify continuity and >= 45 days.
2. Fuel model [A3]: Admiralty + Kwon (2008), speed loss % = C_beta*C_U*C_Form.
   C_beta is already verified against Lang & Mao (2021) Table 5; 2*C_beta:
   head (0-30) 2; bow (30-60) 1.7-0.03(BN-4)^2; beam (60-150) 0.9-0.06(BN-6)^2;
   following (150-180) 0.4-0.03(BN-8)^2. Transcribe C_U and C_Form from the
   source I put in research_docs/ (filename: ____) and cite the page. Define
   behaviour outside valid Beaufort, Froude and block-coefficient ranges. One
   documented preset per vessel type (Cb, length, displaced volume), shown to me
   as assumptions. Close the skipped Kwon ordering test. Done when hand-computed
   head, beam and following cases pass.
3. DP solver [A1, A2]: state (cell, time_bucket, speed_on_last_leg). Before
   coding state bucket size, rounding error per edge (< 2 h at 14 kn), peak
   memory, expected run time. Done when: matches brute force on a small grid,
   handles pentagons, returns earliest arrival for an infeasible RTA, and
   finishes the real corridor in a time you report.
4. Three-way baseline [A4], all from the same solver. Done when calm weather
   gives about zero routing saving, a synthetic storm gives a detour, and
   reversing wave direction fails a test.
5. FastAPI [C2], app in maritime/api/main.py: POST /api/v1/route/optimize,
   GET /api/v1/ports, /vessels, /health. Typed errors RTA_INFEASIBLE,
   PORT_NOT_NAVIGABLE, WEATHER_WINDOW_EXCEEDED. Responses include all three
   routes, the (2) vs (3) saving, ETA, assumptions, weather dates. Long solves
   must not block the server. CORS for the deployed dashboard origin.
6. Weather map endpoint [P1]: native lat-lon grid, zoom-based stride, no H3.
7. Web dashboard in web/: Next.js, Leaflet, vanilla CSS, dark theme. Voyage
   form, three routes, weather overlay with time slider, headline saving labelled
   relative, full breakdown, fuel timeline, one clear screen per error code,
   loading state. Label "historical weather, not for navigation".
8. Mobile app in mobile/: Expo (React Native, TypeScript), current stable SDK
   (check official Expo docs). Add it to CLAUDE.md as a Phase 1 addition.
   Screens: voyage form, route map (Leaflet in react-native-webview, no key),
   results, settings with API base URL, last result saved offline. Same error
   codes and numbers as the dashboard. Must run in Expo Go on a physical phone.
9. Final check: all Python tests, dashboard build, mobile type check, one
   end-to-end Singapore to Rotterdam request, Playwright dashboard screenshots,
   README.md with exact PowerShell run commands (uvicorn --host 0.0.0.0, Windows
   firewall step, phone to laptop LAN IP, or the hosted URL), RESULTS.md with
   real measured numbers, limitations, anything unfinished.

Start by running the tests, then Task 1.
------------------------------------------------------------------------
