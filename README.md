# Bengaluru Urban Intelligence Platform

A decision-support website that measures how well Bengaluru's neighbourhoods are served — by schools, hospitals, transport, parks, and civic services — and recommends where the city should invest next.

## Testing website link: http://127.0.0.1:8080/map.html

---

## What this is

Bengaluru has thousands of open datasets and no easy way to make sense of them together. This platform brings four things into one place:

**Livability.** At a glance, how good is life in this ward — a single score blending how well it's served and how well it's governed.
**Foresight.** Which wards are on track to become underserved?
**Recommendation.** If the city can build five new schools and two hospitals, where should they go?
**Understanding.** An AI assistant that explains any score using the real evidence behind it.

The site is built for urban planners, journalists, researchers, NGOs, and any citizen who wants to understand their city with evidence rather than anecdote.

> **A note on Bengaluru's ward system.** This project uses the pre-September 2025 BBMP 198-ward structure, which matches the underlying grievance and demographic data. Bengaluru was restructured into the Greater Bengaluru Authority (GBA) with 369 wards across five corporations in late 2025. Migrating to the new structure is a natural next step once corresponding open data becomes available.

---

## The four modules

### 1. Livability Score
The map's default view. Every ward gets one headline score out of 100, giving a quick citywide read on how good life is there. It's a simple, clearly-labelled blend of two independently-computed scores underneath:

- **Accessibility Score** — how easy it is to reach schools, hospitals, public transport, and parks, normalised by population so large wards don't win by default
- **Governance Score** — how well civic services are actually running there, based on five years of public grievance data (2020–2025), including department rankings, resolution rates, and trend analysis over time

Users can toggle from the blended Livability view into either component on its own — the map never hides the two numbers behind the headline score. Click any ward to see the full breakdown.

### 2. Foresight
A model that flags which wards are most likely to fall behind on infrastructure over the next few years, based on population growth trends and current service levels. Presented as a risk indicator, not a prediction.

### 3. Recommendation Engine
The signature feature. Tell the platform how much you have to spend — *"five schools, two hospitals, three parks, one metro station"* — and it suggests where to place them to maximise the reduction in average travel time citywide. Results are shown on the map with the reasoning behind each choice. This runs on the Accessibility Score's underlying data, not the blended Livability number — see Scoring methodology below for why.

### 4. AI Assistant
A chat interface that explains any ward's scores in plain language, grounded in the platform's real computed metrics rather than guesses.

---

## Website structure

Everything is organised around one interactive map with layered information. The whole experience should feel like using a tool, not reading a report.

| Page | Purpose |
|---|---|
| `/` | Homepage — a single evocative hook, then a clear entry into each module |
| `/map` | The main map. Opens on Livability by default, with toggles for Accessibility, Governance, Foresight, and Recommendation views |
| `/ward/[id]` | Deep-dive on a single ward — all four modules for that ward on one page |
| `/compare` | Side-by-side comparison of any two wards |
| `/departments` | Department performance rankings from governance data |
| `/anomalies` | Currently flagged governance anomalies |
| `/assistant` | Natural language Q&A grounded in real ward metrics |
| `/methodology` | Data sources, scoring formulas, and known limitations |

---

## Design direction

The platform is going to be looked at, not just used — so the visual identity matters. A few principles guiding the design:

**One map, many views.** The map is the hero. Everything else supports it. Users spend most of their time on `/map`, so it needs to feel spacious, responsive, and legible.

**Restrained palette, high signal.** Neutral background, muted UI chrome, and one accent colour used for emphasis. When ward colours carry actual meaning (a governance score, an accessibility rank), they need room to speak — that means no visual noise around them.

**Typography does the heavy lifting.** A characterful display face for headlines and ward names paired with a clean, technical sans-serif for data and body text. Numbers should feel confident, not decorative.

**Show the evidence, not just the score.** Every score has a "why" — a small breakdown, a data provenance tag, a link to methodology. Users should never feel like they're being asked to trust a black box.

**Motion where it earns its place.** Map interactions (hover, click, layer transitions) get thoughtful micro-animations. Nothing else does. Reduced motion is respected throughout.

**Mobile matters.** Journalists and citizens will open this on a phone. The map, the ward deep-dive, and the assistant all need to work well below 400px.

---

## Data sources

| Dataset | Source | Coverage | Used for |
|---|---|---|---|
| BBMP Grievance Data | [OpenCity](https://data.opencity.in/dataset/bbmp-grievances-data) | 2020 – June 2025 | Governance module |
| Ward Boundaries (GeoJSON) | [DataMeet Municipal Spatial Data](http://projects.datameet.org/Municipal_Spatial_Data/bangalore/) | 198 wards | All map rendering |
| Schools, hospitals, parks, bus stops | OpenStreetMap via Overpass API | Bengaluru citywide | Accessibility module |
| Metro station locations | Namma Metro / OpenStreetMap | All operational stations | Accessibility module |
| Ward-level population | 2011 Census + growth estimates | 198 wards | Score normalisation, Foresight module |
| BBMP Ward-wise Public Goods | [OpenCity](https://data.opencity.in/dataset/bbmp-ward-wise-public-goods-data) | 198 wards | Contextual reference for Governance module |

### Known limitations
- Grievance data ends June 2025 — roughly a year stale at launch
- No explicit resolution-time field; resolution patterns inferred from complaint status
- Population data is 2011 Census with forward-estimated growth (the next Indian Census results are not expected until 2027–28)
- All modules use the old 198-ward BBMP structure, not the current GBA 369-ward system

---

## Scoring methodology

### Accessibility Score (0–100)
Per ward, per category (Schools, Hospitals, Transport, Parks):
- Count of facilities within the ward, plus count within reasonable walking/driving distance
- Normalised against ward population (e.g., schools per 10,000 residents)
- Combined into a category score with documented weights
- Overall Accessibility Score is a weighted combination of category scores

### Governance Score (0–100)
Per ward:

| Component | Weight | Description |
|---|---|---|
| Resolution Rate | 40% | Percentage of complaints marked resolved within a reasonable window |
| Complaint Volume (normalised) | 30% | Complaints per 10,000 estimated residents |
| Trend Direction | 30% | Whether resolution rate is improving or worsening over the past 6 months |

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
3. **Projected Accessibility Score** — identical facilities, catchments and 0–100 caps as today's
   published score; only the population denominator changes.
4. **Infrastructure Risk** — 60% projected service shortfall (`100 − projected accessibility`) +
   40% service erosion (points of score lost to growth, P95-scaled).

Runs on facility and census data only — the Governance Score is deliberately not an input, per the
note below. Each ward also carries plain-language **flags** (rapid growth, steep erosion, projected
shortfall, slips behind the city, and per-category gaps) with a "what this means" explanation quoting
the ward's own numbers and the citywide cutoff behind each one.

### Livability Score (0–100)
A simple average of the ward's Accessibility Score and Governance Score, shown as the map's default view for a quick citywide read.

**Why it's kept as a simple, clearly-labelled average rather than the "real" score:** two wards can land on the same Livability Score for opposite reasons — one held back by poor governance despite good access, the other underserved despite being well-run. The blend is genuinely useful for a first glance, but it isn't where the analytical value of this platform lives, so it's never used as an input anywhere else in the system:

- The **Recommendation Engine** runs on the Accessibility Score's underlying facility and population data directly, not the blend — placement decisions need to be about actual service gaps, not a number that could be low for governance reasons instead
- The **Foresight module** runs on population growth and current infrastructure levels, independent of the Governance Score, since governance data is far more recent and volatile than the accessibility data it would otherwise be blended with

Every ward page shows the Livability Score alongside its two components immediately — never on its own — so the "why" is always one glance away, in line with the platform's transparency principle below.

Full formulas and per-component breakdowns live on the `/methodology` page.

---

## The Recommendation Engine

This is the flagship feature and the thing that makes the platform more than a dashboard.

**Input.** The user specifies a budget in facilities: *e.g., 5 schools, 2 hospitals, 3 parks, 1 metro station.*

**Output.** A map showing recommended placements, ranked by how much each placement reduces average distance-to-nearest-facility across the city, with a plain-language explanation for each choice.

**Approach.** For each facility type, candidate locations are restricted to currently underserved wards, based on the Accessibility Score's underlying data (not the blended Livability Score — see Scoring methodology above for why). The engine then evaluates combinations by measuring how much average citywide travel time drops with each proposed placement. This is closer to operations research than machine learning, and that's a feature — the results are interpretable, defensible, and grounded in real geography.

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
| Data / ML | pandas, scikit-learn |
| AI Assistant | Gemini API (gemini-3.5-flash-lite) |
| Hosting | Vercel (frontend) + Render or Railway (backend) |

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
│   ├── 03_governance_scoring.ipynb
│   ├── 04_foresight_model.ipynb
│   ├── 05_recommendation_engine.ipynb
│   └── 06_anomaly_detection.ipynb
│
├── backend/
│   ├── app.py                # API routes
│   ├── scoring.py            # Read side for every score: Accessibility,
│   │                         #   Governance, Livability, Foresight
│   ├── recommender.py        # Recommendation engine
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

### Phase 3 — Governance module (Weeks 4–5.5)
- Calculate Governance Scores per ward
- Add governance layer toggle to the map
- Build department rankings page
- Build anomaly detection and the anomalies page
- Calculate the Livability Score (average of Accessibility and Governance) and make it the map's default view, with the two components always one click away on the ward deep-dive page

**Deliverable:** The map opens on Livability by default, with Accessibility and Governance available as toggles underneath.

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