"""
Computes the per-ward Infrastructure Risk Score (0-100) for the Foresight
module — README's "which wards are on track to become underserved?".

Per README § Scoring methodology, Foresight runs on **population growth and
current infrastructure levels only**. It deliberately does NOT read the
Governance Score: grievance data is far more recent and far more volatile than
the facility/census data this projects forward, and blending the two would
make a long-horizon risk indicator swing on six months of complaint counts.

WHY THIS ISN'T JUST "LOW ACCESSIBILITY SCORE"
---------------------------------------------
The Accessibility Score divides today's facility counts by the 2011 census
population. Bengaluru's peripheral wards had almost nobody living in them in
2011, so they post excellent per-capita rates today: Hudi scores 90.6, Begur
90.2, Bellanduru 91.3. Measured across all 198 wards, growth pressure and the
current accessibility deficit are *negatively* correlated (r = -0.59) — the
wards growing fastest look among the best served.

That flattering number is an artefact of a stale denominator, and it is
exactly what Foresight exists to correct. So the model doesn't blend "growth"
and "current deficit" into a risk number; it *projects the population forward
and recomputes the score*, then asks how far the ward falls.

THE MODEL
---------
1. Growth Pressure (0-100) — where the population is going to land.
   No ward-level demographic projection exists for Bengaluru (the next Indian
   census is not expected until 2027-28), so this is a structural proxy built
   from two indicators that are independent of both the facility data and the
   grievance data:

   - Density headroom (70%): log10 of 2011 population density, inverted.
     Ward density spans 774 to 110,579 people/sq km — a 140x range, hence the
     log. A ward already at 50,000/sq km is physically built out; one at
     1,000/sq km is where the city has room to expand into. This is the more
     direct of the two signals, hence the larger weight.
   - Peripherality (30%): distance of the ward centroid from the city centre
     (Vidhana Soudha). Bengaluru's post-2011 growth has been overwhelmingly
     outward; the core has been flat to declining.

   The two correlate (r = -0.78) but are not interchangeable — Kengeri is only
   moderately dense yet far out; Padarayanapura is dense *and* central. Both
   are scaled linearly between the 5th and 95th percentile of their own
   distribution and clipped, the same robust-scaling idea compute_accessibility
   uses, made two-sided so the inverted (headroom) direction is symmetric.

   REJECTED SIGNALS, for the record: 2011 sex ratio was tested as a migrant-
   inflow proxy and dropped — it surfaces industrial and commercial wards
   (Peenya Industrial Area, Gandhinagar, Halsoor), not the residential growth
   frontier, so it measures daytime labour concentration rather than growth.
   Amenity-density-per-sq-km was also tested and dropped: it is largely
   redundant with density headroom AND derived from the same OSM facility data
   the projection scores against, which would partly double-count.

2. Population projection.
   Growth Pressure is mapped linearly onto a growth percentage over the
   horizon (GROWTH_PCT_MIN..GROWTH_PCT_MAX), applied to the 2011 population.
   This is an explicitly-labelled SCENARIO, not a forecast — README: "Presented
   as a risk indicator, not a prediction." The two constants are the only
   judgement calls in the model and are the intended place to tune it.

3. Projected Accessibility Score.
   Same facility counts, same catchment/buffer weighting, same P95 caps as
   today's published score — only the population denominator changes. Holding
   the yardstick fixed is the point: the projected score answers "how well
   served is this ward, by today's standard, once these people arrive, if the
   city builds nothing?"

   Everything needed is already in accessibility_scores.csv (the buffer-weighted
   counts and the per-10k rates), so this makes no second pass over the OSM
   data and needs no geometry work beyond ward area/centroid. The
   reconstruction is verified against the published scores on every run
   (see _check_reconstruction) — if compute_accessibility.py's methodology
   changes and this script's assumptions go stale, the run fails loudly
   instead of silently producing a wrong projection.

4. Infrastructure Risk (0-100), higher = more at risk.

   | Component                  | Weight | Meaning                                    |
   |----------------------------|--------|--------------------------------------------|
   | Projected service shortfall| 60%    | 100 - projected accessibility score        |
   | Service erosion            | 40%    | points of score lost to growth, P95-scaled |

   The shortfall says where the ward ends up; erosion says how fast it is
   deteriorating. The endpoint carries more weight because absolute service
   level is what residents actually experience, but erosion earns a real share
   because a ward that is comfortable today and falling fast is precisely the
   case the Accessibility Score cannot surface on its own.

NOTE ON POLARITY: this is the only score in the platform where HIGHER IS
WORSE. Every other score (Accessibility, Governance, Livability) is
higher = better. The frontend gives Foresight its own colour ramp for exactly
this reason — see frontend/js/colors.js.

Coverage: all 198 wards. Unlike Governance/Livability (195), this needs only
the boundary file and the accessibility CSV, both of which cover every ward.

Output: data/processed/foresight_risk.csv (one row per ward).

Run with: .venv/bin/python scripts/compute_foresight.py
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd
from pyproj import Transformer
from shapely.geometry import Point, shape
from shapely.ops import transform as shp_transform

ROOT = Path(__file__).resolve().parent.parent
BOUNDARIES_PATH = ROOT / "data/boundaries/198wards.geojson"
ACCESSIBILITY_PATH = ROOT / "data/processed/accessibility_scores.csv"
OUT_PATH = ROOT / "data/processed/foresight_risk.csv"
# Citywide cutoffs the flags are defined against. Written out alongside the
# scores because the frontend's per-flag explanations quote them ("above the
# citywide median today, below the projected median after") — they belong to
# this script's methodology, so they get published from here rather than
# re-derived, or worse hardcoded, downstream.
THRESHOLDS_PATH = ROOT / "data/processed/foresight_thresholds.json"

# --- Constants mirrored from compute_accessibility.py -----------------------
# These MUST stay in step with that script; _check_reconstruction() fails the
# run if they drift, rather than letting a wrong projection reach the CSV.
BUFFER_WEIGHT = 0.5
P95_CAP = 95
CATEGORY_WEIGHTS = {"schools": 0.25, "hospitals": 0.25, "parks": 0.25, "transport": 0.25}
TRANSPORT_WEIGHTS = {"bus_stops": 0.65, "metro_stations": 0.35}
RAW_CATEGORIES = ["schools", "hospitals", "parks", "bus_stops", "metro_stations"]
CATEGORIES = ["schools", "hospitals", "parks", "transport"]

# --- Growth Pressure --------------------------------------------------------
GROWTH_WEIGHTS = {"density_headroom": 0.70, "peripherality": 0.30}
# Percentile window both indicators are scaled between (two-sided robust
# scaling — see module docstring).
SCALE_LOW_PCT, SCALE_HIGH_PCT = 5, 95
# City centre for the peripherality measure: Vidhana Soudha (lon, lat).
CITY_CENTRE_LONLAT = (77.5912, 12.9794)

# --- Population projection scenario ----------------------------------------
# Horizon for the projection. The 2011 census is the only ward-level population
# data that exists for Bengaluru, so the scenario runs from it rather than from
# an interpolated "today".
HORIZON_LABEL = "2011 census → 2035"
# Growth applied to the least and most growth-pressured ward respectively.
# 0% floor: Bengaluru's saturated core wards have been flat to declining as
# residents move outward. 120% ceiling: the fastest-growing peripheral wards
# (Bellandur, Varthur, Kadugodi) have more than doubled since 2011.
GROWTH_PCT_MIN = 0.00
GROWTH_PCT_MAX = 1.20

# --- Risk blend -------------------------------------------------------------
RISK_WEIGHTS = {"projected_shortfall": 0.60, "service_erosion": 0.40}

# Risk bands. Deliberately NOT the 20-point equal-interval bins the other
# scores use: risk is compressed into roughly 39-82 by construction (every
# ward's per-capita service level falls when its population grows, so nothing
# lands near 0), and equal-interval bins would put 80% of wards in two colours.
# These edges split the actual distribution into five usable classes.
RISK_BAND_EDGES = [40, 50, 60, 70]
RISK_BAND_LABELS = ["Low", "Moderate", "Elevated", "High", "Very high"]

# --- Flag thresholds --------------------------------------------------------
# Percentile cutoffs, in the same spirit as compute_anomalies.py's z-scores:
# "notably unusual relative to peers", not a formal significance test.
FLAG_TOP_PCT = 80      # "among the fastest/steepest fifth of wards"
FLAG_BOTTOM_PCT = 20   # "among the worst-served fifth of wards"
# A category only counts as a growth-driven shortfall if the ward actually
# loses meaningful ground in it — otherwise it's a chronic gap (which the
# Accessibility Score already reports), not a Foresight finding.
CATEGORY_LOSS_MIN_POINTS = 5.0

_to_utm = Transformer.from_crs("EPSG:4326", "EPSG:32643", always_xy=True).transform


def scale_between_percentiles(values: np.ndarray, *, invert: bool = False) -> np.ndarray:
    """Scale to 0-100 linearly between the 5th and 95th percentile, clipped.

    Two-sided version of compute_accessibility.robust_score: that one anchors
    at zero because a facility rate of 0 is genuinely "none", whereas neither
    population density nor distance-from-centre has a meaningful zero, so both
    ends need a data-driven anchor.
    """
    low, high = np.percentile(values, [SCALE_LOW_PCT, SCALE_HIGH_PCT])
    if high <= low:
        return np.full_like(values, 50.0, dtype=float)
    scaled = (values - low) / (high - low) * 100.0
    if invert:
        scaled = 100.0 - scaled
    return np.clip(scaled, 0.0, 100.0)


def load_ward_geometry() -> pd.DataFrame:
    """Ward area (sq km) and centroid distance from the city centre (km).

    Area is computed from the geometry in UTM 43N, NOT read from the boundary
    file's AREA_SQ_KM field — that field has at least one garbage value (ward
    164 Vidyapeeta is listed at 34,535 sq km against a true 1.24), which would
    hand that ward an absurd density headroom.
    """
    geojson = json.loads(BOUNDARIES_PATH.read_text())
    centre = Point(*_to_utm(*CITY_CENTRE_LONLAT))
    rows = []
    for feature in geojson["features"]:
        props = feature["properties"]
        if props.get("WARD_NO") is None:
            continue
        geom_utm = shp_transform(_to_utm, shape(feature["geometry"]))
        rows.append({
            "ward_no": int(props["WARD_NO"]),
            "area_sq_km": geom_utm.area / 1e6,
            "centre_distance_km": geom_utm.centroid.distance(centre) / 1000.0,
        })
    return pd.DataFrame(rows)


def _effective_counts(df: pd.DataFrame, category: str) -> pd.Series:
    """Buffer-weighted facility count for a category, as compute_accessibility
    computed it (within + 0.5 * nearby)."""
    return df[f"{category}_within"] + BUFFER_WEIGHT * df[f"{category}_nearby"]


def _score_from_rate(rate: pd.Series, cap: float) -> pd.Series:
    if cap <= 0:
        return pd.Series(np.zeros(len(rate)), index=rate.index)
    return np.clip(rate / cap * 100.0, 0.0, 100.0)


def _check_reconstruction(df: pd.DataFrame, caps: dict[str, float]) -> None:
    """Fail loudly if we can't reproduce the published accessibility scores.

    The projection re-derives each score from the counts + caps rather than
    scaling the published number, so it inherits compute_accessibility.py's
    methodology by assumption. This asserts that assumption on every run: if
    the weights, buffer weight, or scaling there ever change, this raises
    instead of quietly writing a projection built on the old formula.
    """
    tolerance = 0.05  # the CSV rounds per_10k to 3dp and scores to 2dp
    worst = 0.0
    for cat in RAW_CATEGORIES:
        rate = _effective_counts(df, cat) / df["population"] * 10_000
        rebuilt = _score_from_rate(rate, caps[cat])
        worst = max(worst, float(np.abs(rebuilt - df[f"{cat}_score"]).max()))
    transport = sum(TRANSPORT_WEIGHTS[m] * df[f"{m}_score"] for m in TRANSPORT_WEIGHTS)
    worst = max(worst, float(np.abs(transport - df["transport_score"]).max()))
    overall = sum(CATEGORY_WEIGHTS[c] * df[f"{c}_score"] for c in CATEGORIES)
    worst = max(worst, float(np.abs(overall - df["accessibility_score"]).max()))
    if worst > tolerance:
        raise SystemExit(
            f"Cannot reproduce accessibility_scores.csv from its own counts "
            f"(max score difference {worst:.3f} > {tolerance}). "
            f"scripts/compute_accessibility.py's methodology has changed — update the "
            f"constants mirrored at the top of this script before trusting the projection."
        )
    print(f"Reconstruction check OK (max score difference {worst:.4f}).")


def project_accessibility(df: pd.DataFrame, caps: dict[str, float]) -> pd.DataFrame:
    """Per-category and overall accessibility under the projected population."""
    out = pd.DataFrame(index=df.index)
    for cat in RAW_CATEGORIES:
        rate = _effective_counts(df, cat) / df["projected_population"] * 10_000
        out[f"projected_{cat}_per_10k"] = rate.round(3)
        out[f"projected_{cat}_score"] = _score_from_rate(rate, caps[cat]).round(2)
    out["projected_transport_score"] = sum(
        TRANSPORT_WEIGHTS[m] * out[f"projected_{m}_score"] for m in TRANSPORT_WEIGHTS
    ).round(2)
    out["projected_accessibility_score"] = sum(
        CATEGORY_WEIGHTS[c] * out[f"projected_{c}_score"] for c in CATEGORIES
    ).round(2)
    return out


def build_flags(df: pd.DataFrame) -> tuple[pd.Series, dict]:
    """Per-ward flag list, plus the thresholds used (printed for the record).

    Each check is one-directional — only the concerning side triggers, same as
    compute_anomalies.py. A ward with room to spare isn't a Foresight finding.
    """
    growth_cut = df["growth_pressure"].quantile(FLAG_TOP_PCT / 100)
    erosion_cut = df["service_erosion"].quantile(FLAG_TOP_PCT / 100)
    shortfall_cut = df["projected_accessibility_score"].quantile(FLAG_BOTTOM_PCT / 100)
    current_median = df["accessibility_score"].median()
    projected_median = df["projected_accessibility_score"].median()

    checks = {
        "rapid_growth": df["growth_pressure"] >= growth_cut,
        "steep_erosion": df["service_erosion"] >= erosion_cut,
        "projected_shortfall": df["projected_accessibility_score"] <= shortfall_cut,
        # The signature Foresight flag: comfortably mid-pack today, below the
        # pack once growth lands. Both sides are compared against their OWN
        # distribution's median — every ward's projected score falls, so
        # measuring the projection against today's median would flag 77 wards
        # and be useless as a worklist.
        "slips_behind": (
            (df["accessibility_score"] >= current_median)
            & (df["projected_accessibility_score"] < projected_median)
        ),
    }
    category_cuts = {}
    for cat in CATEGORIES:
        projected = df[f"projected_{cat}_score"]
        cut = projected.quantile(FLAG_BOTTOM_PCT / 100)
        category_cuts[cat] = cut
        loss = df[f"{cat}_score"] - projected
        checks[f"{cat}_shortfall"] = (projected <= cut) & (loss >= CATEGORY_LOSS_MIN_POINTS)

    flags = pd.Series([[] for _ in range(len(df))], index=df.index)
    for name, mask in checks.items():
        for i in df.index[mask]:
            flags[i] = flags[i] + [name]

    thresholds = {
        "growth_pressure_p80": round(float(growth_cut), 2),
        "service_erosion_p80": round(float(erosion_cut), 2),
        "projected_accessibility_p20": round(float(shortfall_cut), 2),
        "current_accessibility_median": round(float(current_median), 2),
        "projected_accessibility_median": round(float(projected_median), 2),
        "category_projected_p20": {k: round(float(v), 2) for k, v in category_cuts.items()},
        "counts": {name: int(mask.sum()) for name, mask in checks.items()},
    }
    return flags.map(lambda f: ";".join(f)), thresholds


def main() -> None:
    access = pd.read_csv(ACCESSIBILITY_PATH)
    geometry = load_ward_geometry()
    df = access.merge(geometry, on="ward_no", how="left")
    if df["area_sq_km"].isna().any():
        missing = df.loc[df["area_sq_km"].isna(), "ward_no"].tolist()
        raise SystemExit(f"No boundary geometry for ward(s) {missing}")

    # P95 caps, recomputed exactly as compute_accessibility.robust_score does,
    # off the per-10k rates that script already wrote to the CSV.
    caps = {cat: float(np.percentile(df[f"{cat}_per_10k"], P95_CAP)) for cat in RAW_CATEGORIES}
    _check_reconstruction(df, caps)

    # --- 1. Growth Pressure ---
    df["population_density"] = (df["population"] / df["area_sq_km"]).round(1)
    df["density_headroom_score"] = scale_between_percentiles(
        np.log10(df["population_density"].to_numpy()), invert=True
    ).round(2)
    df["peripherality_score"] = scale_between_percentiles(
        df["centre_distance_km"].to_numpy()
    ).round(2)
    df["centre_distance_km"] = df["centre_distance_km"].round(2)
    df["area_sq_km"] = df["area_sq_km"].round(3)
    df["growth_pressure"] = (
        GROWTH_WEIGHTS["density_headroom"] * df["density_headroom_score"]
        + GROWTH_WEIGHTS["peripherality"] * df["peripherality_score"]
    ).round(2)

    # --- 2. Population projection ---
    df["projected_growth_pct"] = (
        (GROWTH_PCT_MIN + (GROWTH_PCT_MAX - GROWTH_PCT_MIN) * df["growth_pressure"] / 100.0) * 100
    ).round(1)
    df["projected_population"] = (
        df["population"] * (1 + df["projected_growth_pct"] / 100.0)
    ).round().astype(int)

    # --- 3. Projected accessibility ---
    df = pd.concat([df, project_accessibility(df, caps)], axis=1)
    df["service_erosion"] = (df["accessibility_score"] - df["projected_accessibility_score"]).round(2)

    # --- 4. Infrastructure Risk ---
    df["projected_shortfall_score"] = (100.0 - df["projected_accessibility_score"]).round(2)
    erosion_cap = float(np.percentile(df["service_erosion"], P95_CAP))
    df["service_erosion_score"] = np.clip(
        df["service_erosion"] / erosion_cap * 100.0, 0.0, 100.0
    ).round(2)
    df["infrastructure_risk"] = (
        RISK_WEIGHTS["projected_shortfall"] * df["projected_shortfall_score"]
        + RISK_WEIGHTS["service_erosion"] * df["service_erosion_score"]
    ).round(2)
    df["risk_band"] = pd.cut(
        df["infrastructure_risk"],
        bins=[-np.inf, *RISK_BAND_EDGES, np.inf],
        labels=RISK_BAND_LABELS,
    ).astype(str)

    # --- 5. Flags ---
    df["flags"], thresholds = build_flags(df)

    columns = [
        "ward_no", "ward_name", "population",
        "area_sq_km", "population_density", "centre_distance_km",
        "density_headroom_score", "peripherality_score", "growth_pressure",
        "projected_growth_pct", "projected_population",
        "accessibility_score", "projected_accessibility_score",
        "service_erosion", "service_erosion_score", "projected_shortfall_score",
        "infrastructure_risk", "risk_band", "flags",
    ]
    for cat in CATEGORIES:
        columns += [f"{cat}_score", f"projected_{cat}_score"]
    out = df[columns].sort_values("ward_no").reset_index(drop=True)

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(OUT_PATH, index=False)

    thresholds["scenario"] = {
        "horizon": HORIZON_LABEL,
        "growth_pct_min": GROWTH_PCT_MIN * 100,
        "growth_pct_max": GROWTH_PCT_MAX * 100,
        "citywide_population": int(out["population"].sum()),
        "citywide_projected_population": int(out["projected_population"].sum()),
        "citywide_growth_pct": round(
            (out["projected_population"].sum() / out["population"].sum() - 1) * 100, 1
        ),
    }
    THRESHOLDS_PATH.write_text(json.dumps(thresholds, indent=2) + "\n")

    # --- Report, so a run is auditable from its own output ---
    total_now, total_proj = out["population"].sum(), out["projected_population"].sum()
    print(f"\nScenario ({HORIZON_LABEL}): ward growth {GROWTH_PCT_MIN:.0%}-{GROWTH_PCT_MAX:.0%} "
          f"by growth pressure.")
    print(f"  Citywide {total_now:,} -> {total_proj:,} ({total_proj / total_now - 1:+.1%} overall).")
    print(f"  Erosion P95 cap: {erosion_cap:.2f} score points.")
    for col in ["growth_pressure", "projected_accessibility_score", "service_erosion", "infrastructure_risk"]:
        s = out[col]
        print(f"  {col:32s} min={s.min():6.1f} med={s.median():6.1f} max={s.max():6.1f}")
    print("\nRisk bands:")
    for label in RISK_BAND_LABELS:
        print(f"  {label:10s} {int((out['risk_band'] == label).sum()):3d}")
    print("\nFlag thresholds:", json.dumps(thresholds, indent=2))
    flagged = out[out["flags"] != ""]
    print(f"\n{len(flagged)} of {len(out)} wards carry at least one flag.")
    print("\nHighest risk:")
    print(out.nlargest(10, "infrastructure_risk")[
        ["ward_no", "ward_name", "growth_pressure", "accessibility_score",
         "projected_accessibility_score", "infrastructure_risk", "risk_band"]
    ].to_string(index=False))
    print("\nLowest risk:")
    print(out.nsmallest(5, "infrastructure_risk")[
        ["ward_no", "ward_name", "growth_pressure", "accessibility_score",
         "projected_accessibility_score", "infrastructure_risk", "risk_band"]
    ].to_string(index=False))
    print(f"\nWrote {len(out)} wards to {OUT_PATH}")


if __name__ == "__main__":
    main()
