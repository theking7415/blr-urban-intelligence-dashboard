"""
Loads and caches the platform's datasets from disk.

Everything here is read-only and cached with lru_cache — datasets are static
files refreshed by scripts in scripts/, not written to at request time, so
each one only needs to be loaded once per process lifetime.
"""
import json
from functools import lru_cache
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
BOUNDARIES_PATH = ROOT / "data/boundaries/198wards.geojson"
OSM_DIR = ROOT / "data/raw/osm"
GRIEVANCES_PATH = ROOT / "data/processed/grievances_merged.parquet"
ACCESSIBILITY_PATH = ROOT / "data/processed/accessibility_scores.csv"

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
def load_grievances() -> pd.DataFrame:
    return pd.read_parquet(GRIEVANCES_PATH)


@lru_cache
def load_accessibility() -> pd.DataFrame:
    """Per-ward accessibility scores from scripts/compute_accessibility.py."""
    return pd.read_csv(ACCESSIBILITY_PATH)
