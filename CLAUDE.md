# Project checklist — Bengaluru Urban Intelligence Platform

Internal working checklist for Claude + Mahesh (and collaborators). Tracked in git so any of us can pick up the thread with our own Claude session.
See README.md for full scope, scoring formulas, and design direction.

## Phase 1 — Foundation
- [x] Download grievance CSVs (2020–2025, OpenCity) — `data/raw/`
- [x] Download ward boundary GeoJSON (198 wards, DataMeet) — `data/boundaries/198wards.geojson`
- [x] Restructure repo into `data/`, `notebooks/`, `backend/`, `frontend/` layout (see README § Project structure)
- [x] Set up Git LFS for large CSVs (`data/raw/*.csv` in `.gitattributes`)
- [ ] Clean and merge grievance CSVs into one dataset
- [ ] Pull schools, hospitals, parks, bus stops from OpenStreetMap (Overpass API)
- [ ] Pull metro station locations (Namma Metro / OSM)
- [ ] Get 2011 census population data merged to ward boundaries
- [ ] Build base Leaflet map with ward outlines, hover, click
- [ ] Set up backend project skeleton and data-loading endpoints

## Phase 2 — Accessibility module
- [ ] Calculate Accessibility Scores per ward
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
- Backend framework still TBD: Flask vs FastAPI.
- 243-ward (2022 delimitation) GeoJSON was pulled during Phase 1 exploration but dropped on purpose — grievance/census data only aligns with the 198-ward structure, so it wasn't needed. Revisit only if/when migrating to the GBA 369-ward system.
- Git LFS wasn't installed on all dev machines initially — if a fresh clone shows CSVs as tiny pointer-text files instead of real data, run `git lfs install` then `git lfs pull`.
