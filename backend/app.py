"""
API routes.

Phase 1 scope: serve the static datasets (ward boundaries, OSM amenities,
grievance data) that the map and every later module build on. Scoring,
recommendation, foresight, and assistant endpoints get their own modules
(scoring.py, recommender.py, foresight.py, assistant.py) as those phases
are implemented — see README.md § Project structure.

Run locally with: .venv/bin/uvicorn backend.app:app --reload
"""
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

load_dotenv()

from backend.assistant import ask as assistant_ask
from backend.data import (
    AMENITY_CATEGORIES,
    load_amenities,
    load_grievance_summary,
    load_ward_boundaries,
    load_ward_index,
)
from backend.recommender import FACILITY_TYPES, check_sequences, recommend as recommender_recommend
from backend.scoring import (
    all_anomalies,
    all_department_scores,
    all_ward_foresight_scores,
    all_ward_governance_scores,
    all_ward_livability_scores,
    all_ward_scores,
    ward_foresight_score,
    ward_governance_score,
    ward_livability_score,
    ward_score,
)

@asynccontextmanager
async def lifespan(_app):
    # Refuse to start if the Recommendation Engine's precomputed sequences are
    # missing or were built from different settings/inputs (the error names
    # the script to rerun), rather than quietly serving outdated plans.
    check_sequences()
    yield


app = FastAPI(title="Bengaluru Urban Intelligence Platform API", lifespan=lifespan)

# Wide open for local dev against the static frontend; tighten before deploy.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/api/wards")
def get_wards() -> dict:
    """Full 198-ward boundary GeoJSON, for base map rendering."""
    return load_ward_boundaries()


@app.get("/api/wards/list")
def get_ward_list() -> list[dict]:
    """Lightweight ward_no + ward_name for every ward — for search and pickers.

    Declared *before* /api/wards/{ward_no} so "list" is matched as a literal
    path rather than being parsed as a ward number. The full /api/wards GeoJSON
    is ~1.8MB; this is a few KB, so a search box doesn't pull down geometry it
    will never draw.
    """
    return [
        {"ward_no": ward_no, "ward_name": feature["properties"].get("WARD_NAME")}
        for ward_no, feature in sorted(load_ward_index().items())
    ]


@app.get("/api/wards/{ward_no}")
def get_ward(ward_no: int) -> dict:
    """Single ward's boundary + properties (population, area, etc.) by WARD_NO."""
    ward = load_ward_index().get(ward_no)
    if ward is None:
        raise HTTPException(status_code=404, detail=f"No ward with WARD_NO={ward_no}")
    return ward


@app.get("/api/amenities")
def get_amenity_categories() -> list[str]:
    return AMENITY_CATEGORIES


@app.get("/api/amenities/{category}")
def get_amenities(category: str) -> dict:
    """OSM amenity points (schools/hospitals/parks/bus_stops/metro_stations) as GeoJSON."""
    try:
        return load_amenities(category)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@app.get("/api/accessibility")
def get_accessibility() -> list[dict]:
    """Per-ward accessibility scores (overall + per-category) for map colouring."""
    return all_ward_scores()


@app.get("/api/accessibility/{ward_no}")
def get_ward_accessibility(ward_no: int) -> dict:
    """Full accessibility breakdown for one ward — counts, per-10k rates, sub-scores."""
    score = ward_score(ward_no)
    if score is None:
        raise HTTPException(status_code=404, detail=f"No accessibility score for WARD_NO={ward_no}")
    return score


@app.get("/api/governance")
def get_governance() -> list[dict]:
    """Per-ward governance scores (overall + backlog/volume/trend) for map colouring.

    Only 195 of 198 wards are scored — see backend/data.py load_governance().
    """
    return all_ward_governance_scores()


@app.get("/api/governance/{ward_no}")
def get_ward_governance(ward_no: int) -> dict:
    """Full governance breakdown for one ward — counts, rates, trend windows, sub-scores."""
    score = ward_governance_score(ward_no)
    if score is None:
        raise HTTPException(status_code=404, detail=f"No governance score for WARD_NO={ward_no}")
    return score


@app.get("/api/livability")
def get_livability() -> list[dict]:
    """Per-ward Livability scores (Accessibility/Governance average) — the
    map's default colouring layer. Only 195 of 198 wards are scored (same set
    as Governance — see backend/data.py load_governance())."""
    return all_ward_livability_scores()


@app.get("/api/livability/{ward_no}")
def get_ward_livability(ward_no: int) -> dict:
    """Livability Score for one ward, alongside its Accessibility/Governance components."""
    score = ward_livability_score(ward_no)
    if score is None:
        raise HTTPException(status_code=404, detail=f"No livability score for WARD_NO={ward_no}")
    return score


@app.get("/api/foresight")
def get_foresight() -> list[dict]:
    """Per-ward Infrastructure Risk Scores (Foresight module) for map colouring.

    All 198 wards are scored. Note this is the platform's only higher-is-worse
    score — see scripts/compute_foresight.py.
    """
    return all_ward_foresight_scores()


@app.get("/api/foresight/{ward_no}")
def get_ward_foresight(ward_no: int) -> dict:
    """Full Foresight breakdown for one ward — growth projection, what the
    Accessibility Score falls to under it, per-category erosion, and flags."""
    score = ward_foresight_score(ward_no)
    if score is None:
        raise HTTPException(status_code=404, detail=f"No foresight score for WARD_NO={ward_no}")
    return score


@app.get("/api/departments")
def get_departments() -> list[dict]:
    """Department performance rankings from grievance data, best-to-worst."""
    return all_department_scores()


@app.get("/api/anomalies")
def get_anomalies() -> list[dict]:
    """Currently-flagged governance anomalies, most severe first."""
    return all_anomalies()


@app.get("/api/recommend/facility-types")
def get_recommend_facility_types() -> list[str]:
    """Facility types the Recommendation Engine accepts a budget for."""
    return FACILITY_TYPES


class RecommendationRequest(BaseModel):
    budget: dict[str, int]
    # "current" = 2011 Census; "growth" = weighted toward wards expected to grow.
    population_basis: str = "current"


@app.post("/api/recommend")
def post_recommend(body: RecommendationRequest) -> dict:
    """Recommended facility placements for a budget (e.g. {"schools": 5,
    "hospitals": 2}) — see backend/recommender.py. Any budget is answered
    from the precomputed site sequences (a budget of k = the first k picks)."""
    try:
        return recommender_recommend(body.budget, body.population_basis)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


class AssistantQuestion(BaseModel):
    question: str


@app.post("/api/assistant")
def post_assistant_question(body: AssistantQuestion) -> dict:
    """Answer a natural-language question, grounded in already-computed
    ward metrics (see backend/assistant.py). Returns the answer plus which
    ward numbers it was grounded in, so the frontend can link out to them."""
    question = body.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="question must not be empty")
    try:
        return assistant_ask(question)
    except RuntimeError as e:
        raise HTTPException(status_code=503, detail=str(e))


@app.get("/api/grievances/summary")
def get_grievance_summary() -> dict:
    """Citywide grievance totals — by year and by department (`category`).

    Ward-level breakdowns belong to the Governance module (Phase 3), not here.
    Precomputed by scripts/summarise_grievances.py (rerun by
    merge_grievance_data.py), so the server never loads the full dataset.
    """
    return load_grievance_summary()
