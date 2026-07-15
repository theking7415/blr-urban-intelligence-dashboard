"""
Computes the per-ward Accessibility Score (0-100) from OSM amenity data.

Follows the algorithm in README.md § Scoring methodology, with the specific,
documented choices below made to keep the score fair and hard to game:

Categories (per README): Schools, Hospitals, Parks, Transport.
  Transport combines bus stops and metro stations.

1. Spatial counting with edge correction.
   For each ward we count facilities INSIDE the ward, plus facilities OUTSIDE
   but within a reasonable catchment buffer of the ward border. A school just
   across a boundary still serves residents, so ignoring it would unfairly
   penalise small/edge wards. Buffer-zone facilities are shared with the
   neighbouring ward and slightly less convenient, so they count at half weight
   (BUFFER_WEIGHT). Catchment distances differ by how far people realistically
   travel for each service (schools/parks: walk; hospitals/metro: travel further).
   Distances are computed in UTM 43N (EPSG:32643) so buffers are true metres,
   not degrees — a degree of longitude is ~108 km at the equator but the metre
   is constant, and Bengaluru sits in UTM zone 43N.

2. Population normalisation.
   Counts are converted to facilities per 10,000 residents. This stops
   high-population wards from looking underserved purely because more people
   share the same facilities, and stops large-area wards from winning by
   accumulating raw counts. (Ward populations here are all 19k-37k with no
   zeros, so per-capita division is stable.)

3. Fair 0-100 scaling.
   Per-capita rates are right-skewed: a handful of low-population wards post
   very high rates. Plain min-max would let one outlier compress every other
   ward toward zero. Instead we scale linearly against the 95th percentile of
   each category (P95_CAP): rate 0 -> 0, rate >= p95 -> 100. A genuinely
   unserved ward still floors at 0; no single ward can distort the rest.

4. Category weights (CATEGORY_WEIGHTS, TRANSPORT_WEIGHTS).
   Equal 25% across the four README categories — the neutral default, with no
   implicit claim that (say) hospitals matter more than schools. Within
   Transport, bus stops carry more weight than metro because the bus network
   has citywide coverage while the metro is high-capacity but geographically
   sparse; splitting this way lets metro access count without either drowning
   in bus-stop counts or dominating on the strength of a single nearby station.

All intermediate values (raw within/nearby counts, per-10k rates, per-category
sub-scores) are written to the output CSV, not just the headline score, so the
score is fully auditable — nothing is hidden behind the final number.

Output: data/processed/accessibility_scores.csv (one row per ward).

Run with: .venv/bin/python scripts/compute_accessibility.py
"""
from pathlib import Path

import json

import numpy as np
import pandas as pd
from pyproj import Transformer
from shapely.geometry import shape
from shapely.geometry import Point
from shapely.strtree import STRtree
from shapely.ops import transform as shp_transform

ROOT = Path(__file__).resolve().parent.parent
BOUNDARIES_PATH = ROOT / "data/boundaries/198wards.geojson"
OSM_DIR = ROOT / "data/raw/osm"
OUT_PATH = ROOT / "data/processed/accessibility_scores.csv"

# Reasonable catchment distance (metres) per facility type — how far a resident
# will realistically go to reach one. Walk-scale for schools/parks/bus, longer
# for metro (feeder trip) and hospitals (you travel for healthcare).
BUFFER_M = {
    "schools": 800,
    "hospitals": 2000,
    "parks": 800,
    "bus_stops": 500,
    "metro_stations": 1500,
}

# Facilities in the buffer ring (outside the ward but within its catchment) are
# shared with the neighbouring ward and marginally less accessible, so they
# count for half of an in-ward facility.
BUFFER_WEIGHT = 0.5

# Robust-scaling cap: rates are normalised against this percentile, not the max.
P95_CAP = 95

# Weighted combination of the four README categories into the overall score.
CATEGORY_WEIGHTS = {
    "schools": 0.25,
    "hospitals": 0.25,
    "parks": 0.25,
    "transport": 0.25,
}
# Split of the Transport category between the two transit modes.
TRANSPORT_WEIGHTS = {"bus_stops": 0.65, "metro_stations": 0.35}

# Raw OSM point categories we score (transport is derived from the last two).
RAW_CATEGORIES = ["schools", "hospitals", "parks", "bus_stops", "metro_stations"]

# Bengaluru is in UTM zone 43N; project lon/lat -> metres for distance work.
_to_utm = Transformer.from_crs("EPSG:4326", "EPSG:32643", always_xy=True).transform


def load_wards() -> list[dict]:
    """Ward records with a UTM-projected shapely geometry attached."""
    geojson = json.loads(BOUNDARIES_PATH.read_text())
    wards = []
    for feature in geojson["features"]:
        props = feature["properties"]
        if props.get("WARD_NO") is None:
            continue
        geom_utm = shp_transform(_to_utm, shape(feature["geometry"]))
        wards.append({
            "ward_no": int(props["WARD_NO"]),
            "ward_name": props.get("WARD_NAME"),
            "population": float(props["POP_TOTAL"]),
            "geom": geom_utm,
        })
    return wards


def load_points(category: str) -> list[Point]:
    """OSM points for a category, projected to UTM metres."""
    geojson = json.loads((OSM_DIR / f"{category}.geojson").read_text())
    points = []
    for feature in geojson["features"]:
        if feature["geometry"]["type"] != "Point":
            continue
        lon, lat = feature["geometry"]["coordinates"]
        points.append(shp_transform(_to_utm, Point(lon, lat)))
    return points


def count_facilities(wards: list[dict], points: list[Point], buffer_m: float):
    """(within, nearby) counts per ward for one facility category.

    `within` = points inside the ward polygon.
    `nearby` = points outside the ward but within `buffer_m` of its border.
    An STRtree over the points keeps this to a bounding-box query per ward
    rather than every ward against every point.
    """
    tree = STRtree(points)
    within = np.zeros(len(wards))
    nearby = np.zeros(len(wards))
    for i, ward in enumerate(wards):
        geom = ward["geom"]
        buffered = geom.buffer(buffer_m)
        # Candidate points whose bounding box intersects the buffered ward.
        for idx in tree.query(buffered):
            pt = points[idx]
            if geom.contains(pt):
                within[i] += 1
            elif buffered.contains(pt):
                nearby[i] += 1
    return within, nearby


def robust_score(rate: np.ndarray) -> np.ndarray:
    """Scale a per-capita rate to 0-100 against its 95th percentile.

    rate 0 -> 0, rate >= p95 -> 100, linear between. Robust to the handful of
    low-population wards that post extreme per-capita rates.
    """
    cap = np.percentile(rate, P95_CAP)
    if cap <= 0:
        return np.zeros_like(rate)
    return np.clip(rate / cap * 100.0, 0.0, 100.0)


def main() -> None:
    wards = load_wards()
    pop = np.array([w["population"] for w in wards])
    df = pd.DataFrame({
        "ward_no": [w["ward_no"] for w in wards],
        "ward_name": [w["ward_name"] for w in wards],
        "population": pop.astype(int),
    })

    # Per raw category: effective (buffer-weighted) count, per-10k rate, score.
    for cat in RAW_CATEGORIES:
        points = load_points(cat)
        within, nearby = count_facilities(wards, points, BUFFER_M[cat])
        effective = within + BUFFER_WEIGHT * nearby
        rate = effective / pop * 10_000
        score = robust_score(rate)
        df[f"{cat}_within"] = within.astype(int)
        df[f"{cat}_nearby"] = nearby.astype(int)
        df[f"{cat}_per_10k"] = rate.round(3)
        df[f"{cat}_score"] = score.round(2)
        print(f"{cat:16s} total within={int(within.sum()):5d} "
              f"nearby={int(nearby.sum()):5d}  p95 rate/10k={np.percentile(rate, 95):.2f}")

    # Transport = weighted blend of the two transit sub-scores.
    df["transport_score"] = (
        TRANSPORT_WEIGHTS["bus_stops"] * df["bus_stops_score"]
        + TRANSPORT_WEIGHTS["metro_stations"] * df["metro_stations_score"]
    ).round(2)

    # Overall accessibility = weighted combination of the four categories.
    df["accessibility_score"] = (
        CATEGORY_WEIGHTS["schools"] * df["schools_score"]
        + CATEGORY_WEIGHTS["hospitals"] * df["hospitals_score"]
        + CATEGORY_WEIGHTS["parks"] * df["parks_score"]
        + CATEGORY_WEIGHTS["transport"] * df["transport_score"]
    ).round(2)

    df = df.sort_values("ward_no").reset_index(drop=True)
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT_PATH, index=False)

    s = df["accessibility_score"]
    print(f"\nAccessibility score  min={s.min():.1f}  median={s.median():.1f}  "
          f"mean={s.mean():.1f}  max={s.max():.1f}")
    print("Least served:", df.nsmallest(3, "accessibility_score")[["ward_no", "ward_name", "accessibility_score"]].to_dict("records"))
    print("Best served: ", df.nlargest(3, "accessibility_score")[["ward_no", "ward_name", "accessibility_score"]].to_dict("records"))
    print(f"\nWrote {len(df)} wards to {OUT_PATH}")


if __name__ == "__main__":
    main()
