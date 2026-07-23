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

AMENITY_CATEGORIES = ["schools", "hospitals", "parks", "bus_stops", "metro_stations"]


@lru_cache
def load_ward_boundaries() -> dict:
    with open(BOUNDARIES_PATH) as f:
        return json.load(f)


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


@lru_cache
def load_accessibility() -> tuple[dict, ...]:
    """Per-ward accessibility scores from scripts/compute_accessibility.py.

    Returns one dict per ward with typed values (ward_name stays a string,
    ward_no is an int, every other column is a float). Read with the stdlib csv
    module — the file is 198 rows, so pandas would be overkill and would drag a
    heavy import into the request path. A tuple (not a list) so the lru_cache
    result is not accidentally mutated by callers.
    """
    with open(ACCESSIBILITY_PATH, newline="") as f:
        rows = []
        for raw in csv.DictReader(f):
            row = {}
            for key, val in raw.items():
                if key == "ward_name":
                    row[key] = val
                elif key == "ward_no":
                    row[key] = int(val)
                else:
                    row[key] = float(val)
            rows.append(row)
    return tuple(rows)


@lru_cache
def load_governance() -> tuple[dict, ...]:
    """Per-ward governance scores from scripts/compute_governance.py.

    Same shape/loading approach as load_accessibility(): stdlib csv, typed
    dicts, tuple return so the lru_cache result isn't mutated by callers. Only
    195 of 198 wards appear here — 2 have no boundary match (see
    ward_name_mapping.csv) and 3 more never appear in the grievance data at
    all (zero complaints filed under those ward names in 2020-2025).
    """
    with open(GOVERNANCE_PATH, newline="") as f:
        rows = []
        for raw in csv.DictReader(f):
            row = {}
            for key, val in raw.items():
                if key == "ward_name":
                    row[key] = val
                elif key == "ward_no":
                    row[key] = int(val)
                else:
                    row[key] = float(val)
            rows.append(row)
    return tuple(rows)


@lru_cache
def load_grievances():
    """Grievance dataset as a pandas DataFrame (Phase 3 / governance module).

    pandas is imported lazily here so the map + ward pages, which never touch
    grievances, don't pay pandas' import cost (or inherit its failure modes) at
    backend startup.
    """
    import pandas as pd

    return pd.read_parquet(GRIEVANCES_PATH)
