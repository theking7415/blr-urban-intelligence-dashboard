"""
Recommendation Engine — where should new facilities go?

Per README § The Recommendation Engine: given a budget in facilities (e.g.
5 schools, 2 hospitals), recommend placements ranked by how much each one
reduces the citywide average distance-to-nearest-facility, with a
plain-language rationale per placement. Runs on the Accessibility Score's
underlying facility/population data directly, not the Livability blend (see
README § Scoring methodology / Livability Score for why) — placement
decisions need to be about actual service gaps, not a number that can be low
for governance reasons instead.

Design decisions (see CLAUDE.md for the fuller record):
- Candidate sites are ward CENTROIDS, not a sub-ward grid — matches the
  ward-level granularity everything else on the platform already uses, and
  needs no new geodata processing.
- Distance is straight-line, in UTM 43N metres (same projection
  compute_accessibility.py uses for its buffers) — not real road-network
  travel time. This repo has no road graph/routing engine; adding one is a
  much bigger dependency than this phase's scope implies, and a straight-line
  proxy is consistent with how every other distance-based number here
  (buffer catchments, Foresight's peripherality) is already computed.
- This runs LIVE per request, not precomputed like the other scoring
  modules — the budget is an open-ended runtime input from the user, so it
  can't be pre-enumerated into a CSV the way a per-ward score can.

Method, per facility type, independently (placing a school doesn't change
where a hospital should go):
1. Candidate wards = wards whose {type}_score (from accessibility_scores.csv)
   is at or below the citywide MEDIAN for that category. Below-median is a
   plain, defensible cut in the same spirit as the percentile thresholds
   Foresight/Anomalies already use — not "zero facilities", since a ward can
   have some access and still be behind half the city.
2. Baseline: for every ward, the distance from its centroid to its nearest
   EXISTING facility of that type. Averaged citywide, weighted by ward
   population — a placement's value is about how many residents it actually
   helps, not how many wards improve.
3. Greedy placement: repeat `count` times — for every remaining candidate,
   simulate adding a facility at its centroid, recompute the population-
   weighted citywide average nearest-distance, and place at whichever
   candidate reduces it the most; remove that ward from the pool (so a type
   is never recommended twice into the same ward) and repeat. This is a
   greedy heuristic evaluated one placement at a time, not a brute-force
   search over every possible budget-sized combination of candidates (which
   is combinatorially infeasible even for a modest candidate pool and a
   budget of 5) — README's "evaluates combinations" is satisfied at each
   step. Closer to operations research than machine learning, deliberately:
   interpretable and defensible over black-box.

Every placement carries the numbers behind it — the ward's own
nearest-facility distance before, and the citywide average before/after —
so the rationale is never just a ward name and a rank.
"""
from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path

from backend.data import load_accessibility

ROOT = Path(__file__).resolve().parent.parent
BOUNDARIES_PATH = ROOT / "data/boundaries/198wards.geojson"
OSM_DIR = ROOT / "data/raw/osm"

FACILITY_TYPES = ["schools", "hospitals", "parks", "bus_stops", "metro_stations"]

# Below this percentile of a category's score, a ward counts as "underserved"
# and is eligible as a candidate site for that facility type.
UNDERSERVED_PERCENTILE = 50


@lru_cache
def _transformer():
    # lazy: keeps pyproj/shapely/numpy optional at import time, same pattern
    # as google-genai in assistant.py — backend/app.py importing this module
    # to register the /api/recommend route should not pay this cost unless
    # the route is actually called.
    from pyproj import Transformer
    return Transformer.from_crs("EPSG:4326", "EPSG:32643", always_xy=True).transform


@lru_cache
def _ward_centroids():
    """Returns (ward_nos, names, populations, xy) — parallel numpy arrays,
    one row per ward, centroid coordinates in UTM metres."""
    import numpy as np
    from shapely.geometry import shape
    from shapely.ops import transform as shp_transform

    to_utm = _transformer()
    geojson = json.loads(BOUNDARIES_PATH.read_text())
    ward_nos, names, pops, xy = [], [], [], []
    for feature in geojson["features"]:
        props = feature["properties"]
        if props.get("WARD_NO") is None:
            continue
        geom = shp_transform(to_utm, shape(feature["geometry"]))
        c = geom.centroid
        ward_nos.append(int(props["WARD_NO"]))
        names.append(props.get("WARD_NAME"))
        pops.append(float(props["POP_TOTAL"]))
        xy.append((c.x, c.y))
    return (
        np.array(ward_nos),
        names,
        np.array(pops),
        np.array(xy),
    )


@lru_cache
def _facility_points(category: str):
    """Existing facility coordinates for one category, in UTM metres, as an
    (n, 2) numpy array (n may be 0)."""
    import numpy as np
    from shapely.geometry import Point
    from shapely.ops import transform as shp_transform

    if category not in FACILITY_TYPES:
        raise ValueError(f"Unknown facility type: {category}")
    to_utm = _transformer()
    geojson = json.loads((OSM_DIR / f"{category}.geojson").read_text())
    pts = []
    for feature in geojson["features"]:
        if feature["geometry"]["type"] != "Point":
            continue
        lon, lat = feature["geometry"]["coordinates"]
        p = shp_transform(to_utm, Point(lon, lat))
        pts.append((p.x, p.y))
    return np.array(pts).reshape(-1, 2)


def _nearest_dist(targets, sources):
    """For each target point, straight-line distance to its nearest source
    point. `sources` may be empty, in which case every target is `inf`
    (no facility of this type exists anywhere yet — extremely unlikely given
    the current OSM pull, but a real possibility the math shouldn't hide)."""
    import numpy as np

    if sources.shape[0] == 0:
        return np.full(targets.shape[0], np.inf)
    diff = targets[:, None, :] - sources[None, :, :]
    dist = np.sqrt((diff ** 2).sum(axis=2))
    return dist.min(axis=1)


def _underserved_wards(facility_type: str) -> set[int]:
    import numpy as np

    rows = load_accessibility()
    scores = np.array([float(r[f"{facility_type}_score"]) for r in rows])
    cutoff = np.percentile(scores, UNDERSERVED_PERCENTILE)
    return {int(r["ward_no"]) for r in rows if float(r[f"{facility_type}_score"]) <= cutoff}


def _recommend_one(facility_type: str, count: int) -> dict:
    import numpy as np

    if facility_type not in FACILITY_TYPES:
        raise ValueError(f"Unknown facility type: {facility_type}")

    ward_nos, names, pops, xy = _ward_centroids()
    total_pop = pops.sum()

    sources = _facility_points(facility_type)
    nearest = _nearest_dist(xy, sources)

    def weighted_avg(dists) -> float:
        finite = np.isfinite(dists)
        if not finite.any() or total_pop == 0:
            return math.inf
        # Wards with no finite distance (no facility of this type exists at
        # all) are excluded from the average rather than treated as 0 or
        # letting `inf` poison the whole citywide number.
        return float((dists[finite] * pops[finite]).sum() / pops[finite].sum())

    baseline_avg = weighted_avg(nearest)

    if count <= 0:
        return {
            "facility_type": facility_type,
            "requested": count,
            "placed": 0,
            "baseline_citywide_avg_m": _finite_or_none(baseline_avg),
            "final_citywide_avg_m": _finite_or_none(baseline_avg),
            "placements": [],
        }

    idx_by_ward = {int(wn): i for i, wn in enumerate(ward_nos)}
    candidates = _underserved_wards(facility_type) & set(idx_by_ward)

    placements = []
    current_nearest = nearest.copy()
    current_avg = baseline_avg

    for _ in range(count):
        if not candidates:
            break
        best_wn, best_dists, best_avg = None, None, math.inf
        for wn in candidates:
            i = idx_by_ward[wn]
            cand_dist = np.sqrt(((xy - xy[i]) ** 2).sum(axis=1))
            trial = np.minimum(current_nearest, cand_dist)
            avg = weighted_avg(trial)
            if avg < best_avg:
                best_wn, best_dists, best_avg = wn, trial, avg

        i = idx_by_ward[best_wn]
        own_before = float(current_nearest[i])
        score = next(
            float(r[f"{facility_type}_score"]) for r in load_accessibility()
            if int(r["ward_no"]) == best_wn
        )

        placements.append({
            "ward_no": int(best_wn),
            "ward_name": names[i],
            "population": int(pops[i]),
            "rank": len(placements) + 1,
            f"{facility_type}_score": round(score, 2),
            "distance_before_m": _finite_or_none(own_before),
            "citywide_avg_before_m": _finite_or_none(current_avg),
            "citywide_avg_after_m": _finite_or_none(best_avg),
            "citywide_avg_reduction_m": (
                round(current_avg - best_avg, 0) if math.isfinite(current_avg) else None
            ),
        })

        current_nearest = best_dists
        current_avg = best_avg
        candidates.discard(best_wn)

    return {
        "facility_type": facility_type,
        "requested": count,
        "placed": len(placements),
        "baseline_citywide_avg_m": _finite_or_none(baseline_avg),
        "final_citywide_avg_m": _finite_or_none(current_avg),
        "placements": placements,
    }


def _finite_or_none(x: float) -> float | None:
    return round(x, 0) if math.isfinite(x) else None


def recommend(budget: dict[str, int]) -> dict:
    """Top-level entry point. budget = {"schools": 5, "hospitals": 2, ...} —
    unlisted/zero facility types are simply skipped, not an error."""
    unknown = set(budget) - set(FACILITY_TYPES)
    if unknown:
        raise ValueError(f"Unknown facility type(s): {sorted(unknown)}")
    return {
        "results": [
            _recommend_one(ft, int(n))
            for ft, n in budget.items()
            if int(n) > 0
        ],
    }
