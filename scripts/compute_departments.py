"""
Computes per-department performance rankings (0-100 Department Score) from
BBMP grievance data, for the /departments page (README § Website structure -
"Department performance rankings from responsiveness data").

    Department = 0.60 x Complaint Backlog + 0.40 x Trend

Complaint Backlog and Trend come from scripts/grievance_metrics.py (shared
with compute_responsiveness.py) - see that file for definitions and validation.

Decisions specific to departments (revised 2026-11-11):

1. Volume is shown, not scored. A department's share of all complaints
   mostly measures how common its kind of problem is (roads and garbage will
   always dominate), not how well it performs - Electrical had 284k
   complaints and one of the best backlogs (0.4% still open), but lost
   points for being busy. The two remaining weights keep their old 40:30
   proportion, rounded to 60/40. `complaint_share_pct` stays in the output
   as context.

2. Backlog is adjusted for filing quarter only, not category - the category
   *is* the department here, so adjusting for it would erase exactly the
   difference being measured.

3. Not every category is a department, so not every row is ranked.
   `ranking_status` is one of:
     ranked          - a real department with enough complaints to judge.
     not_department  - NOT_DEPARTMENTS below: a catch-all intake bucket or a
                       time-limited campaign. Ranking these as if they were
                       departments that perform badly was misleading; the
                       page shows them as a separate callout instead.
     too_few         - fewer than MIN_RANKED_ELIGIBLE complaints old enough
                       to judge the backlog. Shrinkage already keeps their
                       scores near the middle, but a rank position would
                       still claim more than the data supports.
   Scores are still computed for every row (and written out) so nothing is
   hidden; only the ranking is withheld.

4. Each row lists what the department actually handles (top complaint types)
   and where its backlog is concentrated (which complaint types are stuck
   open), so a bare name like "Town Planning" means something to a reader.
   Sub-category names are lightly cleaned (whitespace, trailing full stops,
   case-insensitive merge of e.g. "others"/"Others").

Output: data/processed/department_scores.csv (one row per category).
`top_complaint_types` / `stuck_complaint_types` are JSON lists of
{"type": str, "count": int[, "open_share": float]}.

Run with: .venv/bin/python scripts/compute_departments.py
"""
from pathlib import Path

import json
import re
import sys

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from grievance_metrics import (  # noqa: E402
    BACKLOG_MIN_AGE_DAYS, EXCLUDED_STATUSES, OPEN_STATUSES, backlog_table, trend_table,
)

ROOT = Path(__file__).resolve().parent.parent
GRIEVANCES_PATH = ROOT / "data/processed/grievances_merged.parquet"
OUT_PATH = ROOT / "data/processed/department_scores.csv"

CATEGORY_WEIGHTS = {"backlog": 0.60, "trend": 0.40}
MIN_RANKED_ELIGIBLE = 100
TOP_TYPES = 3
MIN_OPEN_FOR_STUCK_TYPES = 5
HELPDESK_STAFF = "BBMP Whatsapp/Customer Support Representative"

# Categories that aren't a department, and why - checked against the data
# (sub-categories and the staff each complaint was assigned to) on 2026-11-11.
# "Call Center" and "BBMP Election Branch" looked like candidates too but are
# real: call-centre service complaints handled by a nodal officer, and voter-ID
# / electoral-roll complaints handled by Electoral Registration Officers.
NOT_DEPARTMENTS = {
    # (The page adds the help-desk share itself, from helpdesk_logged_share.)
    "Others": (
        "A catch-all for complaints that didn't fit any category, with no sub-categories of its own - "
        "so these complaints were never routed to a specific department."
    ),
    "CORONA COVID19": (
        "A time-limited category for pandemic complaints, almost all from 2020-21. It isn't a standing "
        "department, so a current ranking or trend wouldn't mean anything."
    ),
}


def clean_type(name) -> str:
    if not isinstance(name, str) or not name.strip():
        return "Unspecified"
    name = re.sub(r"\s+", " ", name).strip().rstrip(".").strip()
    return name[:1].upper() + name[1:]


def type_lists(grievances: pd.DataFrame, key: str) -> pd.DataFrame:
    """Per department: its most common complaint types, and the types its
    stale open backlog is concentrated in."""
    g = grievances.assign(type=grievances["sub_category"].map(clean_type))
    # Merge case variants ("others" / "Others") onto one label.
    g["type_key"] = g["type"].str.lower()
    label = g.groupby("type_key")["type"].agg(lambda s: s.value_counts().index[0])
    g["type"] = g["type_key"].map(label)

    cutoff = g["grievance_date"].max() - pd.Timedelta(days=BACKLOG_MIN_AGE_DAYS)
    eligible = g[~g["status"].isin(EXCLUDED_STATUSES) & (g["grievance_date"] <= cutoff)]
    eligible = eligible.assign(is_open=eligible["status"].isin(OPEN_STATUSES))

    rows = {}
    for dept, group in g.groupby(key):
        top = group["type"].value_counts().head(TOP_TYPES)
        el = eligible[eligible[key] == dept]
        stuck = []
        if el["is_open"].sum() >= MIN_OPEN_FOR_STUCK_TYPES:
            by_type = el.groupby("type")["is_open"].agg(["sum", "size"])
            by_type = by_type[by_type["sum"] > 0].sort_values("sum", ascending=False).head(TOP_TYPES)
            stuck = [
                {"type": t, "count": int(r["sum"]), "open_share": round(r["sum"] / r["size"], 4)}
                for t, r in by_type.iterrows()
            ]
        rows[dept] = {
            "top_complaint_types": json.dumps([{"type": t, "count": int(c)} for t, c in top.items()]),
            "stuck_complaint_types": json.dumps(stuck),
            "helpdesk_logged_share": round((group["staff_name"] == HELPDESK_STAFF).mean(), 4),
        }
    return pd.DataFrame.from_dict(rows, orient="index")


def main() -> None:
    grievances = pd.read_parquet(GRIEVANCES_PATH)
    grievances = grievances[grievances["category"].notna()]

    key = "category"
    counts = grievances.groupby(key).agg(
        total_complaints=("status", "size"),
        excluded_complaints=("status", lambda s: int(s.isin(EXCLUDED_STATUSES).sum())),
    )
    backlog, backlog_cutoff = backlog_table(grievances, key, adjust_for_category=False)
    trend, trend_meta = trend_table(grievances, key)

    df = (
        counts.join(backlog).join(trend).join(type_lists(grievances, key))
        .rename_axis("department").reset_index()
    )
    df[["recent_complaints", "prior_complaints"]] = df[["recent_complaints", "prior_complaints"]].fillna(0).astype(int)
    df["trend_score"] = df["trend_score"].fillna(50.0)
    df[["trend_delta_pct", "relative_trend_pct"]] = df[["trend_delta_pct", "relative_trend_pct"]].fillna(0.0)
    df["trend_city_change_pct"] = trend_meta["city_change_pct"]
    # A department with no complaints old enough to judge gets a neutral backlog.
    df["backlog_score"] = df["backlog_score"].fillna(50.0)
    df[["backlog_eligible", "backlog_open"]] = df[["backlog_eligible", "backlog_open"]].fillna(0).astype(int)
    df[["backlog_rate", "backlog_expected_rate", "backlog_ratio"]] = (
        df[["backlog_rate", "backlog_expected_rate", "backlog_ratio"]].fillna(0.0)
    )

    df["complaint_share_pct"] = df["total_complaints"] / df["total_complaints"].sum() * 100.0
    df["department_score"] = (
        CATEGORY_WEIGHTS["backlog"] * df["backlog_score"] + CATEGORY_WEIGHTS["trend"] * df["trend_score"]
    )

    df["ranking_status"] = "ranked"
    df.loc[df["backlog_eligible"] < MIN_RANKED_ELIGIBLE, "ranking_status"] = "too_few"
    df.loc[df["department"].isin(NOT_DEPARTMENTS), "ranking_status"] = "not_department"
    df["not_ranked_reason"] = df["department"].map(NOT_DEPARTMENTS).fillna("")
    too_few = df["ranking_status"] == "too_few"
    df.loc[too_few, "not_ranked_reason"] = df.loc[too_few, "backlog_eligible"].map(
        lambda n: f"Only {n} complaint{'' if n == 1 else 's'} filed more than 3 months ago, too few "
                  f"to judge fairly (at least {MIN_RANKED_ELIGIBLE} needed to rank)."
    )

    for col, nd in {
        "backlog_rate": 4, "backlog_expected_rate": 4, "backlog_ratio": 3,
        "complaint_share_pct": 3, "trend_delta_pct": 2, "relative_trend_pct": 2, "trend_city_change_pct": 2,
        "backlog_score": 2, "trend_score": 2, "department_score": 2,
    }.items():
        df[col] = df[col].round(nd)

    status_order = {"ranked": 0, "not_department": 1, "too_few": 2}
    df = (
        df.assign(_order=df["ranking_status"].map(status_order))
        .sort_values(["_order", "department_score"], ascending=[True, False])
    )
    df = df[[
        "department", "ranking_status", "not_ranked_reason", "department_score",
        "total_complaints", "excluded_complaints", "complaint_share_pct", "helpdesk_logged_share",
        "backlog_eligible", "backlog_open", "backlog_rate", "backlog_expected_rate", "backlog_ratio", "backlog_score",
        "recent_complaints", "prior_complaints", "trend_delta_pct", "relative_trend_pct", "trend_city_change_pct",
        "trend_score",
        "top_complaint_types", "stuck_complaint_types",
    ]].reset_index(drop=True)

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT_PATH, index=False)

    print(f"Backlog: complaints filed on or before {backlog_cutoff.date()}; "
          f"trend citywide change {trend_meta['city_change_pct']:+.1f}%")
    print(df[["department", "ranking_status", "backlog_open", "backlog_eligible", "backlog_score",
              "relative_trend_pct", "trend_score", "department_score"]].to_string(index=False))
    print(f"\nWrote {len(df)} categories ({(df['ranking_status'] == 'ranked').sum()} ranked) to {OUT_PATH}")


if __name__ == "__main__":
    main()
