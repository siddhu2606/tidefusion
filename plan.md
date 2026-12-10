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

