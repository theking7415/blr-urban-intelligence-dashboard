"""
Loads and caches the platform's datasets from disk.

Everything here is read-only and cached with lru_cache — datasets are static
files refreshed by scripts in scripts/, not written to at request time, so
each one only needs to be loaded once per process lifetime.

Deliberately pandas-free at import time. The map and ward pages only need the
ward boundaries, OSM amenities, and the (tiny) accessibility CSV, none of which
require pandas — so importing this module (and therefore starting the API) does
NOT import pandas. pandas is heavy to import and, if its compiled libs are slow
or broken on a given machine, that import can hang the uvicorn worker while the
socket is already open, leaving the frontend hanging on a blank screen. Only
load_grievances() needs pandas, and it imports it lazily so that cost is paid
solely by the (Phase 3) grievances endpoint, not by every backend start.
"""
import csv
import json
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BOUNDARIES_PATH = ROOT / "data/boundaries/198wards.geojson"
OSM_DIR = ROOT / "data/raw/osm"
GRIEVANCES_PATH = ROOT / "data/processed/grievances_merged.parquet"
ACCESSIBILITY_PATH = ROOT / "data/processed/accessibility_scores.csv"
GOVERNANCE_PATH = ROOT / "data/processed/governance_scores.csv"
LIVABILITY_PATH = ROOT / "data/processed/livability_scores.csv"
DEPARTMENTS_PATH = ROOT / "data/processed/department_scores.csv"
ANOMALIES_PATH = ROOT / "data/processed/anomalies.csv"
FORESIGHT_PATH = ROOT / "data/processed/foresight_risk.csv"
FORESIGHT_THRESHOLDS_PATH = ROOT / "data/processed/foresight_thresholds.json"

AMENITY_CATEGORIES = ["schools", "hospitals", "parks", "bus_stops", "metro_stations"]


@lru_cache
def load_ward_boundaries() -> dict:
    """Ward boundaries, with POP_TOTAL corrected to the 2011 Census and
    AREA_SQ_KM recomputed from geometry.

    The file's own POP_TOTAL (and POP_M/F/SC/ST) are the 2001 Census - see
    backend/population.py. Every page shows POP_TOTAL as "population", so it is
    replaced here with the 2011 figure, and the original kept as POP_2001,
    rather than editing the upstream DataMeet file. POP_M/F/SC/ST are left as
    they are (2001) - no 2011 ward breakdown is available, and nothing displays them.
    """
    from backend.population import ward_population

    with open(BOUNDARIES_PATH) as f:
        geojson = json.load(f)
    pops = ward_population()
    for feature in geojson["features"]:
        props = feature["properties"]
        if props.get("WARD_NO") is None:
            continue
        p = pops[int(props["WARD_NO"])]
        props["POP_2001"] = props["POP_TOTAL"]
        props["POP_TOTAL"] = p["pop_2011"]
        props["HOUSEHOLDS_2011"] = p["households_2011"]
        # The file's AREA_SQ_KM is corrupt for ward 164 (34,535 sq km vs a true
        # 1.24); every page shows it, so use the geometry-computed area.
        props["AREA_SQ_KM"] = p["area_sq_km"]
    return geojson


@lru_cache
def load_ward_index() -> dict[int, dict]:
    """Maps WARD_NO -> ward feature, for single-ward lookups."""
    geojson = load_ward_boundaries()
    return {
        int(feature["properties"]["WARD_NO"]): feature
        for feature in geojson["features"]
        if feature["properties"].get("WARD_NO") is not None
    }


@lru_cache
def load_amenities(category: str) -> dict:
    if category not in AMENITY_CATEGORIES:
        raise ValueError(f"Unknown amenity category: {category}")
    with open(OSM_DIR / f"{category}.geojson") as f:
        return json.load(f)


def _load_typed_csv(path: Path, *, int_cols: set[str], string_cols: set[str]) -> tuple[dict, ...]:
    """Shared stdlib-csv loader for the platform's score/ranking CSVs: values
    are int/string per the given column names, everything else is a float.
    Used by every loader below instead of pandas — each file is at most a few
    hundred rows, so pandas would be overkill and would drag a heavy import
    into the request path (see module docstring). Returns a tuple (not a
    list) so the lru_cache result isn't accidentally mutated by callers.
    """
    with open(path, newline="") as f:
        rows = []
        for raw in csv.DictReader(f):
            row = {}
            for key, val in raw.items():
                if key in string_cols:
                    row[key] = val
                elif key in int_cols:
                    row[key] = int(val)
                else:
                    row[key] = float(val)
            rows.append(row)
    return tuple(rows)


@lru_cache
def load_accessibility() -> tuple[dict, ...]:
    """Per-ward accessibility scores from scripts/compute_accessibility.py."""
    return _load_typed_csv(ACCESSIBILITY_PATH, int_cols={"ward_no"}, string_cols={"ward_name"})


@lru_cache
def load_governance() -> tuple[dict, ...]:
    """Per-ward governance scores from scripts/compute_governance.py.

    Only 195 of 198 wards appear here — 2 have no boundary match (see
    ward_name_mapping.csv) and 3 more never appear in the grievance data at
    all (zero complaints filed under those ward names in 2020-2025).
    """
    return _load_typed_csv(GOVERNANCE_PATH, int_cols={"ward_no"}, string_cols={"ward_name"})


@lru_cache
def load_livability() -> tuple[dict, ...]:
    """Per-ward Livability scores from scripts/compute_livability.py — a
    simple average of Accessibility + Governance, so only wards present in
    both (the same 195) get a row here."""
    return _load_typed_csv(LIVABILITY_PATH, int_cols={"ward_no"}, string_cols={"ward_name"})


@lru_cache
def load_departments() -> tuple[dict, ...]:
    """Per-department performance rankings from scripts/compute_departments.py
    (one row per BBMP department/`category`, not per ward)."""
    return _load_typed_csv(DEPARTMENTS_PATH, int_cols=set(), string_cols={
        "department", "ranking_status", "not_ranked_reason",
        # JSON lists, decoded in backend/scoring.py all_department_scores()
        "top_complaint_types", "stuck_complaint_types",
    })


@lru_cache
def load_anomalies() -> tuple[dict, ...]:
    """Currently-flagged governance anomalies from scripts/compute_anomalies.py.

    Only flagged wards get a row (a worklist, not a per-ward score) — see
    that script's docstring for the z-score methodology and thresholds.
    """
    return _load_typed_csv(ANOMALIES_PATH, int_cols={"ward_no"}, string_cols={"ward_name", "flags"})


@lru_cache
def load_foresight() -> tuple[dict, ...]:
    """Per-ward Infrastructure Risk Scores from scripts/compute_foresight.py.

    All 198 wards have a row — the model needs only the boundary file and the
    accessibility CSV, both of which cover every ward (unlike Governance and
    Livability, which cover 195).

    Note `infrastructure_risk` is the platform's only HIGHER-IS-WORSE score.
    """
    return _load_typed_csv(
        FORESIGHT_PATH,
        int_cols={"ward_no", "population", "projected_population"},
        string_cols={"ward_name", "risk_band", "flags"},
    )


@lru_cache
def load_foresight_thresholds() -> dict:
    """Citywide cutoffs the Foresight flags are defined against, plus the
    scenario constants, as published by scripts/compute_foresight.py.

    Served alongside a ward's own numbers so the frontend's per-flag
    explanations can quote the citywide comparison ("above the median today,
    below the projected median after") without re-deriving or hardcoding it.
    """
    with open(FORESIGHT_THRESHOLDS_PATH) as f:
        return json.load(f)


@lru_cache
def load_grievances():
    """Grievance dataset as a pandas DataFrame (Phase 3 / governance module).

    pandas is imported lazily here so the map + ward pages, which never touch
    grievances, don't pay pandas' import cost (or inherit its failure modes) at
    backend startup.
    """
    import pandas as pd

    return pd.read_parquet(GRIEVANCES_PATH)
