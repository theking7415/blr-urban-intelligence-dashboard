# BLR Lens

A decision-support website that measures how well Bengaluru's neighbourhoods are served — by schools, hospitals, transport, parks, and civic services — and recommends where the city should invest next.

## Live site: https://theking7415.github.io/blr-lens/ (local testing: http://127.0.0.1:8080/map.html)

---

## What this is

Bengaluru has thousands of open datasets and no easy way to make sense of them together. This platform brings four things into one place:

**Service and responsiveness.** How well is this ward served by schools, hospitals, parks and transport, and how responsive is the city to its residents' complaints? Two separate scores, never blended into one.
**Foresight.** Which wards are on track to become underserved?
**Recommendation.** If the city can build five new schools and two hospitals, where should they go?
**Understanding.** An AI assistant that explains any score using the real evidence behind it.

The site is built for urban planners, journalists, researchers, NGOs, and any citizen who wants to understand their city with evidence rather than anecdote.

> **A note on Bengaluru's ward system.** This project uses the pre-September 2025 BBMP 198-ward structure, which matches the underlying grievance and demographic data. Bengaluru was restructured into the Greater Bengaluru Authority (GBA) with 369 wards across five corporations in late 2025. Migrating to the new structure is a natural next step once corresponding open data becomes available.

---

## The four modules

### 1. Accessibility and Responsiveness
Every ward gets two independent scores out of 100. They are deliberately **not** averaged into one headline number: two wards could land on the same blend for opposite reasons, so a single "livability" figure hid more than it showed (an earlier Livability Score was removed in November 2026 for that reason).

- **Accessibility Score** — how easy it is to reach schools, public hospitals, private hospitals, public transport, and parks, normalised by population so large wards don't win by default. Public and private hospitals are separate categories, because who can use a hospital depends on whether they can pay
- **Responsiveness Score** (called the Governance Score until November 2026) — how responsive the city is to residents' complaints, based on five years of public grievance data (2020–2025): complaint backlogs, complaint volume and trend over time, plus department rankings

The map opens on Accessibility, with every score one click away. Click any ward to see the full breakdown.

### 2. Foresight
A model that flags which wards are most likely to fall behind on infrastructure over the next few years, based on population growth trends and current service levels. Presented as a risk indicator, not a prediction.

### 3. Recommendation Engine
The signature feature. Tell the platform how much you have to spend — *"five schools, two health centres, three parks, one metro station"* — and it suggests where to place them so the most people end up within walking distance of one. Results are shown on the map with the reasoning behind each choice, plus an impact report on what the plan achieves and what reaching nearly everyone would take. This runs on the Accessibility Score's underlying facility and population data — see Scoring methodology below.

### 4. AI Assistant
A chat interface that explains any ward's scores in plain language, grounded in the platform's real computed metrics rather than guesses.

---

## Website structure

Everything is organised around one interactive map with layered information. The whole experience should feel like using a tool, not reading a report.

| Page | Purpose |
|---|---|
| `/` | Homepage — a single evocative hook, then a clear entry into each module |
| `/map` | The main map. Opens on Accessibility by default, with toggles for Responsiveness, Foresight, and Recommendation views |
| `/ward/[id]` | Deep-dive on a single ward — all four modules for that ward on one page |
| `/compare` | Side-by-side comparison of any two wards |
| `/departments` | Department performance rankings from grievance data |
| `/anomalies` | Currently flagged responsiveness anomalies |
| `/assistant` | Natural language Q&A grounded in real ward metrics |
| `/methodology` | Data sources, scoring formulas, and known limitations |

---

## Design direction

The platform is going to be looked at, not just used — so the visual identity matters. A few principles guiding the design:

**One map, many views.** The map is the hero. Everything else supports it. Users spend most of their time on `/map`, so it needs to feel spacious, responsive, and legible.

**Restrained palette, high signal.** Neutral background, muted UI chrome, and one accent colour used for emphasis. When ward colours carry actual meaning (a responsiveness score, an accessibility rank), they need room to speak — that means no visual noise around them.

**Typography does the heavy lifting.** A characterful display face for headlines and ward names paired with a clean, technical sans-serif for data and body text. Numbers should feel confident, not decorative.

**Show the evidence, not just the score.** Every score has a "why" — a small breakdown, a data provenance tag, a link to methodology. Users should never feel like they're being asked to trust a black box.

**Motion where it earns its place.** Map interactions (hover, click, layer transitions) get thoughtful micro-animations. Nothing else does. Reduced motion is respected throughout.

**Mobile matters.** Journalists and citizens will open this on a phone. The map, the ward deep-dive, and the assistant all need to work well below 400px.

---

## Data sources

| Dataset | Source | Coverage | Used for |
|---|---|---|---|
| BBMP Grievance Data | [OpenCity](https://data.opencity.in/dataset/bbmp-grievances-data) | 2020 – June 2025 | Responsiveness module |
| Ward Boundaries (GeoJSON) | [DataMeet Municipal Spatial Data](http://projects.datameet.org/Municipal_Spatial_Data/bangalore/) | 198 wards | All map rendering |
| Schools | [KGIS school locations via OpenCity](https://data.opencity.in/dataset/bengaluru-schools) (official) | 6,515 schools, Bengaluru Urban district | Accessibility module |
| Hospitals | OpenStreetMap via Overpass API | Bengaluru citywide | Accessibility module |
| Parks | OpenStreetMap park polygons (public only, water bodies removed) | Bengaluru citywide | Accessibility module (scored by area) |
| Bus service | [BMTC GTFS](https://github.com/Vonter/bmtc-gtfs) (unofficial, scraped from the Namma BMTC app) | ~9,900 stops with weekday departures | Accessibility module (scored by departures) |
| Metro station locations | Namma Metro / OpenStreetMap | All operational stations | Accessibility module |
| Ward-level population | 2011 Census, via [BBMP Ward-wise Public Goods (OpenCity)](https://data.opencity.in/dataset/bbmp-ward-wise-public-goods-data) | 198 wards | Score normalisation, Foresight module |
| Population within wards | Residential building volume, [GHS-BUILT-V R2023A](https://human-settlement.emergency.copernicus.eu/ghs_buV2023.php) (JRC), 100 m, 2010/2015 blended to 2011 | Tile R8_C26 (all of BBMP) | Where people live inside each ward (ward totals stay the census figure) |

`scripts/fetch_external_data.py` downloads and prepares the official, GTFS, park-area and gridded-population data. Each source replaced an
earlier one only after testing better against independent official data; the evidence is in CLAUDE.md.

### Known limitations
- Grievance data ends June 2025 — roughly a year stale at launch
- No explicit resolution-time field, and "Closed" status is self-reported and unverifiable — so Responsiveness measures complaints left open (backlog), not whether closed ones were genuinely fixed
- Where people live *within* a ward comes from residential building volume (GHSL). Against ward census totals it
  allocates people between wards clearly better than area does, but its accuracy at the 200 m scale itself can't be
  checked against any official data. It assumes the same people per cubic metre of housing everywhere, so it likely
  undercounts dense informal settlements and overcounts spacious housing. GHSL only partly separates out factories and offices, so industrial estates and office parks still get some residents
- Population data is 2011 Census with forward-estimated growth (the next Indian Census results are not expected until 2027–28). The boundary file's own population field is the 2001 Census, so it is not used for scoring
- Private hospitals come from OpenStreetMap, which is incomplete, and no official list covers them. OSM rarely records ownership, so a hospital is counted as public only if it is in the official KGIS health registry, tagged as government-run, or named as one (Government, ESI, BBMP, PHC, etc.); everything else is treated as private. A public hospital with an unusual name can land on the private side
- Bus frequency comes from an unofficial, community-built GTFS feed
- All modules use the old 198-ward BBMP structure, not the current GBA 369-ward system

---

## Scoring methodology

### Accessibility Score (0–100)
Per ward, per category (Schools, Public hospitals, Private hospitals, Transport, Parks), measured with **two-step floating catchment
area (2SFCA)**, the standard accessibility measure in health and urban geography:
1. Each facility's capacity is shared among everyone within reach of it, nearer people counting more
   (Gaussian distance decay up to a catchment radius: schools 2 km, hospitals (public and private) 5 km, parks 1 km,
   bus stops 800 m, metro 2 km).
2. Each place where people live adds up its share of every facility within reach. "Places" are a 200 m grid:
   each ward's 2011 Census total is spread over its cells in proportion to residential building volume
   (GHS-BUILT-V R2023A, JRC, 100 m, from satellite data), so lakes, parks and empty land get few or no residents.
   Only the pattern *within* each ward comes from GHSL; ward totals are always the census.

The result is "facilities per 10,000 residents, as seen from where people actually live". It captures both
crowding (many people sharing one facility) and reach (how far away it is), and ward boundaries don't act
as walls. Supply is 1 per school, hospital or metro station, weekday departures per bus stop, and hectares
per park. Each category is scaled 0–100 against the 95th-percentile ward. Transport = 65% bus + 35% metro,
and the overall score is 25% schools, 12.5% public hospitals, 12.5% private hospitals, 25% parks and 25% transport (healthcare keeps the 25% share it had before the split). Public hospitals = the official KGIS health registry (PHCs, UPHCs, CHCs) plus government hospitals in OpenStreetMap; private = every other OpenStreetMap hospital. The same model drives Foresight; the Recommendation Engine instead works to
walking-distance standards (below), because one more facility barely moves a crowding measure. Method and reasoning: `backend/access_model.py`.

### Responsiveness Score (0–100)
Per ward:

| Component | Weight | Description |
|---|---|---|
| Complaint Backlog | 40% | Share of complaints still open 90+ days after filing, compared with the citywide norm for the same complaint categories filed at the same time |
| Complaint Volume (normalised) | 30% | Complaints per 10,000 estimated residents |
| Trend Direction | 30% | Year-on-year change in complaint count, relative to the citywide change |

Resolution rate is deliberately **not** scored: about 97% of complaints in every ward are marked closed, closure
is self-reported by BBMP with boilerplate remarks, and there is no closure date, so a real fix can't be told
apart from a paper closure. A complaint still open long after filing wasn't even closed on paper, which is the
one failure this data shows for certain. Full reasoning and validation: `scripts/grievance_metrics.py`.

### Infrastructure Risk / Foresight (0–100, higher = worse)
Per ward. The only score here where a high number is bad.

Foresight exists because the Accessibility Score divides today's facilities by the **2011** census
population, and Bengaluru's peripheral wards were nearly empty in 2011 — so the wards growing fastest
currently post some of the best per-capita scores in the city (measured across all 198 wards, growth
pressure and the accessibility deficit are *negatively* correlated, r = −0.59). Rather than blend
"growth" and "current deficit" into a risk number, the model projects the population forward and
recomputes the score:

1. **Growth Pressure (0–100)** — density headroom (70%, inverse of 2011 population density, log-scaled)
   and peripherality (30%, ward centroid distance from the city centre). A structural proxy, since no
   ward-level population projection exists for Bengaluru.
2. **Population projection** — growth pressure mapped linearly onto 0–120% growth over a 2011→2035
   horizon. An explicitly documented *scenario*, not a forecast.
3. **Projected Accessibility Score** — the same 2SFCA model re-run with each ward's projected
   population, holding today's facilities and 0–100 caps fixed. Because facilities are shared across
   ward lines, growth in one ward also crowds the facilities its neighbours rely on.
4. **Infrastructure Risk** — 60% projected service shortfall (`100 − projected accessibility`) +
   40% service erosion (points of score lost to growth, P95-scaled).

Runs on facility and census data only — the Responsiveness Score is deliberately not an input, per the
note below. Each ward also carries plain-language **flags** (rapid growth, steep erosion, projected
shortfall, slips behind the city, and per-category gaps) with a "what this means" explanation quoting
the ward's own numbers and the citywide cutoff behind each one.

### Why there is no combined score
An earlier version averaged Accessibility and Responsiveness into a "Livability Score". It was removed in November 2026 as too simplistic: two wards could land on the same number for opposite reasons. The two scores are now always shown side by side, and neither feeds the other. The **Recommendation Engine** works from facility and population data, and **Foresight** from population growth and current infrastructure, neither of which uses grievance data, which is far more recent and volatile.

Full formulas and per-component breakdowns live on the `/methodology` page.

---

## The Recommendation Engine

This is the flagship feature and the thing that makes the platform more than a dashboard.

**Input.** The user specifies a budget in facilities: *e.g., 5 schools, 2 health centres, 3 parks, 1 metro station.*

**Objective: people newly within walking distance.** Each facility type has a standard:

| Facility | Standard | Where the standard comes from |
|---|---|---|
| Government primary schools | within 1 km | Official: Karnataka's Right to Education rules (2012) |
| Public health centres | within 2 km | Our judgement; India's urban health mission sets only a population norm (one per 50,000) |
| Public parks | within 500 m | Our judgement; WHO Europe suggests green space within 300 m |
| Bus stops with regular service (at least a typical stop's weekday buses) | within 500 m | Our judgement |
| Metro stations | within 1 km | Our judgement |

Schools and health centres are deliberately the *public* ones, from the state's own KGIS registries (1,357 government primary schools; 219 public health centres): what public money builds, and what a family that can't pay fees can use.

**Output.** A map marker at each recommended site, with one plain sentence: how many people it brings within the standard for the first time, how the ward stands on that standard today, and how far the nearest existing facility is. Sites are listed neediest ward first, meaning the ward with the largest share of residents outside the standard today (ties go to the ward with more people outside). Which sites get picked still depends only on how many people they reach. Once per plan, an **impact report**: for each type, how many people are outside the standard today, how many this plan reaches, and how many facilities it would take to reach 95% of them.

**Approach.** A maximal-covering model, solved greedily: each pick goes where it brings the most not-yet-covered people within the standard, so overlapping sites aren't double-counted. Sites are never placed on defence land or airports, or where almost nobody lives. Optionally, placements can be **weighted toward wards expected to grow**, using Foresight's scenario; people counts shown are always the 2011 Census. Distances are straight-line, since there is no road network data.

**Precomputed, so the server stays small.** The greedy order of picks doesn't depend on the budget, so `scripts/precompute_recommendations.py` works out each facility type's full sequence of sites offline (until everyone is covered) and saves it to `data/processed/recommendation_sequences.json`. The server answers any budget by taking the first *k* picks. The results are identical to computing them live, plans return in milliseconds, and the server needs no numpy and about 70 MB of memory instead of ~630 MB. The file records the settings and a hash of every input it was built from; the server refuses to start if either has changed, and names the script to rerun.

**Why not the Accessibility Score's crowding measure?** It was tried first. The typical resident can already reach about 131 schools within 2 km, so one new school changed access by about 4% wherever it went, which is true but tells a planner nothing. Walking-distance standards give results people can picture ("26,000 people newly within 1 km of a government primary school") and match the norms the city is held to.

---

## The Foresight module

Uses population density growth trends and current infrastructure levels to flag wards likely to become underserved over the next few years. Displayed as a risk indicator overlay on the map, with clear language explaining what the risk score represents and what its limitations are.

---

## The AI Assistant

A chat interface powered by the Gemini API (see CLAUDE.md § Notes for why Gemini over Claude). It answers natural language questions like:
- *"Which ward has the worst access to hospitals?"*
- *"Why is Ward 152 flagged as at-risk?"*
- *"Compare Whitefield and Indiranagar on public transport."*
- *"Where would you build a new hospital and why?"*

Every answer is grounded in the platform's actual computed metrics. The assistant explains the evidence rather than guessing.

---

## Tech stack

| Layer | Choice |
|---|---|
| Frontend | HTML / CSS / JavaScript |
| Maps | Leaflet.js |
| Charts | Chart.js |
| Backend | Python (FastAPI) |
| Data (offline scripts only) | pandas, numpy, shapely, pyproj, rasterio |
| AI Assistant | Gemini API (gemini-3.5-flash-lite) |
| Hosting (planned) | Static host for the frontend (GitHub Pages, Cloudflare Pages or Vercel) + Render free tier for the backend |

---

## Running locally

```
python3 -m venv .venv
.venv/bin/pip install -r requirements-scripts.txt   # server + offline scripts
.venv/bin/uvicorn backend.app:app                   # API on :8000 (from the repo root)
cd frontend && python3 -m http.server 8080          # site on :8080
```

`requirements.txt` is what the server alone needs (all a deploy installs). When the data changes, rerun the pipeline in order:
`fetch_external_data.py` → `compute_accessibility.py` → `compute_foresight.py` → `precompute_recommendations.py` (plus `compute_responsiveness.py`, `compute_departments.py` and `compute_anomalies.py` if the grievance data changed; `merge_grievance_data.py` also rebuilds the grievance summary).

---

## Project structure

```
bengaluru-urban-intelligence/
│
├── data/
│   ├── raw/                  # Original downloaded datasets
│   ├── processed/            # Cleaned, merged datasets
│   └── boundaries/           # Ward boundary GeoJSON
│
├── notebooks/
│   ├── 01_data_cleaning.ipynb
│   ├── 02_accessibility_scoring.ipynb
│   ├── 03_responsiveness_scoring.ipynb
│   ├── 04_foresight_model.ipynb
│   ├── 05_recommendation_engine.ipynb
│   └── 06_anomaly_detection.ipynb
│
├── scripts/                  # Offline: fetch data, compute scores, precompute
│                             #   engine sequences (requirements-scripts.txt)
│
├── backend/                  # The API server (requirements.txt only: reads
│   │                         #   small precomputed files, no pandas/numpy)
│   ├── app.py                # API routes
│   ├── scoring.py            # Read side for every score: Accessibility,
│   │                         #   Responsiveness, Foresight
│   ├── recommender.py        # Recommendation engine (reads precomputed sequences)
│   └── assistant.py          # Gemini API integration
│
├── frontend/
│   ├── index.html            # Homepage
│   ├── map.html              # Main interactive map
│   ├── ward.html             # Ward deep-dive template
│   ├── compare.html          # Ward comparison
│   ├── departments.html      # Civic performance rankings
│   ├── anomalies.html        # Flagged anomalies
│   ├── assistant.html        # AI chat interface
│   ├── methodology.html      # Data + formulas
│   ├── data/wards.geojson    # Static copy of /api/wards (scripts/build_frontend_data.py)
│   ├── css/
│   └── js/
│
└── README.md
```

---

## Build plan

The build is sequenced so the map foundation is solid before any module is layered on top. Modules are built in order of dependency, not complexity.

### Phase 1 — Foundation (Weeks 1–2)
Set up the shared infrastructure both modules depend on.
- Download ward boundary GeoJSON (198 wards, DataMeet)
- Download grievance CSVs (2020–2025, OpenCity), clean and merge
- Pull schools, hospitals, parks, bus stops, metro stations from OpenStreetMap
- Get 2011 census population data merged to ward boundaries
- Build base Leaflet map with ward outlines, hover, and click
- Set up backend project skeleton and data-loading endpoints

**Deliverable:** Clean datasets in place. Base map renders 198 wards with a working ward-click interaction.

### Phase 2 — Accessibility module (Weeks 2–4)
- Calculate Accessibility Scores per ward
- Add score-based ward colouring to the map (as a toggle layer, not yet the default)
- Build ward deep-dive page with score breakdowns
- Build compare-two-wards page

**Deliverable:** Users can click any ward and see how well-served it is.

### Phase 3 — Responsiveness module (Weeks 4–5.5)
- Calculate Responsiveness Scores per ward
- Add responsiveness layer toggle to the map
- Build department rankings page
- Build anomaly detection and the anomalies page

**Deliverable:** Responsiveness available as a map layer alongside Accessibility, with department rankings and anomalies pages.

### Phase 4 — AI Assistant (Weeks 5.5–6.5)
- Wire up Gemini API on the backend
- Design prompt structure that grounds answers in ward metrics
- Build chat interface with a clean, non-generic design
- Test and refine against a set of sample questions

**Deliverable:** Working assistant that explains scores using real data.

### Phase 5 — Foresight (Weeks 6.5–7.5)
- Build risk model using population growth trends and current service levels
- Add risk overlay to the map
- Write clear "what this means" explanations for each flag

**Deliverable:** Foresight overlay is live on the map.

### Phase 6 — Recommendation Engine (Weeks 7.5–9)
- Build placement optimisation logic per facility type
- Build the input UI (facility budget selector)
- Show recommended placements on the map with per-placement rationale

**Deliverable:** The signature feature is live.

### Phase 7 — Polish and launch (Weeks 9–10)
- Design pass across every page (see Design direction above)
- Methodology page with all formulas, data provenance, and limitations
- Responsive fixes down to mobile
- Deploy frontend and backend
- Record a short demo walkthrough

**Deliverable:** A live URL you can share.

---

## Team

Two people. General split:

**Person A — Data, backend, ML.** Data cleaning and merging, scoring logic, recommendation engine, foresight model, anomaly detection, Gemini API integration, backend routes.

**Person B — Frontend, maps, design.** Leaflet map and interactions, page layouts, chat interface, ward deep-dive, comparison views, visual design and mobile responsiveness.

Both contribute to Phase 7 polish and deployment. Design decisions are made jointly, since consistency across pages matters more than any individual page.

---

## Status

> 🚧 In development

---

## Acknowledgements

- Grievance data from [OpenCity](https://data.opencity.in), a nonprofit urban data initiative
- Ward boundaries from [DataMeet](http://projects.datameet.org/Municipal_Spatial_Data/bangalore/), a community of Indian open-data enthusiasts
- Amenity data from OpenStreetMap contributors