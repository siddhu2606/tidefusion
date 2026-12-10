# Phase 1 Spec: Route & Weather Optimization

## Overall Product Phasing (for context)

| Phase | Module | Status |
|-------|--------|--------|
| 1 | **Route & Weather Optimization** | **Current Focus** |
| 2 | Vessel Tracking / AIS / Risk Intelligence | Planned |
| 3 | Port & Terminal Operations | Planned |
| 4 | Inland Waterways | Planned |
| 5 | Geopolitical / Security Risk Intelligence | Planned |
| 6 | Predictive Maintenance | Planned |
| 7 | Collision Avoidance / Autonomous Navigation | Planned |
| 8 | Port Congestion & Throughput Forecasting | Planned |

---

## Tech Stack (Locked)

| Layer | Choice | Rationale |
|-------|--------|-----------|
| Frontend | **Next.js (React)** | Complex stateful dashboard, SSR for SEO |
| Mapping | **Leaflet** | Free, sufficient for single-route + weather overlay at this stage. Upgrade trigger: vector-tile performance at scale or investor-demo polish → Mapbox GL JS |
| Styling | **Vanilla CSS** | Maximum control for premium dark-mode aesthetic |
| Backend / AI | **Python (FastAPI)** | Direct access to scientific computing stack (NumPy, SciPy, H3, xarray) |
| Database | **PostgreSQL + PostGIS** | Spatial queries on route geometries, grid cells, coastline polygons |
| Spatial Grid | **H3 (Uber hexagonal)** | Uniform cell size at all latitudes, well-documented Python library, used in recent maritime routing literature |

---

## Phase 1.1: Data Engineering & Infrastructure

**Goal:** A local, queryable dataset of weather conditions over an ocean grid that the routing algorithm can consume.

### 1.1.1 Database Setup
- Initialize PostgreSQL with PostGIS.
- Define schemas for: H3 grid cells with weather attributes, coastline/land polygons (from Natural Earth or OpenStreetMap), route geometries (output).

### 1.1.2 Static Weather Dataset
- Download a single multi-day snapshot of GFS or Copernicus ERA5 data (wind speed, wind direction, significant wave height, ocean currents) covering at least one major shipping corridor (e.g., Singapore → Rotterdam).
- Store as NetCDF/GRIB locally; build a Python ingestion script that maps forecast values onto H3 cells at the appropriate resolution (res 3–4 for open ocean ≈ 12–60 km cell edges).
- Expose via a clean internal interface (`get_weather(h3_cell, timestamp) → WeatherState`) so swapping in a live API later is a data-source change, not an architecture change.

> [!NOTE]
> Live Copernicus/ECMWF integration is deferred. The ingestion interface is designed so the swap is trivial once routing logic is proven.

### 1.1.3 Land/Coastline Masking
- Load coastline polygons into PostGIS.
- Pre-compute a set of H3 cells flagged as `land` or `shallow` so the routing algorithm never considers them as traversable.

---

## Phase 1.2: Routing Algorithm (Python / FastAPI)

**Goal:** Given an origin, destination, vessel parameters, and a departure time, return an optimized route that minimizes fuel cost while respecting weather and land constraints.

### 1.2.1 Fuel/Resistance Model (Formula-Based)
- Implement a published ship resistance formula — **Holtrop-Mennen method** or the simpler **Admiralty Coefficient method** — as the cost function.
- Inputs: vessel speed, displacement/deadweight, hull form coefficients, added resistance from wind and waves (using the static weather data).
- Output: fuel consumption rate (tonnes/hour) for a given speed and weather state.
- This is the ground truth for Phase 1. It must work end-to-end before any ML surrogate is attempted.

> [!IMPORTANT]
> The ANN surrogate model is deferred to Phase 1.5. We need a working formula-based fuel model first to (a) generate training data for the ANN and (b) validate the ANN's predictions against.

### 1.2.2 Route Optimization — Time-Variant A*
- Build a graph over the H3 ocean grid. Each cell is a node; edges connect to the 6 hex neighbors.
- Edge cost = fuel consumed traversing that cell at the forecast weather conditions for the estimated arrival time at that cell (this is what makes it "time-variant" — weather changes as the ship progresses).
- Constraints: land cells are impassable, shallow cells are impassable for deep-draft vessels.
- Output: an ordered list of H3 cells (the route), total fuel estimate, and total time estimate.

> [!NOTE]
> Deep Reinforcement Learning (DDPG/DDQN) is explicitly deferred to Phase 2+. A* with a good cost function is debuggable, demoable, and deliverable in days. DRL requires a training environment, reward shaping, and convergence debugging — weeks of work with convergence risk. It becomes viable once we have real usage data to train against.

### 1.2.3 API Layer (FastAPI)
- `POST /api/v1/route/optimize` — accepts origin (lat/lng), destination (lat/lng), vessel parameters (type, deadweight, speed range), departure time. Returns the optimized route geometry, fuel estimate, ETA, and comparison against the great-circle baseline.
- `GET /api/v1/weather/grid?bbox=...&time=...` — returns weather data for a bounding box to render overlays on the frontend map.

---

## Phase 1.3: Frontend Web Application (Next.js + Leaflet)

**Goal:** A premium, dark-mode dashboard where fleet operators can plan voyages and visualize the AI's recommended route against weather conditions.

### 1.3.1 Core Design System
- Dark-mode palette, glassmorphism panels, smooth micro-animations on transitions and interactions.
- Typography from Google Fonts (Inter or Outfit).
- Responsive layout optimized for wide-screen command-center monitors.

### 1.3.2 Interactive Map (Leaflet)
- Central full-bleed map with dark tile layer (e.g., CartoDB Dark Matter).
- **Weather overlay layer**: wind barbs or particle animation (leaflet-velocity plugin), wave height heatmap.
- **Route display**: animated polyline showing the AI-optimized route (highlighted) vs. the great-circle baseline (dashed).
- Click-on-cell to inspect weather conditions at that point and time.

### 1.3.3 Voyage Planning Panel
- Sidebar/modal for operators to input:
  - Origin port (autocomplete from a port database)
  - Destination port
  - Vessel parameters (type dropdown, deadweight tonnage, speed range)
  - Departure date/time
- "Optimize Route" button triggers the API call.

### 1.3.4 Results Dashboard
- Side-by-side comparison card: Optimized Route vs. Great-Circle Baseline.
- Metrics displayed: total fuel (tonnes), voyage duration (hours), fuel savings (%), cost savings (USD at configurable fuel price).
- Timeline chart: fuel burn rate over the voyage duration, overlaid with weather severity along the route.

---

## Phase 1.4: Validation & Benchmarking

**Goal:** Prove the optimized route is measurably better than the baseline, with evidence — not just "the algorithm says so."

### 1.4.1 Sanity-Check Suite
- Define 3–5 standard shipping corridors (e.g., Singapore → Rotterdam, Shanghai → Los Angeles, Houston → Amsterdam).
- For each corridor, run the optimizer against multiple weather snapshots (calm seas, monsoon season, North Atlantic winter).
- Verify:
  - Route never crosses land or shallow zones.
  - Route detours around severe weather (wave height > threshold).
  - Fuel estimate is lower than great-circle baseline in adverse weather conditions.
  - Fuel estimate ≈ great-circle in calm weather (no unnecessary detours).

### 1.4.2 Historical Back-Testing (If Data Available)
- If we can obtain real historical voyage data (fuel logs, actual routes taken), compare our optimizer's recommendations against actual performance.
- This is stretch — depends on data availability — but would be the strongest evidence for investor demos.

### 1.4.3 Dashboard Evidence
- Surface the validation results directly in the frontend: a "Savings Evidence" section showing back-tested corridor comparisons, so the fuel-savings numbers on the dashboard have backing data behind them.

---

## Delivery Sequence

```mermaid
gantt
    title Phase 1 — Route & Weather Optimization
    dateFormat  YYYY-MM-DD
    axisFormat  %b %d

    section 1.1 Data Engineering
    DB + PostGIS setup              :d1, 2026-08-04, 2d
    Static weather ingestion + H3   :d2, after d1, 4d
    Land/coastline masking          :d3, after d1, 2d

    section 1.2 Algorithm
    Fuel model (Holtrop-Mennen)     :a1, after d2, 3d
    Time-Variant A* on H3 grid     :a2, after a1, 5d
    FastAPI endpoints               :a3, after a2, 2d

    section 1.3 Frontend
    Design system + layout          :f1, 2026-08-04, 3d
    Leaflet map + weather overlay   :f2, after f1, 4d
    Voyage planning UI              :f3, after a3, 3d
    Results dashboard               :f4, after f3, 3d

    section 1.4 Validation
    Sanity-check suite              :v1, after a3, 3d
    Dashboard evidence integration  :v2, after f4, 2d
```

> [!TIP]
> Frontend design work (1.3.1, 1.3.2) runs in parallel with backend data/algorithm work (1.1, 1.2). They converge at Phase 1.3.3 when the API is ready to connect.

---

## Phase 1.5: Future Upgrades (Deferred, Not in Current Scope)

| Upgrade | Trigger to Begin |
|---------|-----------------|
| ANN surrogate fuel model | Formula-based model is validated and generating training data |
| Live Copernicus/ECMWF weather API | Routing logic proven on static data |
| Mapbox GL JS | Need vector-tile performance at scale or investor-demo polish |
| DRL (DDPG) routing | Have real voyage data to train against; A* limitations identified |
| AIS traffic layer | Phase 2 begins |
