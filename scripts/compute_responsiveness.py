"""
Computes the per-ward Responsiveness Score (0-100) from BBMP grievance data.

    Responsiveness = 0.40 x Complaint Backlog + 0.30 x Complaint Volume + 0.30 x Trend

Complaint Backlog and Trend are defined in scripts/grievance_metrics.py
(shared with compute_departments.py), along with the full reasoning and the
validation behind them. In short:

- Complaint Backlog (replaced Resolution Rate, 2026-11-11): how many of the
  ward's complaints older than 90 days are still open, relative to what's
  normal citywide for complaints of the same category filed in the same
  quarter. Score 50 = as expected; +/-25 per halving/doubling.
- Trend (redefined 2026-11-11): year-on-year change in complaint count,
  relative to the citywide change. 50 = moving with the city.

Complaint Volume is unchanged: complaints per 10,000 residents (2011 Census -
backend/population.py; before 2026-11-11 this was unknowingly the 2001 Census),
scaled 0-100 against the 95th-percentile ward (same robust_score shape as
Accessibility), then inverted so fewer complaints per capita scores higher.

Ward matching: rows with no `ward_name_matched` (Someshwara, Subedarapalya,
the 2025-only `NON Ward`) are dropped, so those wards get no Responsiveness row.
Only 195 of 198 wards are scored - 3 more (Kadu Malleshwar Ward, Shivanagara,
Atturu) never appear in the grievance data at all.

All intermediate values are written to the output CSV, so the score is fully
auditable - nothing is hidden behind the final number.

Output: data/processed/responsiveness_scores.csv (one row per scored ward).

Run with: .venv/bin/python scripts/compute_responsiveness.py
"""
from pathlib import Path

import json
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from grievance_metrics import EXCLUDED_STATUSES, backlog_table, trend_table  # noqa: E402
from backend.population import population  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
BOUNDARIES_PATH = ROOT / "data/boundaries/198wards.geojson"
GRIEVANCES_PATH = ROOT / "data/processed/grievances_merged.parquet"
OUT_PATH = ROOT / "data/processed/responsiveness_scores.csv"

# Robust-scaling cap for Complaint Volume: rate is normalised against this
# percentile, not the max - same choice as Accessibility, for the same reason
# (a handful of low-population wards can post extreme per-capita rates).
P95_CAP = 95

CATEGORY_WEIGHTS = {"backlog": 0.40, "volume": 0.30, "trend": 0.30}


def load_ward_populations() -> pd.DataFrame:
    """ward_no, ward_name, population for every named ward in the boundary file."""
    geojson = json.loads(BOUNDARIES_PATH.read_text())
    rows = []
    for feature in geojson["features"]:
        props = feature["properties"]
        if props.get("WARD_NO") is None:
            continue
        rows.append({
            "ward_no": int(props["WARD_NO"]),
            "ward_name": props.get("WARD_NAME"),
            "population": float(population(int(props["WARD_NO"]))),
        })
    return pd.DataFrame(rows)


def robust_score(rate: np.ndarray) -> np.ndarray:
    """Scale a per-capita rate to 0-100 against its 95th percentile.

    rate 0 -> 0, rate >= p95 -> 100, linear between. Same shape as
    Accessibility's robust_score - see compute_accessibility.py.
    """
    cap = np.percentile(rate, P95_CAP)
    if cap <= 0:
        return np.zeros_like(rate)
    return np.clip(rate / cap * 100.0, 0.0, 100.0)


def main() -> None:
    wards = load_ward_populations()
    grievances = pd.read_parquet(GRIEVANCES_PATH)

    # Drop rows with no matched ward (Someshwara, Subedarapalya, NON Ward).
    grievances = grievances[grievances["ward_name_matched"].notna()]
    grievances = grievances[grievances["ward_name_matched"] != ""]

    key = "ward_name_matched"
    counts = grievances.groupby(key).agg(
        total_complaints=("status", "size"),
        excluded_complaints=("status", lambda s: int(s.isin(EXCLUDED_STATUSES).sum())),
    )
    backlog, backlog_cutoff = backlog_table(grievances, key, adjust_for_category=True)
    trend, trend_meta = trend_table(grievances, key)

    df = (
        counts.join(backlog).join(trend)
        .rename_axis("ward_name").reset_index()
        .merge(wards, on="ward_name", how="inner")
    )
    df[["recent_complaints", "prior_complaints"]] = df[["recent_complaints", "prior_complaints"]].fillna(0).astype(int)
    df["trend_score"] = df["trend_score"].fillna(50.0)

    df["complaints_per_10k"] = df["total_complaints"] / df["population"] * 10_000
    df["volume_score"] = 100.0 - robust_score(df["complaints_per_10k"].to_numpy())

    df["responsiveness_score"] = (
        CATEGORY_WEIGHTS["backlog"] * df["backlog_score"]
        + CATEGORY_WEIGHTS["volume"] * df["volume_score"]
        + CATEGORY_WEIGHTS["trend"] * df["trend_score"]
    )

    for col, nd in {
        "backlog_rate": 4, "backlog_expected_rate": 4, "backlog_ratio": 3,
        "complaints_per_10k": 3, "trend_delta_pct": 2, "relative_trend_pct": 2, "trend_city_change_pct": 2,
        "backlog_score": 2, "volume_score": 2, "trend_score": 2, "responsiveness_score": 2,
    }.items():
        df[col] = df[col].round(nd)

    df = df[[
        "ward_no", "ward_name", "population",
        "total_complaints", "excluded_complaints",
        "backlog_eligible", "backlog_open", "backlog_rate", "backlog_expected_rate",
        "backlog_ratio", "backlog_score",
        "complaints_per_10k", "volume_score",
        "recent_complaints", "prior_complaints", "trend_delta_pct", "relative_trend_pct", "trend_city_change_pct",
        "trend_score",
        "responsiveness_score",
    ]].sort_values("ward_no").reset_index(drop=True)

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT_PATH, index=False)

    s = df["responsiveness_score"]
    print(f"Backlog: complaints filed on or before {backlog_cutoff.date()} (>= 90 days old)")
    print(f"Trend windows: recent {trend_meta['recent_start'].date()}..{trend_meta['latest'].date()}, "
          f"prior {trend_meta['prior_start'].date()}..{trend_meta['recent_start'].date()}; "
          f"citywide change {trend_meta['city_change_pct']:+.1f}%")
    for c in ["backlog_score", "volume_score", "trend_score"]:
        print(f"  {c:14s} p5={df[c].quantile(.05):5.1f} median={df[c].median():5.1f} p95={df[c].quantile(.95):5.1f}")
    print(f"Responsiveness score  min={s.min():.1f}  median={s.median():.1f}  "
          f"mean={s.mean():.1f}  max={s.max():.1f}")
    print("Least responsive:", df.nsmallest(3, "responsiveness_score")[["ward_no", "ward_name", "responsiveness_score"]].to_dict("records"))
    print("Most responsive:", df.nlargest(3, "responsiveness_score")[["ward_no", "ward_name", "responsiveness_score"]].to_dict("records"))
    print(f"\nWrote {len(df)} wards to {OUT_PATH}")


if __name__ == "__main__":
    main()
