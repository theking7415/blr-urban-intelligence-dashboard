"""
Computes per-department performance rankings (0-100 Department Score) from
BBMP grievance data, for the /departments page (README § Website structure —
"Department performance rankings from governance data").

Same three-component shape as scripts/compute_governance.py (Resolution Rate
40% / Volume 30% / Trend Direction 30%), just grouped by `category` (BBMP
department, e.g. "Electrical", "Road Maintenance(Engg)") instead of by ward.
Kept as a close mirror of the governance script rather than a new formula, so
"department performance" and "ward governance" read as the same underlying
methodology applied at two different levels of the same data - the whole
point of both being called out under one Governance Score in README.md.

Differences from the ward-level script, and why:

1. No population denominator. Departments aren't geographic, so there's no
   per-10k-residents normalisation to apply. Volume is instead each
   department's share of citywide complaints, scaled the same way
   (P95-percentile robust_score, then inverted so a smaller share scores
   higher) - "volume" still means "how much this department has going on
   relative to its peers", it's just relative-to-citywide-total instead of
   relative-to-population.

2. Trend is complaint-volume percent change (recent 6mo vs prior 6mo), same
   definition and same +/-50% cap as compute_governance.py's trend metric -
   see that script's docstring for why volume (not resolution rate) is what
   trend measures.

3. No ward exclusion step. Every department that appears in the grievance
   data gets a row - there's no equivalent of the ward-matching drop here.

Output: data/processed/department_scores.csv (one row per department).

Run with: .venv/bin/python scripts/compute_departments.py
"""
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
GRIEVANCES_PATH = ROOT / "data/processed/grievances_merged.parquet"
OUT_PATH = ROOT / "data/processed/department_scores.csv"

RESOLVED_STATUSES = {"Closed", "Resolved", "Long Term Solution"}
EXCLUDED_STATUSES = {"Rejected", "Non Relevant"}

P95_CAP = 95
TREND_CAP_PCT = 50.0
CATEGORY_WEIGHTS = {"resolution": 0.40, "volume": 0.30, "trend": 0.30}


def resolution_rate(df: pd.DataFrame) -> float:
    scoreable = df[~df["status"].isin(EXCLUDED_STATUSES)]
    if len(scoreable) == 0:
        return float("nan")
    resolved = scoreable["status"].isin(RESOLVED_STATUSES).sum()
    return resolved / len(scoreable)


def robust_score(rate: np.ndarray) -> np.ndarray:
    """Same shape as compute_governance.py's robust_score - scale to 0-100
    against the 95th percentile rather than the max, so one outlier
    department can't compress everyone else's score toward zero."""
    cap = np.percentile(rate, P95_CAP)
    if cap <= 0:
        return np.zeros_like(rate)
    return np.clip(rate / cap * 100.0, 0.0, 100.0)


def main() -> None:
    grievances = pd.read_parquet(GRIEVANCES_PATH)
    grievances = grievances[grievances["category"].notna()]

    latest = grievances["grievance_date"].max()
    recent_start = latest - pd.DateOffset(months=6)
    prior_start = latest - pd.DateOffset(months=12)
    recent = grievances[grievances["grievance_date"] > recent_start]
    prior = grievances[
        (grievances["grievance_date"] > prior_start)
        & (grievances["grievance_date"] <= recent_start)
    ]

    records = []
    for category, group in grievances.groupby("category"):
        total = len(group)
        scoreable = group[~group["status"].isin(EXCLUDED_STATUSES)]
        resolved = scoreable["status"].isin(RESOLVED_STATUSES).sum()
        rate = resolution_rate(group)

        recent_count = len(recent[recent["category"] == category])
        prior_count = len(prior[prior["category"] == category])
        if recent_count == 0 or prior_count == 0:
            trend_delta_pct = 0.0
        else:
            trend_delta_pct = (recent_count - prior_count) / prior_count * 100.0

        records.append({
            "department": category,
            "total_complaints": total,
            "resolved_complaints": int(resolved),
            "excluded_complaints": int(total - len(scoreable)),
            "resolution_rate": rate,
            "recent_complaints": recent_count,
            "prior_complaints": prior_count,
            "trend_delta_pct": trend_delta_pct,
        })

    df = pd.DataFrame(records)

    df["complaint_share_pct"] = (df["total_complaints"] / df["total_complaints"].sum() * 100.0)
    df["resolution_score"] = (df["resolution_rate"] * 100.0).round(2)
    df["volume_score"] = (100.0 - robust_score(df["complaint_share_pct"].to_numpy())).round(2)
    df["trend_score"] = (
        50.0 - np.clip(df["trend_delta_pct"], -TREND_CAP_PCT, TREND_CAP_PCT) / TREND_CAP_PCT * 50.0
    ).round(2)

    df["department_score"] = (
        CATEGORY_WEIGHTS["resolution"] * df["resolution_score"]
        + CATEGORY_WEIGHTS["volume"] * df["volume_score"]
        + CATEGORY_WEIGHTS["trend"] * df["trend_score"]
    ).round(2)

    df["resolution_rate"] = df["resolution_rate"].round(4)
    df["trend_delta_pct"] = df["trend_delta_pct"].round(2)
    df["complaint_share_pct"] = df["complaint_share_pct"].round(3)

    df = df[[
        "department",
        "total_complaints", "resolved_complaints", "excluded_complaints",
        "resolution_rate", "resolution_score",
        "complaint_share_pct", "volume_score",
        "recent_complaints", "prior_complaints", "trend_delta_pct", "trend_score",
        "department_score",
    ]].sort_values("department_score", ascending=False).reset_index(drop=True)

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT_PATH, index=False)

    print(f"Trend windows: recent > {recent_start.date()}, prior {prior_start.date()}-{recent_start.date()}, latest={latest.date()}")
    print(f"Department score  min={df['department_score'].min():.1f}  median={df['department_score'].median():.1f}  max={df['department_score'].max():.1f}")
    print("Best performing:", df.nlargest(3, "department_score")[["department", "department_score"]].to_dict("records"))
    print("Worst performing:", df.nsmallest(3, "department_score")[["department", "department_score"]].to_dict("records"))
    print(f"\nWrote {len(df)} departments to {OUT_PATH}")


if __name__ == "__main__":
    main()
