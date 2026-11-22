"""
Recommendation Engine - where should new facilities go?

Given a budget (e.g. 5 schools, 2 health centres), recommend sites chosen by
how many people each one brings within a walking-distance standard, listed
neediest ward first (largest share of residents outside the standard today),
with the numbers behind every placement and an impact report for the whole
budget.

OBJECTIVE: people newly within a standard distance (coverage). Redesigned
2026-11-12. The previous objective (shrink the 2SFCA access shortfall below the
citywide median) was correct but answered the wrong question: the median
resident can already reach 131 schools within 2 km and 164 hospitals within
5 km, so any one new facility is ~1/130th of what people already have and every
recommendation read "access improves about 4%". Distance standards turn each
site into something a resident or planner can picture ("4,200 people newly
within 1 km of a government primary school") and they are the standards the
city is actually held to where official ones exist.

STANDARDS per facility type (STANDARDS below; `basis` says where each comes
from - official where one exists, otherwise a labelled judgement):
  schools        government primary school within 1 km (Karnataka RTE Rules 2012)
  hospitals      public health centre within 2 km (judgement; NUHM sets only a
                 population norm, 1 urban PHC per 50,000 people)
  parks          public park within 500 m (judgement; WHO Europe suggests 300 m)
  bus_stops      a stop with at least typical service (>= the median stop's
                 weekday departures) within 500 m
  metro_stations metro station within 1 km (judgement)
Schools and hospitals are deliberately narrower than the Accessibility
Score's categories: *government* primary schools and *public* health centres
(official KGIS registries), because private schools and clinics don't serve
everyone and public money builds the public ones. See backend/osm.py
engine_points().

METHOD (maximal covering location, greedy): candidate sites are grid cells
(200 m, or coarser for wide standards); a candidate's value is the population
(basis-weighted) in cells within the standard distance that no existing or
already-placed facility covers. Place the best, mark its cells covered,
repeat. Because greedy covering never looks ahead, the order of picks doesn't
depend on the budget, so the full sequence is computed once per (type, basis)
and cached: a budget of k is its first k picks, and "what it would take" (the
impact report) is read off the same sequence.

Site rules: never inside OSM defence land or airports (`blocked`, from
scripts/fetch_external_data.py), and not where almost nobody lives
(MIN_SITE_NEIGHBOURHOOD_POP in the surrounding 600 m square).

POPULATION BASIS: "current" (2011 Census placed within wards by GHSL building
volume) or "growth" (Foresight's scenario, labelled "weighted toward wards
expected to grow"). The basis only steers which sites win. Every people count
shown to readers is the census, because Foresight's growth model is trusted
for *which* wards grow, not *how much*.

Distances are straight-line (no road network in this repo).

PRECOMPUTED: the greedy sequence doesn't depend on the budget, so
scripts/precompute_recommendations.py computes every sequence offline (it
needs numpy/pyproj and ~600 MB) into data/processed/recommendation_sequences.json
(~1 MB), and this module only slices it: a budget of k = the first k picks,
then sorted neediest ward first. No numpy at request time, ~15 MB of memory,
instant answers. The file carries a fingerprint (the settings below + a hash
of every input file); check_sequences() runs at server start-up and refuses
to start on a mismatch, naming the script to rerun.
"""
from __future__ import annotations

import hashlib
import json
import logging
from functools import lru_cache
from pathlib import Path

FACILITY_TYPES = ["schools", "hospitals", "parks", "bus_stops", "metro_stations"]
POPULATION_BASES = {
    "current": "2011 Census population",
    "growth": "weighted toward wards expected to grow",
}
STANDARDS = {
    "schools": {"radius_m": 1000, "one": "government primary school", "many": "government primary schools",
                "basis": "official: Karnataka's Right to Education rules (2012) require a lower primary school "
                         "within 1 km of every child's home",
                "official": True},
    "hospitals": {"radius_m": 2000, "one": "public health centre", "many": "public health centres",
                  "basis": "our judgement, about a 25-minute walk. India's urban health mission sets only "
                           "a population norm, one urban primary health centre per 50,000 people",
                  "official": False},
    "parks": {"radius_m": 500, "one": "public park", "many": "public parks",
              "basis": "our judgement, about a 6-minute walk. WHO Europe suggests green space within 300 m",
              "official": False},
    "bus_stops": {"radius_m": 500, "one": "bus stop with regular service", "many": "bus stops with regular service",
                  "basis": "our judgement, about a 6-minute walk, to a stop with at least as many buses as a "
                           "typical Bengaluru stop",
                  "official": False},
    "metro_stations": {"radius_m": 1000, "one": "metro station", "many": "metro stations",
                       "basis": "our judgement, about a 12-minute walk", "official": False},
}
MIN_SITE_NEIGHBOURHOOD_POP = 100  # people in the 600 m square around a candidate site
COVER_TARGET_SHARE = 0.95  # "what it would take" = facilities to reach 95% of the people outside the standard
MAX_SEQUENCE = 3000        # safety cap on each greedy sequence

ROOT = Path(__file__).resolve().parent.parent
SEQUENCES_PATH = ROOT / "data/processed/recommendation_sequences.json"
PRECOMPUTE_COMMAND = ".venv/bin/python scripts/precompute_recommendations.py"
# Every file the precompute reads. If one changes, the saved sequences are stale.
ENGINE_INPUTS = [
    "data/processed/access_grid.npz",            # population grid, park lattice, bus departures
    "data/processed/access_grid_growth.npz",     # growth-weighted population
    "data/processed/grid_population_weights.npz",  # blocked cells (defence land, airports)
    "data/raw/official/kgis_schools.geojson",
    "data/raw/official/kgis_health_centres.geojson",
    "data/raw/bmtc/stop_weekday_departures.csv",
    "data/raw/osm/metro_stations.geojson",
    "data/boundaries/198wards.geojson",          # ward names
]
FINGERPRINT_VERSION = 1

log = logging.getLogger(__name__)


def _file_hash(path: Path) -> str:
    """sha256 of a file; text files are hashed with Windows line endings
    normalised, so a checkout on another OS doesn't look like a data change."""
    data = path.read_bytes()
    if path.suffix != ".npz":
        data = data.replace(b"\r\n", b"\n")
    return hashlib.sha256(data).hexdigest()


def engine_fingerprint(require_inputs: bool = True) -> dict:
    """The settings and input-file hashes a sequences file was built from."""
    inputs = {}
    for rel in ENGINE_INPUTS:
        path = ROOT / rel
        if path.exists():
            inputs[rel] = _file_hash(path)
        elif require_inputs:
            raise FileNotFoundError(f"Recommendation Engine input missing: {rel}")
    return {
        "version": FINGERPRINT_VERSION,
        "settings": {
            "standards": STANDARDS,
            "population_bases": POPULATION_BASES,
            "facility_types": FACILITY_TYPES,
            "min_site_neighbourhood_pop": MIN_SITE_NEIGHBOURHOOD_POP,
            "cover_target_share": COVER_TARGET_SHARE,
            "max_sequence": MAX_SEQUENCE,
        },
        "inputs": inputs,
    }


@lru_cache
def _sequences() -> dict:
    if not SEQUENCES_PATH.exists():
        raise RuntimeError(
            f"{SEQUENCES_PATH.relative_to(ROOT)} is missing. Build it with: {PRECOMPUTE_COMMAND}")
    with open(SEQUENCES_PATH) as f:
        return json.load(f)


def check_sequences() -> None:
    """Fail loudly if the saved sequences don't match the current settings or
    input files (run at server start-up). An input file that isn't present
    on this machine is skipped with a warning rather than failing, since it
    can't be compared; the settings are always compared."""
    saved = _sequences()["fingerprint"]
    current = engine_fingerprint(require_inputs=False)
    stale = []
    if saved.get("version") != current["version"]:
        stale.append("fingerprint version")
    if saved.get("settings") != json.loads(json.dumps(current["settings"])):
        stale.append("engine settings in backend/recommender.py")
    for rel in ENGINE_INPUTS:
        if rel not in current["inputs"]:
            log.warning("Recommendation Engine input %s not present; can't check it is unchanged", rel)
        elif saved.get("inputs", {}).get(rel) != current["inputs"][rel]:
            stale.append(rel)
    if stale:
        raise RuntimeError(
            "Recommendation Engine sequences are out of date (changed since they were built: "
            + ", ".join(stale) + f"). Rebuild them with: {PRECOMPUTE_COMMAND}")


def _recommend_one(facility_type: str, count: int, basis: str) -> dict:
    d = _sequences()["bases"][basis][facility_type]
    std = STANDARDS[facility_type]
    need = d["facilities_to_reach_most"]
    outside_before = d["outside_before"]
    chosen = d["picks"][:max(0, count)]
    placements = [dict(c["placement"]) for c in chosen]
    # The greedy decides WHICH sites (most people reached per facility); the
    # list is shown neediest ward first: largest share of the ward outside the
    # standard today, then most people outside, then most people reached.
    ward_outside = d["ward_outside"]
    placements.sort(key=lambda p: (-ward_outside[str(p["ward_no"])][0],
                                   -ward_outside[str(p["ward_no"])][1],
                                   -p["people_newly_within"]))
    for rank, p in enumerate(placements, start=1):
        p["rank"] = rank

    newly_total = int(round(float(sum(c["newly_raw"] for c in chosen))))
    return {
        "facility_type": facility_type,
        "requested": count,
        "placed": len(placements),
        "stopped_early": len(placements) < count,
        "population_basis": basis,
        "population_basis_label": POPULATION_BASES[basis],
        "standard": {"radius_m": std["radius_m"], "facility_one": std["one"], "facility_many": std["many"],
                     "basis": std["basis"], "official": std["official"]},
        "new_unit": d["new_unit"],
        "existing_meeting_standard": d["existing_meeting_standard"],
        # Impact report (census head counts)
        "people_outside_before": int(round(outside_before)),
        "share_outside_before_pct": round(outside_before / d["census_total"] * 100, 1),
        "people_newly_within": newly_total,
        "people_outside_after": int(round(outside_before - newly_total)),
        "facilities_to_reach_most": need,
        "most_share_pct": int(COVER_TARGET_SHARE * 100),
        "budget_share_of_need_pct": round(min(len(placements), need) / need * 100, 1) if need else None,
        "placements": placements,
    }


def recommend(budget: dict[str, int], population_basis: str = "current") -> dict:
    """Top-level entry point. budget = {"schools": 5, "hospitals": 2, ...};
    unlisted/zero facility types are skipped. population_basis is "current"
    (2011 Census) or "growth" (weighted toward wards expected to grow)."""
    unknown = set(budget) - set(FACILITY_TYPES)
    if unknown:
        raise ValueError(f"Unknown facility type(s): {sorted(unknown)}")
    if population_basis not in POPULATION_BASES:
        raise ValueError(f"population_basis must be one of {sorted(POPULATION_BASES)}")
    return {
        "population_basis": population_basis,
        "population_basis_label": POPULATION_BASES[population_basis],
        "results": [
            _recommend_one(ft, int(n), population_basis)
            for ft, n in budget.items()
            if int(n) > 0
        ],
    }
