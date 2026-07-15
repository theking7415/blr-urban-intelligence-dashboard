# Project checklist — Bengaluru Urban Intelligence Platform

Internal working checklist for Aarav + Mahesh. Tracked in git so any of us can pick up the thread with our own Claude session.
See README.md for full scope, scoring formulas, and design direction.

**If you're a Claude session reading this: whenever you finish a checklist item, check it off (and update Notes / open questions if relevant) in this same commit or the next one — don't leave it for someone else to notice.**

## Phase 1 — Foundation
- [x] Download grievance CSVs (2020–2025, OpenCity) — `data/raw/`
- [x] Download ward boundary GeoJSON (198 wards, DataMeet) — `data/boundaries/198wards.geojson`
- [x] Restructure repo into `data/`, `notebooks/`, `backend/`, `frontend/` layout (see README § Project structure)
- [x] Set up Git LFS for large CSVs (`data/raw/*.csv`, `data/processed/*.csv`, `data/processed/*.parquet` in `.gitattributes`)
- [x] Set up project virtualenv (`.venv/`, gitignored) + `requirements.txt` (pandas, pyarrow)
- [x] Clean and merge grievance CSVs into one dataset — `scripts/merge_grievance_data.py` → `data/processed/grievances_merged.csv` + `.parquet` (766,646 rows, 2020–2025)
- [x] Pull schools, hospitals, parks, bus stops from OpenStreetMap (Overpass API) — `scripts/fetch_osm_amenities.py` → `data/raw/osm/{schools,hospitals,parks,bus_stops}.geojson` (1732 / 1136 / 1977 / 3667 features)
- [x] Pull metro station locations (Namma Metro / OSM) — same script → `data/raw/osm/metro_stations.geojson` (91 features, includes some proposed/under-construction stations tagged as such)
- [x] Get 2011 census population data merged to ward boundaries — already present in `data/boundaries/198wards.geojson` (`POP_TOTAL`, `POP_M`, `POP_F`, `POP_SC`, `POP_ST` per ward, all 198 populated, citywide total 5,840,155); no extra merge step was needed, this was done upstream by DataMeet
- [x] Build base Leaflet map with ward outlines, hover, click — `frontend/map.html` + `frontend/css/map.css` + `frontend/js/map.js`. Loads all 198 wards from `/api/wards`, hover highlight, click zooms + opens a ward detail panel (population, area, reservation). Verified in a real headless-Chromium render (Playwright, installed ad hoc — not a project dependency) at desktop and 375px widths, zero console errors. Panel goes full-width below 480px.
- [x] Set up backend project skeleton and data-loading endpoints — FastAPI app in `backend/app.py` + `backend/data.py`, endpoints: `/api/health`, `/api/wards`, `/api/wards/{ward_no}`, `/api/amenities`, `/api/amenities/{category}`, `/api/grievances/summary`. Smoke-tested locally, all returning expected data. Run with `.venv/bin/uvicorn backend.app:app --reload` from repo root.

## Phase 2 — Accessibility module
- [x] Calculate Accessibility Scores per ward — `scripts/compute_accessibility.py` → `data/processed/accessibility_scores.csv` (198 wards). Served via `/api/accessibility` (all wards, for map colouring) and `/api/accessibility/{ward_no}` (full per-category breakdown), read-side logic in `backend/scoring.py`. See methodology note below.
- [ ] Add score-based ward colouring to map (toggle layer)
- [ ] Build ward deep-dive page (`/ward/[id]`) with score breakdown
- [ ] Build compare-two-wards page (`/compare`)

## Phase 3 — Governance module
- [ ] Calculate Governance Scores per ward (resolution rate 40% / volume 30% / trend 30%)
- [ ] Add governance layer toggle to map
- [ ] Build department rankings page (`/departments`)
- [ ] Build anomaly detection + anomalies page (`/anomalies`)
- [ ] Calculate Livability Score (avg of Accessibility + Governance), make it map default

## Phase 4 — AI Assistant
- [ ] Wire up Claude API on backend
- [ ] Design prompt structure grounded in ward metrics
- [ ] Build chat interface (`/assistant`)
- [ ] Test against sample questions from README

## Phase 5 — Foresight
- [ ] Build risk model (population growth + current service levels)
- [ ] Add risk overlay to map
- [ ] Write "what this means" explanations per flag

## Phase 6 — Recommendation Engine
- [ ] Build placement optimisation logic per facility type (on Accessibility data, not Livability)
- [ ] Build facility budget selector UI
- [ ] Show recommended placements with per-placement rationale

## Phase 7 — Polish and launch
- [ ] Design pass across all pages
- [ ] `/methodology` page with formulas, provenance, limitations
- [ ] Mobile responsiveness (down to 400px)
- [ ] Deploy frontend (Vercel) + backend (Render/Railway)
- [ ] Record demo walkthrough

## Notes / open questions
- Repo renamed on GitHub by Mahesh (2026-07-15); local `origin` remote URL not yet updated to match (GitHub redirect covers it for now).
- Backend framework: FastAPI (decided 2026-07-15) — chosen over Flask for built-in request/response validation, auto-generated OpenAPI docs (useful with two people building against the same API), and native async support for the Claude API calls and longer-running scoring/recommendation work coming in later phases.
- 243-ward (2022 delimitation) GeoJSON was pulled during Phase 1 exploration but dropped on purpose — grievance/census data only aligns with the 198-ward structure, so it wasn't needed. Revisit only if/when migrating to the GBA 369-ward system.
- Git LFS wasn't installed on all dev machines initially — if a fresh clone shows CSVs as tiny pointer-text files instead of real data, run `git lfs install` then `git lfs pull`.
- Ward name matching: `scripts/build_ward_mapping.py` fuzzy-matches CSV `Ward Name` values to the geojson `WARD_NAME` field, output reviewed by Mahesh in `data/processed/ward_name_mapping.csv`. 2 wards (`Someshwara`, `Subedarapalya`) appear in every year's data but have no plausible match in the 198-ward boundary file — kept in the merged dataset with `ward_name_matched` blank (excluded from ward-level scoring, counted in citywide/department totals). `NON Ward` (2025-only artifact) is dropped entirely.
- Project venv: run `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt` to set up locally (needs `python3.12-venv` installed via apt first, e.g. `sudo apt install python3.12-venv`). Use `.venv/bin/python` to run scripts so pyarrow etc. are available.
- `frontend/js/map.js` hardcodes `API_BASE = "http://127.0.0.1:8000"` — to view the map locally, run the backend (`.venv/bin/uvicorn backend.app:app --reload`) and serve `frontend/` with any static server (e.g. `python3 -m http.server 8080` from inside `frontend/`), then open `map.html`. Revisit the hardcoded API_BASE before deploy.
- Accessibility scoring methodology (`scripts/compute_accessibility.py`, decided 2026-07-15): four README categories (Schools, Hospitals, Parks, Transport=bus+metro), each scored 0–100 then combined at **equal 25% weights** (neutral default, easy to tune in `CATEGORY_WEIGHTS`); Transport is a bus 0.65 / metro 0.35 blend (bus = citywide coverage, metro = sparse but high-value, so it counts without drowning or dominating). Facilities are counted **inside each ward plus within a catchment buffer of its border** (schools/parks 800m, bus 500m, metro 1.5km, hospitals 2km), buffer-ring facilities at **0.5 weight** — this edge-correction stops small/border wards being unfairly penalised for facilities just across a line. Counts are normalised **per 10,000 residents** (2011 census pop, all wards 19k–37k, no zeros) and scaled to 0–100 against the **95th-percentile** rate (robust to a few low-pop wards posting extreme per-capita rates; a genuinely unserved ward floors at 0). All intermediate values (within/nearby counts, per-10k rates, sub-scores) are in the output CSV — nothing hidden behind the headline. Distances computed in UTM 43N (EPSG:32643) for true metres. Sanity check: best-served = HSR Layout / Bellandur / Hudi (tech corridors), least = Hegganahalli / Rajagopal Nagar (periphery). Adds `numpy`, `shapely`, `pyproj` to requirements; script is a ~10-min one-time batch (buffering detailed MultiPolygons), backend only reads the CSV so it needs none of those libs at request time. Ward `AREA_SQ_KM` in the boundary file has at least one garbage value (34535 sq km) — not used here since we normalise by population, but watch out if area is ever used.
- `scripts/fetch_osm_amenities.py` hits the public Overpass API (`overpass-api.de`) and needs a `User-Agent` header or it 406s; it also rate-limits (429) under load, so the script retries with backoff and skips any category whose output file already exists — delete the relevant `data/raw/osm/*.geojson` file to force a refresh. This is a point-in-time pull (run 2026-07-15), not a live sync — OSM data changes continuously, so re-run before anything launch-critical depends on freshness.
- Considered (2026-07-15) swapping Accessibility's population denominator from raw 2011 census to a growth-adjusted estimate — decided **not to**, for now. A uniform citywide growth factor applied to every ward cancels out in the per-10k math (all rates shrink by the same %, so rankings and final scores are unchanged) — it would be work for zero effect. Only a *ward-differential* growth estimate (fast-growing wards like Bellandur/HSR getting a bigger bump than stagnant core wards) would actually change fairness, and that requires real demographic modelling (2001→2011 decadal rates, satellite/OSM building growth, etc.) that doesn't exist in this repo yet. That work is already scoped as part of Phase 5 (Foresight needs population growth trends for its own risk model) — revisit whether Accessibility should consume the same ward-level growth estimate once Foresight builds one, rather than duplicating the effort now.
