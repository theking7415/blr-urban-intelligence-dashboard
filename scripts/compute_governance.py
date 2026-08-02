"""
Computes the per-ward Governance Score (0-100) from BBMP grievance data.

Follows the algorithm in README.md § Scoring methodology (Resolution Rate 40%
/ Complaint Volume 30% / Trend Direction 30%), with the specific, documented
choices below made to keep the score fair and consistent with how
scripts/compute_accessibility.py scores Accessibility:

1. Status classification.
   Status values in the raw data: Closed, Resolved, Long Term Solution
   (treated as resolved), Registered, In Progress, ReOpen (treated as
   unresolved/pending), and Rejected, Non Relevant (invalid or duplicate
   complaints — not a genuine service failure, so excluded from the
   Resolution Rate denominator entirely rather than counted either way).

2. Ward matching and exclusion.
   Grievance rows carry `ward_name_matched` (fuzzy-matched to the 198-ward
   boundary file's WARD_NAME — see data/processed/ward_name_mapping.csv).
   Rows with no match (`Someshwara`, `Subedarapalya`, and the 2025-only
   `NON Ward` artifact) are dropped before per-ward aggregation, same as
   Accessibility — these wards get no Governance row and are excluded from
   ward-level scoring (still counted in citywide totals via
   /api/grievances/summary).

3. Complaint Volume direction and scaling.
   More complaints per capita signals more infrastructure/service strain, so
   *lower* volume scores higher — inverted from Accessibility's "more is
   better" facility counts. Scaled with the same P95-percentile robust_score
   as Accessibility (robust to a handful of high-volume outlier wards), then
   inverted: volume_score = 100 - robust_score(complaints_per_10k).

4. Trend Direction window.
   "Past 6 months" (README) = the most recent 6 months of data vs. the
   preceding 6 months, computed off the dataset's own max date (not
   hardcoded, so this script keeps working as new data is merged in).
   Trend is the percent change in complaint *volume* (count, not
   resolution rate) between those two windows, clipped to +/-50% and
   linearly mapped to 0-100 with 50 = flat (no change) — fewer complaints
   recently than before scores higher (improving), more scores lower
   (worsening), consistent with Complaint Volume's "more complaints =
   more strain" direction. Wards with zero complaints in either window
   (no base to compare against) get a neutral 50.

5. No percentile scaling on Resolution Rate.
   Unlike Accessibility's unbounded per-10k facility rates, resolution rate
   is already a bounded 0-1 fraction, so resolution_score is simply
   resolution_rate * 100 - no percentile capping needed.

6. Category weights (per README): Resolution Rate 40%, Complaint Volume 30%,
   Trend Direction 30%.

All intermediate values (raw counts, rates, both trend windows) are written
to the output CSV, not just the headline score, so the score is fully
auditable - nothing is hidden behind the final number.

Output: data/processed/governance_scores.csv (one row per scored ward).

Run with: .venv/bin/python scripts/compute_governance.py
"""
from pathlib import Path

import json

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
BOUNDARIES_PATH = ROOT / "data/boundaries/198wards.geojson"
GRIEVANCES_PATH = ROOT / "data/processed/grievances_merged.parquet"
OUT_PATH = ROOT / "data/processed/governance_scores.csv"

RESOLVED_STATUSES = {"Closed", "Resolved", "Long Term Solution"}
EXCLUDED_STATUSES = {"Rejected", "Non Relevant"}

# Robust-scaling cap for Complaint Volume: rate is normalised against this
# percentile, not the max — same choice as Accessibility, for the same reason
# (a handful of low-population wards can post extreme per-capita rates).
P95_CAP = 95

# Trend percent-change in complaint volume beyond this magnitude is treated as
# maximally improving/worsening (clipped), so one erratic ward can't blow the
# 0-100 range.
TREND_CAP_PCT = 50.0

CATEGORY_WEIGHTS = {"resolution": 0.40, "volume": 0.30, "trend": 0.30}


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
            "population": float(props["POP_TOTAL"]),
        })
    return pd.DataFrame(rows)


def resolution_rate(df: pd.DataFrame) -> float:
    """Resolved / (all - rejected/non-relevant). NaN if nothing left to score."""
    scoreable = df[~df["status"].isin(EXCLUDED_STATUSES)]
    if len(scoreable) == 0:
        return float("nan")
    resolved = scoreable["status"].isin(RESOLVED_STATUSES).sum()
    return resolved / len(scoreable)


def robust_score(rate: np.ndarray) -> np.ndarray:
    """Scale a per-capita rate to 0-100 against its 95th percentile.

    rate 0 -> 0, rate >= p95 -> 100, linear between. Same shape as
    Accessibility's robust_score — see compute_accessibility.py.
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

    # Trend windows, anchored to the dataset's own most recent date.
    latest = grievances["grievance_date"].max()
    recent_start = latest - pd.DateOffset(months=6)
    prior_start = latest - pd.DateOffset(months=12)
    recent = grievances[grievances["grievance_date"] > recent_start]
    prior = grievances[
        (grievances["grievance_date"] > prior_start)
        & (grievances["grievance_date"] <= recent_start)
    ]

    records = []
    for ward_name, group in grievances.groupby("ward_name_matched"):
        total = len(group)
        scoreable = group[~group["status"].isin(EXCLUDED_STATUSES)]
        resolved = scoreable["status"].isin(RESOLVED_STATUSES).sum()
        rate = resolution_rate(group)

        recent_count = len(recent[recent["ward_name_matched"] == ward_name])
        prior_count = len(prior[prior["ward_name_matched"] == ward_name])
        if recent_count == 0 or prior_count == 0:
            trend_delta_pct = 0.0  # no base to compare against -> treat as flat
        else:
            trend_delta_pct = (recent_count - prior_count) / prior_count * 100.0

        records.append({
            "ward_name": ward_name,
            "total_complaints": total,
            "resolved_complaints": int(resolved),
            "excluded_complaints": int(total - len(scoreable)),
            "resolution_rate": rate,
            "recent_complaints": recent_count,
            "prior_complaints": prior_count,
            "trend_delta_pct": trend_delta_pct,
        })

    df = pd.DataFrame(records).merge(wards, on="ward_name", how="inner")

    df["complaints_per_10k"] = df["total_complaints"] / df["population"] * 10_000
    df["resolution_score"] = (df["resolution_rate"] * 100.0).round(2)
    df["volume_score"] = (100.0 - robust_score(df["complaints_per_10k"].to_numpy())).round(2)
    df["trend_score"] = (
        50.0 - np.clip(df["trend_delta_pct"], -TREND_CAP_PCT, TREND_CAP_PCT) / TREND_CAP_PCT * 50.0
    ).round(2)

    df["governance_score"] = (
        CATEGORY_WEIGHTS["resolution"] * df["resolution_score"]
        + CATEGORY_WEIGHTS["volume"] * df["volume_score"]
        + CATEGORY_WEIGHTS["trend"] * df["trend_score"]
    ).round(2)

    df["resolution_rate"] = df["resolution_rate"].round(4)
    df["trend_delta_pct"] = df["trend_delta_pct"].round(2)
    df["complaints_per_10k"] = df["complaints_per_10k"].round(3)

    df = df[[
        "ward_no", "ward_name", "population",
        "total_complaints", "resolved_complaints", "excluded_complaints",
        "resolution_rate", "resolution_score",
        "complaints_per_10k", "volume_score",
        "recent_complaints", "prior_complaints", "trend_delta_pct", "trend_score",
        "governance_score",
    ]].sort_values("ward_no").reset_index(drop=True)

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT_PATH, index=False)

    s = df["governance_score"]
    print(f"Trend windows: recent > {recent_start.date()}, prior {prior_start.date()}-{recent_start.date()}, latest={latest.date()}")
    print(f"Governance score  min={s.min():.1f}  median={s.median():.1f}  "
          f"mean={s.mean():.1f}  max={s.max():.1f}")
    print("Worst governed:", df.nsmallest(3, "governance_score")[["ward_no", "ward_name", "governance_score"]].to_dict("records"))
    print("Best governed: ", df.nlargest(3, "governance_score")[["ward_no", "ward_name", "governance_score"]].to_dict("records"))
    print(f"\nWrote {len(df)} wards to {OUT_PATH}")


if __name__ == "__main__":
    main()
