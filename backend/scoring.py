"""
Accessibility scoring — read side.

The scores themselves are precomputed offline by
scripts/compute_accessibility.py (which owns the methodology and writes
data/processed/accessibility_scores.csv). This module just reshapes that flat
CSV into the structures the API serves: a compact list for map colouring and a
full per-category breakdown for the ward deep-dive.

Keeping the heavy geometry work in the offline script means the backend never
depends on shapely/pyproj at request time and never recomputes on the fly.
"""
from backend.data import load_accessibility, load_governance

# Categories as presented in the UI. Transport is a derived blend of the two
# transit sub-scores, so its counts come from bus + metro combined.
CATEGORY_LABELS = {
    "schools": "Schools",
    "hospitals": "Hospitals",
    "parks": "Parks",
    "transport": "Transport",
}


def _category_breakdown(row) -> list[dict]:
    """Per-category detail for one ward: counts, per-10k rate, sub-score."""
    out = []
    for cat in ("schools", "hospitals", "parks"):
        out.append({
            "category": cat,
            "label": CATEGORY_LABELS[cat],
            "within": int(row[f"{cat}_within"]),
            "nearby": int(row[f"{cat}_nearby"]),
            "per_10k": float(row[f"{cat}_per_10k"]),
            "score": float(row[f"{cat}_score"]),
        })
    # Transport rolls up bus + metro; expose both modes for transparency.
    out.append({
        "category": "transport",
        "label": CATEGORY_LABELS["transport"],
        "within": int(row["bus_stops_within"] + row["metro_stations_within"]),
        "nearby": int(row["bus_stops_nearby"] + row["metro_stations_nearby"]),
        "score": float(row["transport_score"]),
        "modes": {
            "bus_stops": {
                "within": int(row["bus_stops_within"]),
                "nearby": int(row["bus_stops_nearby"]),
                "per_10k": float(row["bus_stops_per_10k"]),
                "score": float(row["bus_stops_score"]),
            },
            "metro_stations": {
                "within": int(row["metro_stations_within"]),
                "nearby": int(row["metro_stations_nearby"]),
                "per_10k": float(row["metro_stations_per_10k"]),
                "score": float(row["metro_stations_score"]),
            },
        },
    })
    return out


def all_ward_scores() -> list[dict]:
    """Compact per-ward scores for the map's accessibility colouring layer."""
    return [
        {
            "ward_no": int(r["ward_no"]),
            "ward_name": r["ward_name"],
            "accessibility_score": float(r["accessibility_score"]),
            "schools_score": float(r["schools_score"]),
            "hospitals_score": float(r["hospitals_score"]),
            "parks_score": float(r["parks_score"]),
            "transport_score": float(r["transport_score"]),
        }
        for r in load_accessibility()
    ]


def ward_score(ward_no: int) -> dict | None:
    """Full accessibility breakdown for a single ward, or None if not found."""
    row = next((r for r in load_accessibility() if int(r["ward_no"]) == ward_no), None)
    if row is None:
        return None
    return {
        "ward_no": int(row["ward_no"]),
        "ward_name": row["ward_name"],
        "population": int(row["population"]),
        "accessibility_score": float(row["accessibility_score"]),
        "categories": _category_breakdown(row),
    }


def all_ward_governance_scores() -> list[dict]:
    """Compact per-ward scores for the map's governance colouring layer."""
    return [
        {
            "ward_no": int(r["ward_no"]),
            "ward_name": r["ward_name"],
            "governance_score": float(r["governance_score"]),
            "resolution_score": float(r["resolution_score"]),
            "volume_score": float(r["volume_score"]),
            "trend_score": float(r["trend_score"]),
        }
        for r in load_governance()
    ]


def ward_governance_score(ward_no: int) -> dict | None:
    """Full governance breakdown for a single ward, or None if not scored.

    Not every ward has a row here — see load_governance().
    """
    row = next((r for r in load_governance() if int(r["ward_no"]) == ward_no), None)
    if row is None:
        return None
    return {
        "ward_no": int(row["ward_no"]),
        "ward_name": row["ward_name"],
        "population": int(row["population"]),
        "governance_score": float(row["governance_score"]),
        "resolution": {
            "score": float(row["resolution_score"]),
            "resolution_rate": float(row["resolution_rate"]),
            "total_complaints": int(row["total_complaints"]),
            "resolved_complaints": int(row["resolved_complaints"]),
            "excluded_complaints": int(row["excluded_complaints"]),
        },
        "volume": {
            "score": float(row["volume_score"]),
            "complaints_per_10k": float(row["complaints_per_10k"]),
        },
        "trend": {
            "score": float(row["trend_score"]),
            "trend_delta_pp": float(row["trend_delta_pp"]),
            "recent_resolution_rate": float(row["recent_resolution_rate"]),
            "prior_resolution_rate": float(row["prior_resolution_rate"]),
        },
    }
