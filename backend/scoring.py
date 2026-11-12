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
import json

from backend.osm import UNITS

# Mirrors backend/access_model.CATCHMENT_M without importing numpy into the
# request path; tests in that module's consumers would catch drift, and
# scripts/compute_accessibility.py asserts they match on every run.
CATCHMENT_M = {"schools": 2000.0, "hospitals": 5000.0, "parks": 1000.0,
               "bus_stops": 800.0, "metro_stations": 2000.0}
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
# transit sub-scores (65% bus, 35% metro); its breakdown lists both modes.
CATEGORY_LABELS = {
    "schools": "Schools",
    "hospitals": "Hospitals",
    "parks": "Parks",
    "transport": "Transport",
}


def _median(values) -> float:
    v = sorted(values)
    n = len(v)
    return v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2


def _typical_amounts(cat: str) -> dict:
    """Median ward's figures for a category, so the UI can put a ward's own
    numbers next to a typical one ("nearest school 1.2 km; typical ward
    600 m") instead of leaving readers to judge a raw figure unaided."""
    rows = load_accessibility()
    return {
        "nearest_m": _median(float(r[f"{cat}_nearest_m"]) for r in rows),
        "per_10k": _median(float(r[f"{cat}_per_10k"]) for r in rows),
    }


def _wards_better(rows, key: str, mine: float) -> int:
    return sum(1 for r in rows if float(r[key]) > mine)


def _wards_worse(rows, key: str, mine: float) -> int:
    return sum(1 for r in rows if float(r[key]) < mine)


def _category_breakdown(row) -> list[dict]:
    """Per-category detail for one ward (2SFCA - see backend/access_model.py).

    per_10k     supply per 10,000 residents once it's shared with everyone
                else in reach (distance-weighted) - the scored number;
    reach       what the typical resident can reach, before sharing;
    nearest_m   the typical resident's distance to the nearest one;
    catchment_m how far counts as "in reach" at all.
    `unit` says what is counted (backend/osm.py UNITS): parks are hectares of
    public park and buses are weekday departures, not facility counts.
    Transport has no combined figures - bus departures and metro stations
    can't be added together."""
    rows = load_accessibility()

    def amounts(cat: str) -> dict:
        score = float(row[f"{cat}_score"])
        return {
            "unit": UNITS[cat],
            "catchment_m": CATCHMENT_M[cat],
            "reach": float(row[f"{cat}_reach"]),
            "nearest_m": float(row[f"{cat}_nearest_m"]),
            "per_10k": float(row[f"{cat}_per_10k"]),
            "score": score,
            "wards_better_served": _wards_better(rows, f"{cat}_score", score),
            "wards_worse_served": _wards_worse(rows, f"{cat}_score", score),
            "wards_total": len(rows),
            "typical": _typical_amounts(cat),
        }

    out = [
        {"category": cat, "label": CATEGORY_LABELS[cat], **amounts(cat)}
        for cat in ("schools", "hospitals", "parks")
    ]
    transport = float(row["transport_score"])
    out.append({
        "category": "transport",
        "label": CATEGORY_LABELS["transport"],
        "score": transport,
        "wards_better_served": _wards_better(rows, "transport_score", transport),
        "wards_worse_served": _wards_worse(rows, "transport_score", transport),
        "wards_total": len(rows),
        "modes": {"bus_stops": amounts("bus_stops"), "metro_stations": amounts("metro_stations")},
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
    rows = load_accessibility()
    score = float(row["accessibility_score"])
    return {
        "ward_no": int(row["ward_no"]),
        "ward_name": row["ward_name"],
        "population": int(row["population"]),
        "accessibility_score": score,
        "wards_better_served": _wards_better(rows, "accessibility_score", score),
        "wards_worse_served": _wards_worse(rows, "accessibility_score", score),
        "wards_total": len(rows),
        "categories": _category_breakdown(row),
    }


def _backlog_fields(row: dict) -> dict:
    """Complaint Backlog evidence (see scripts/grievance_metrics.py): how many
    complaints old enough to judge are still open, against what's normal."""
    return {
        "score": float(row["backlog_score"]),
        "eligible_complaints": int(row["backlog_eligible"]),
        "open_complaints": int(row["backlog_open"]),
        "backlog_rate": float(row["backlog_rate"]),
        "expected_rate": float(row["backlog_expected_rate"]),
        "ratio": float(row["backlog_ratio"]),
    }


def _trend_fields(row: dict) -> dict:
    """Year-on-year complaint trend, relative to the citywide change."""
    return {
        "score": float(row["trend_score"]),
        "recent_complaints": int(row["recent_complaints"]),
        "prior_complaints": int(row["prior_complaints"]),
        "trend_delta_pct": float(row["trend_delta_pct"]),
        "relative_trend_pct": float(row["relative_trend_pct"]),
        "city_change_pct": float(row["trend_city_change_pct"]),
    }


def all_ward_governance_scores() -> list[dict]:
    """Compact per-ward scores for the map's governance colouring layer."""
    return [
        {
            "ward_no": int(r["ward_no"]),
            "ward_name": r["ward_name"],
            "governance_score": float(r["governance_score"]),
            "backlog_score": float(r["backlog_score"]),
            "volume_score": float(r["volume_score"]),
            "trend_score": float(r["trend_score"]),
        }
        for r in load_governance()
    ]


def typical_complaints_per_10k() -> float:
    """Median ward's complaints per 10,000 residents, 2020-2025."""
    return round(_median(float(r["complaints_per_10k"]) for r in load_governance()), 1)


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
        "backlog": _backlog_fields(row),
        "volume": {
            "score": float(row["volume_score"]),
            "complaints_per_10k": float(row["complaints_per_10k"]),
            "total_complaints": int(row["total_complaints"]),
            "typical_complaints_per_10k": typical_complaints_per_10k(),
        },
        "trend": _trend_fields(row),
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
    """Every complaint category, already ordered by scripts/compute_departments.py:
    ranked departments best-to-worst, then the unranked ones.

    `ranking_status` is "ranked", "not_department" (a catch-all or
    time-limited category - not a department to rank) or "too_few" (not enough
    complaints to judge); `not_ranked_reason` says why in plain language.
    Scores are present for every row, but only "ranked" rows have a rank."""
    return [
        {
            "department": r["department"],
            "ranking_status": r["ranking_status"],
            "not_ranked_reason": r["not_ranked_reason"] or None,
            "department_score": float(r["department_score"]),
            "total_complaints": int(r["total_complaints"]),
            "complaint_share_pct": float(r["complaint_share_pct"]),
            "helpdesk_logged_share": float(r["helpdesk_logged_share"]),
            "top_complaint_types": json.loads(r["top_complaint_types"]),
            "stuck_complaint_types": json.loads(r["stuck_complaint_types"]),
            "backlog": _backlog_fields(r),
            "trend": _trend_fields(r),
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
            "typical_complaints_per_10k": typical_complaints_per_10k(),
            "backlog_open": int(r["backlog_open"]),
            "backlog_eligible": int(r["backlog_eligible"]),
            "backlog_rate": float(r["backlog_rate"]),
            "backlog_expected_rate": float(r["backlog_expected_rate"]),
            "backlog_ratio": float(r["backlog_ratio"]),
            "backlog_zscore": float(r["backlog_zscore"]),
            "recent_complaints": int(r["recent_complaints"]),
            "prior_complaints": int(r["prior_complaints"]),
            "trend_delta_pct": float(r["trend_delta_pct"]),
            "relative_trend_pct": float(r["relative_trend_pct"]),
            "city_change_pct": float(r["trend_city_change_pct"]),
            "trend_zscore": float(r["trend_zscore"]),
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
