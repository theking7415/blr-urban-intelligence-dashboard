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
    load_foresight,
    load_foresight_thresholds,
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


# What each Foresight flag actually means, in one line each. Canonical copy:
# the AI Assistant sends these to the model alongside a ward's flag list,
# because a bare slug like "slips_behind" is not self-explanatory and the model
# would otherwise have to guess at it.
#
# frontend/js/foresight.js holds the *reader-facing* version of the same
# copy — necessarily longer, since it interpolates the ward's own numbers and
# the citywide cutoff into each sentence, so it can't simply reuse these
# strings. Keep the two in step: both are downstream of the thresholds in
# scripts/compute_foresight.py, which is where the definitions actually live.
FORESIGHT_FLAG_DEFINITIONS = {
    "rapid_growth": (
        "Growth pressure is in the top fifth of wards citywide — a sparse, "
        "outlying ward with a lot of room left to build in."
    ),
    "steep_erosion": (
        "Loses one of the largest amounts of Accessibility Score to population "
        "growth alone (top fifth citywide). Nothing gets worse; the same "
        "facilities simply serve more people."
    ),
    "projected_shortfall": (
        "Ends up in the worst-served fifth of wards on projected Accessibility "
        "Score once the growth lands."
    ),
    "slips_behind": (
        "Above the citywide median for accessibility today, below the projected "
        "median after growth. The signature Foresight case: a ward that looks "
        "adequately served on today's map and will not be. Only 16 wards do this."
    ),
    "schools_shortfall": "Projected school access lands in the worst-served fifth of wards.",
    "hospitals_shortfall": "Projected hospital access lands in the worst-served fifth of wards.",
    "parks_shortfall": "Projected park access lands in the worst-served fifth of wards.",
    "transport_shortfall": "Projected transport access lands in the worst-served fifth of wards.",
}

# One-paragraph account of how the risk number is built, so the model can
# explain the score rather than only quote it.
FORESIGHT_METHOD_NOTE = (
    "Infrastructure Risk = 60% projected service shortfall (100 minus the projected "
    "Accessibility Score) + 40% service erosion (Accessibility Score points lost to "
    "growth, scaled against the 95th percentile). The projection takes each ward's "
    "2011 census population, grows it by 0-120% according to its Growth Pressure "
    "(density headroom 70% + distance from the city centre 30%), holds today's "
    "facilities fixed, and recomputes the Accessibility Score against the same 0-100 "
    "caps used for the published score. Growth Pressure is a structural proxy, not a "
    "demographic forecast: no ward-level population projection exists for Bengaluru. "
    "Foresight reads facility and census data only — the Governance Score is "
    "deliberately not an input, because grievance data is far more recent and "
    "volatile than the data being projected."
)


def foresight_reference() -> dict:
    """Glossary + method note + scenario constants for the Foresight module.

    Sent to the assistant whenever any Foresight data is in its context, so the
    model can explain a flag and describe the scenario instead of inferring
    both from field names.
    """
    return {
        "how_infrastructure_risk_is_built": FORESIGHT_METHOD_NOTE,
        "flag_definitions": FORESIGHT_FLAG_DEFINITIONS,
        "scenario": load_foresight_thresholds()["scenario"],
    }


def all_ward_foresight_scores() -> list[dict]:
    """Compact per-ward scores for the map's Foresight colouring layer.

    Unlike every other score served here, `infrastructure_risk` and its two
    components are HIGHER-IS-WORSE — the frontend colours them off their own
    ramp for that reason (frontend/js/colors.js).
    """
    return [
        {
            "ward_no": int(r["ward_no"]),
            "ward_name": r["ward_name"],
            "infrastructure_risk": float(r["infrastructure_risk"]),
            "risk_band": r["risk_band"],
            "growth_pressure": float(r["growth_pressure"]),
            "service_erosion_score": float(r["service_erosion_score"]),
            "projected_shortfall_score": float(r["projected_shortfall_score"]),
            # Raw Accessibility points lost, alongside the P95-scaled score.
            # The scaled version clips at 100, so a dozen wards tie there and
            # it can't rank them against each other; the raw figure can.
            "service_erosion": float(r["service_erosion"]),
            "projected_accessibility_score": float(r["projected_accessibility_score"]),
        }
        for r in load_foresight()
    ]


def ward_foresight_score(ward_no: int) -> dict | None:
    """Full Foresight breakdown for one ward, or None if not found.

    Carries the whole chain behind the risk number — today's population and
    accessibility, the projected population and what the score falls to, and
    the per-category before/after — so the ward page can show the working
    rather than just the headline (README § "Show the evidence, not just the
    score"). `flags` names which checks this ward tripped; the plain-language
    explanation of each lives in frontend/js/foresight.js, alongside the other
    per-flag copy on the site.
    """
    row = next((r for r in load_foresight() if int(r["ward_no"]) == ward_no), None)
    if row is None:
        return None
    thresholds = load_foresight_thresholds()
    return {
        "ward_no": int(row["ward_no"]),
        "ward_name": row["ward_name"],
        "infrastructure_risk": float(row["infrastructure_risk"]),
        "risk_band": row["risk_band"],
        "flags": [f for f in row["flags"].split(";") if f],
        "growth": {
            "growth_pressure": float(row["growth_pressure"]),
            "density_headroom_score": float(row["density_headroom_score"]),
            "peripherality_score": float(row["peripherality_score"]),
            "population_density": float(row["population_density"]),
            "area_sq_km": float(row["area_sq_km"]),
            "centre_distance_km": float(row["centre_distance_km"]),
            "population": int(row["population"]),
            "projected_population": int(row["projected_population"]),
            "projected_growth_pct": float(row["projected_growth_pct"]),
        },
        "service": {
            "accessibility_score": float(row["accessibility_score"]),
            "projected_accessibility_score": float(row["projected_accessibility_score"]),
            "service_erosion": float(row["service_erosion"]),
            "service_erosion_score": float(row["service_erosion_score"]),
            "projected_shortfall_score": float(row["projected_shortfall_score"]),
        },
        "categories": [
            {
                "category": cat,
                "label": CATEGORY_LABELS[cat],
                "score": float(row[f"{cat}_score"]),
                "projected_score": float(row[f"projected_{cat}_score"]),
                "erosion": round(float(row[f"{cat}_score"]) - float(row[f"projected_{cat}_score"]), 2),
            }
            for cat in ("schools", "hospitals", "parks", "transport")
        ],
        # Citywide cutoffs this ward's flags were judged against, so the
        # frontend can say what "rapid" or "slips behind" means in numbers.
        "citywide": thresholds,
    }
