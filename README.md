# Bengaluru Civic Performance Intelligence Platform

An AI-powered governance analytics website that evaluates civic service performance across Bengaluru using public grievance data, predicts emerging issues, and identifies where government intervention is most needed.

---

## Overview

Thousands of complaints are filed with BBMP every month across categories like roads, garbage, streetlights, and drainage. Yet there is no publicly accessible system that asks the harder questions: which departments are consistently underperforming? Which wards are improving over time? Where should the city direct additional maintenance resources?

This platform answers those questions. It turns five years of public grievance data (2020–2025) into an interactive decision-support website with ward-level maps, department rankings, trend analysis, complaint forecasting, and an AI assistant that explains the evidence behind every score.

> **Note on administrative context:** This project uses the pre-September 2025 BBMP 198-ward structure, which matches the ward tagging in the underlying grievance dataset. Bengaluru's governance was restructured into the Greater Bengaluru Authority (GBA) and five new corporations in late 2025. Adapting this platform to the new 369-ward GBA structure is a natural next step once corresponding open data becomes available.

---

## Website Pages

| Page | Description |
|---|---|
| `/` | Homepage — project overview, key stats, navigation |
| `/map` | Interactive ward map coloured by governance score |
| `/departments` | Department performance rankings and resolution times |
| `/trends` | Time-series charts of complaint volumes and categories |
| `/forecast` | ML-based complaint volume and resolution time predictions |
| `/anomalies` | Automatically flagged unusual complaint spikes |
| `/assistant` | AI chat interface for natural language governance queries |
| `/methodology` | Data sources, scoring formula, and known limitations |

---

## Features

### 1. Interactive Ward Map
Colour-coded map of all 198 BBMP wards based on overall governance score. Clicking a ward shows its complaint volume, most common complaint categories, resolution rate, and governance score breakdown.

### 2. Department Performance Rankings
Ranks civic departments (Roads, Garbage, Streetlights, Drainage, etc.) by average resolution time and complaint volume. Updated for each time period selected.

### 3. Trends Analysis
Time-series charts showing which complaint categories are rising or falling, which wards are improving, and which departments have deteriorated over time.

### 4. AI Governance Assistant
A chat interface powered by the Claude API. The assistant answers natural language questions like:
- *"Which wards require immediate intervention?"*
- *"Why does Ward 145 have a poor governance score?"*
- *"Which department has improved the most this year?"*

All answers are grounded in the platform's computed metrics — the assistant explains the evidence rather than guessing.

### 5. Complaint Forecasting (ML)
Predicts expected complaint volumes for the next month per ward and category, using historical complaint data, month/season, and ward as inputs. Also predicts expected resolution time for a given complaint type, department, ward, and month — with plain-language explanations of what is driving each prediction.

### 6. Anomaly Detection
Automatically flags ward-category combinations where complaint volume is significantly higher than the historical baseline for that period. For example: *"Garbage complaints up 220% this week in Ward 87."*

---

## Data Sources

| Dataset | Source | Coverage | Notes |
|---|---|---|---|
| BBMP Grievance Data | [OpenCity](https://data.opencity.in/dataset/bbmp-grievances-data) | 2020 – June 2025 | Core dataset. Columns: Complaint ID, Category, Sub Category, Date, Ward Name, Status, Staff Remarks |
| Ward Boundaries (GeoJSON) | [DataMeet Municipal Spatial Data](http://projects.datameet.org/Municipal_Spatial_Data/bangalore/) | 198 wards | Used for all map rendering |
| Bengaluru Rainfall | [OpenCity / IMD](https://data.opencity.in/dataset?organization=india-meteorological-department) | 1901 – 2025 | Optional. Monthly citywide figures used as a seasonal variable in forecasting |
| BBMP Ward-wise Public Goods | [OpenCity](https://data.opencity.in/dataset/bbmp-ward-wise-public-goods-data) | 198 wards | Roads, streetlights, parks, lakes per ward. Used to contextualise governance scores |

### Known Data Limitations
- Grievance data ends June 2025 — approximately one year stale at time of launch
- No explicit resolution-time field in the raw data; resolution patterns are inferred from complaint status and staff remarks
- Population data is from the 2011 Census (the next Indian census is in progress with results expected 2027–28); ward-level figures have been forward-estimated using growth rates
- All data uses the old 198-ward BBMP structure, not the current GBA 369-ward system

---

## Governance Scoring Methodology

Each ward receives a **Governance Score** out of 100, calculated from three components:

| Component | Weight | Description |
|---|---|---|
| Resolution Rate | 40% | Percentage of complaints marked resolved within a reasonable timeframe |
| Complaint Volume (normalised) | 30% | Complaints per 10,000 estimated residents — higher volume penalises the score |
| Trend Direction | 30% | Whether the ward's resolution rate is improving or worsening over the past 6 months |

The full formula and per-component breakdowns are documented on the `/methodology` page of the website.

---

## ML Components

### Complaint Volume Forecasting
- **Model type:** Time-series regression
- **Inputs:** Ward, complaint category, month, season (monsoon / non-monsoon)
- **Output:** Predicted complaint count for next month
- **Validation:** Trained on 2020–2023 data, validated on 2024 data

### Resolution Time Prediction
- **Model type:** Regression with feature importance (SHAP)
- **Inputs:** Complaint type, department, ward, month
- **Output:** Predicted resolution time in days, plus plain-language explanation
- **Example output:** *"Road complaints in this ward during monsoon season have historically taken longer to resolve due to higher complaint volumes and limited maintenance capacity in this period."*

### Anomaly Detection
- **Method:** Statistical baseline per ward-category-month combination; flags anything more than 2 standard deviations above the baseline
- **Output:** Ranked list of current anomalies with percentage deviation from baseline

---

## Tech Stack

| Layer | Technology |
|---|---|
| Frontend | HTML / CSS / JavaScript |
| Maps | Leaflet.js |
| Charts | Chart.js or Recharts |
| Backend | Python (Flask or FastAPI) |
| ML | scikit-learn, pandas |
| Explainability | SHAP |
| AI Assistant | Claude API (claude-sonnet-4-6) |
| Hosting | Vercel (frontend) + Render or Railway (backend) |


## Build Plan

### Phase 1 — Data Collection & Map Foundation (Weeks 1–2)
- Download and merge grievance CSVs (2020–2025) into one clean dataset
- Resolve ward-name inconsistencies between grievance data and boundary file
- Build base Leaflet map with 198 ward boundaries
- Design map/data layer to be reusable across both this project and Project 1

**Deliverable:** Clean grievance dataset + working base map

### Phase 2 — Scoring & Department Rankings (Weeks 2–3)
- Calculate governance score per ward
- Calculate average resolution time and complaint volume per department
- Connect scores to the ward map (colour coding + click popups)
- Build department rankings table page

**Deliverable:** Live map coloured by governance score + department leaderboard

### Phase 3 — Trends Page (Weeks 3–4)
- Build time-series charts: complaints per month per category
- Identify improving and worsening wards and departments
- Add time period selector to the frontend

**Deliverable:** Working trends page

### Phase 4 — AI Assistant (Weeks 4–5)
- Integrate Claude API on the backend
- Build prompt structure that grounds answers in computed ward metrics
- Build chat interface on the frontend
- Test and refine against sample questions

**Deliverable:** Working AI assistant grounded in real governance data

### Phase 5 — Forecasting Models (Weeks 5–6.5)
- Train complaint volume forecasting model; validate on held-out 2024 data
- Train resolution time prediction model with SHAP explainability
- Build forecasting page with plain-language prediction explanations

**Deliverable:** Forecasting page with explained predictions

### Phase 6 — Anomaly Detection (Weeks 6.5–7.5)
- Build statistical baseline per ward-category-month
- Flag anomalies exceeding threshold
- Build anomalies page

**Deliverable:** Live anomaly feed

### Phase 7 — Polish & Launch (Weeks 7.5–8.5)
- UI cleanup across all pages
- Write methodology and limitations page
- Deploy frontend and backend
- Record demo video

**Deliverable:** Publicly accessible website with a shareable URL

---


## Status

> 🚧 In development

---

## Acknowledgements

- Grievance data sourced from [OpenCity](https://data.opencity.in), a nonprofit urban data initiative
- Ward boundaries from [DataMeet](http://projects.datameet.org/Municipal_Spatial_Data/bangalore/), a community of open data enthusiasts in India
- Rainfall data sourced from the India Meteorological Department via OpenCity
