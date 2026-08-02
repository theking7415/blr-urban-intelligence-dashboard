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
from backend.data import (
    load_accessibility,
    load_anomalies,
    load_departments,
    load_governance,
    load_livability,
)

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
            "trend_delta_pct": float(row["trend_delta_pct"]),
            "recent_complaints": int(row["recent_complaints"]),
            "prior_complaints": int(row["prior_complaints"]),
        },
    }


def all_ward_livability_scores() -> list[dict]:
    """Compact per-ward scores for the map's Livability colouring layer (the
    map's default view — see README § Livability Score)."""
    return [
        {
            "ward_no": int(r["ward_no"]),
            "ward_name": r["ward_name"],
            "livability_score": float(r["livability_score"]),
            "accessibility_score": float(r["accessibility_score"]),
            "governance_score": float(r["governance_score"]),
        }
        for r in load_livability()
    ]


def ward_livability_score(ward_no: int) -> dict | None:
    """Livability Score for a single ward, alongside its two components -
    the ward page must always show the blend next to what it's made of, per
    README (never the headline number on its own)."""
    row = next((r for r in load_livability() if int(r["ward_no"]) == ward_no), None)
    if row is None:
        return None
    return {
        "ward_no": int(row["ward_no"]),
        "ward_name": row["ward_name"],
        "population": int(row["population"]),
        "livability_score": float(row["livability_score"]),
        "accessibility_score": float(row["accessibility_score"]),
        "governance_score": float(row["governance_score"]),
    }


def all_department_scores() -> list[dict]:
    """Department performance rankings, already sorted best-to-worst by
    scripts/compute_departments.py."""
    return [
        {
            "department": r["department"],
            "department_score": float(r["department_score"]),
            "resolution_score": float(r["resolution_score"]),
            "resolution_rate": float(r["resolution_rate"]),
            "volume_score": float(r["volume_score"]),
            "complaint_share_pct": float(r["complaint_share_pct"]),
            "trend_score": float(r["trend_score"]),
            "trend_delta_pct": float(r["trend_delta_pct"]),
            "total_complaints": int(r["total_complaints"]),
            "resolved_complaints": int(r["resolved_complaints"]),
            "excluded_complaints": int(r["excluded_complaints"]),
            "recent_complaints": int(r["recent_complaints"]),
            "prior_complaints": int(r["prior_complaints"]),
        }
        for r in load_departments()
    ]


def all_anomalies() -> list[dict]:
    """Currently-flagged governance anomalies, already sorted most-severe
    first by scripts/compute_anomalies.py. Each entry's `flags` list names
    which metric(s) triggered it — see that script for thresholds."""
    return [
        {
            "ward_no": int(r["ward_no"]),
            "ward_name": r["ward_name"],
            "population": int(r["population"]),
            "governance_score": float(r["governance_score"]),
            "severity": float(r["severity"]),
            "flags": [f for f in r["flags"].split(";") if f],
            "complaints_per_10k": float(r["complaints_per_10k"]),
            "complaints_per_10k_zscore": float(r["complaints_per_10k_zscore"]),
            "resolution_rate": float(r["resolution_rate"]),
            "resolution_rate_zscore": float(r["resolution_rate_zscore"]),
            "trend_delta_pct": float(r["trend_delta_pct"]),
            "trend_delta_pct_zscore": float(r["trend_delta_pct_zscore"]),
        }
        for r in load_anomalies()
    ]
