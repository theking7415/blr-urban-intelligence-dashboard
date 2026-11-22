"""
Complaint metrics shared by compute_responsiveness.py (per ward) and
compute_departments.py (per department), so "ward responsiveness" and
"department performance" stay one methodology applied at two levels.

Two metrics live here. Both replaced earlier definitions on 2026-11-11, and
the reasons are recorded because each replacement was forced by the data:

1. COMPLAINT BACKLOG (replaces Resolution Rate)
   ------------------------------------------------
   Resolution rate barely varied (median 97.3%, interquartile 96.3-98.0%) and
   "Closed" is an administrative status nobody verifies: 99% of resolved
   complaints are simply "Closed", the staff remarks are boilerplate
   ("attended", "resolved", "c", "."), citizens reopen only ~0.3%, and there
   is no closure date to measure time-to-resolve. So nothing in this data can
   tell a real fix from a paper closure.

   What the data *can* show for certain is the opposite failure: a complaint
   still open (Registered / In Progress / ReOpen) long after it was filed was
   not even closed on paper. That is what this measures, and it is where
   almost all of resolution rate's real variation came from (rank correlation
   -0.73 with it).

   Definition:
     eligible  = valid complaints (Rejected / Non Relevant excluded) filed at
                 least BACKLOG_MIN_AGE_DAYS before the dataset's last date, so
                 recent complaints that simply haven't been handled yet don't
                 count against anyone.
     expected  = for each eligible complaint, the citywide share of complaints
                 from the same filing quarter (and, for wards, the same
                 complaint category) that are still open. Summed per group.
                 This is indirect standardisation: "Forest" and "Others"
                 complaints hold 54% of the open backlog, and older complaints
                 have had longer to be closed (0.7% of 2020's are open vs 3.8%
                 of 2024's), so a ward is judged against what's normal for its
                 own mix, not the citywide average.
     ratio     = (open + PRIOR) / (expected + PRIOR). 1.0 = exactly as many
                 still-open complaints as expected; 2.0 = twice as many.
                 PRIOR is a shrinkage pseudo-count: it pulls groups with very
                 little evidence toward 1.0 (a ward with 1 open vs 5 expected
                 reads 0.73, not an implausibly perfect 0.2) while barely
                 moving groups with plenty (median ward: ~37 open).
     score     = 50 - 25 * log2(ratio), clipped to 0-100. 50 = as expected;
                 every halving of the backlog adds 25 points, every doubling
                 removes 25. Log scale because "twice as many" and "half as
                 many" are equal-sized departures.

   Validation (2026-11-11, 195 wards), the bar it had to clear to be kept:
     - reliability: random split-half rank correlation 0.87 - it measures
       something about the ward, not noise;
     - persistence: 2020-22 vs 2023-25 rank correlation 0.63 - a lasting
       trait of how a ward's complaints are handled, not a one-off;
     - independence: rank correlation 0.31 with complaint volume and 0.18
       with trend - it adds information the other two components don't;
     - spread: 5th-95th percentile ratio 0.31-2.24, a ~7x range.

2. TREND (6-month absolute change -> 12-month change relative to the city)
   ------------------------------------------------
   The old trend compared the last 6 months with the 6 before. With the data
   ending 2025-06-19, the earlier window always contained the monsoon (when
   drainage, pothole and tree-fall complaints spike), so seasonality, not
   responsiveness, drove it. Year-on-year windows fix that.

   But year-on-year exposed a second problem: citywide complaint volume rose
   70% (148,571 -> 252,124) as use of BBMP's channels grew, so under a plain
   percentage 149 of 195 wards hit the "worst" cap. Trend is therefore each
   group's change *relative to the citywide change*:
     relative = (recent / prior) / (city_recent / city_prior)
   so a ward is "worsening" only if its complaints grew faster than
   everyone else's. Score = 50 - clip(relative% , +/-TREND_CAP_PCT): 50 =
   moving with the city, 0 = growing 50%+ faster, 100 = 50%+ slower.
   Groups with no complaints in either window get a neutral 50.

   Small-sample shrinkage (added 2026-11-11, same idea as BACKLOG_PRIOR):
   each group is treated as if it also had TREND_PRIOR extra complaints in
   the prior year that grew exactly at the city's rate:
     change = (recent + TREND_PRIOR x city_change) / (prior + TREND_PRIOR)
   so a small group's jump from 30 to 140 complaints no longer scores the
   same as a large group's genuine surge. With 50, a ward with hundreds of
   complaints a year moves by a point or two; a department going from a few
   dozen to a few hundred is pulled well back toward the city.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

RESOLVED_STATUSES = {"Closed", "Resolved", "Long Term Solution"}
EXCLUDED_STATUSES = {"Rejected", "Non Relevant"}
OPEN_STATUSES = {"Registered", "In Progress", "ReOpen"}

BACKLOG_MIN_AGE_DAYS = 90
BACKLOG_PRIOR = 10.0
BACKLOG_POINTS_PER_DOUBLING = 25.0

TREND_WINDOW_MONTHS = 12
TREND_CAP_PCT = 50.0
TREND_PRIOR = 50.0


def backlog_table(grievances: pd.DataFrame, group_col: str, adjust_for_category: bool) -> tuple[pd.DataFrame, pd.Timestamp]:
    """Per-group backlog columns, plus the filing-date cutoff used."""
    latest = grievances["grievance_date"].max()
    cutoff = latest - pd.Timedelta(days=BACKLOG_MIN_AGE_DAYS)

    eligible = grievances[
        ~grievances["status"].isin(EXCLUDED_STATUSES)
        & (grievances["grievance_date"] <= cutoff)
    ].copy()
    eligible["is_open"] = eligible["status"].isin(OPEN_STATUSES)
    eligible["quarter"] = eligible["grievance_date"].dt.to_period("Q")

    cells = ["quarter", "category"] if adjust_for_category else ["quarter"]
    eligible["expected"] = eligible.groupby(cells)["is_open"].transform("mean")

    t = eligible.groupby(group_col).agg(
        backlog_eligible=("is_open", "size"),
        backlog_open=("is_open", "sum"),
        backlog_expected=("expected", "sum"),
    )
    t["backlog_open"] = t["backlog_open"].astype(int)
    t["backlog_rate"] = t["backlog_open"] / t["backlog_eligible"]
    t["backlog_expected_rate"] = t["backlog_expected"] / t["backlog_eligible"]
    t["backlog_ratio"] = (t["backlog_open"] + BACKLOG_PRIOR) / (t["backlog_expected"] + BACKLOG_PRIOR)
    t["backlog_score"] = np.clip(
        50.0 - BACKLOG_POINTS_PER_DOUBLING * np.log2(t["backlog_ratio"]), 0.0, 100.0
    )
    return t.drop(columns="backlog_expected"), cutoff


def trend_table(grievances: pd.DataFrame, group_col: str) -> tuple[pd.DataFrame, dict]:
    """Per-group year-on-year trend relative to the citywide change."""
    latest = grievances["grievance_date"].max()
    recent_start = latest - pd.DateOffset(months=TREND_WINDOW_MONTHS)
    prior_start = latest - pd.DateOffset(months=2 * TREND_WINDOW_MONTHS)
    dates = grievances["grievance_date"]
    recent = grievances[dates > recent_start]
    prior = grievances[(dates > prior_start) & (dates <= recent_start)]

    t = pd.DataFrame({
        "recent_complaints": recent.groupby(group_col).size(),
        "prior_complaints": prior.groupby(group_col).size(),
    }).fillna(0).astype(int)

    city_change = len(recent) / len(prior)
    has_base = (t["recent_complaints"] > 0) & (t["prior_complaints"] > 0)
    # Raw change is what the UI quotes; the score uses the shrunk one.
    raw_change = t["recent_complaints"] / t["prior_complaints"].where(has_base)
    shrunk_change = (
        (t["recent_complaints"] + TREND_PRIOR * city_change) / (t["prior_complaints"] + TREND_PRIOR)
    ).where(has_base)
    t["trend_delta_pct"] = ((raw_change - 1.0) * 100.0).fillna(0.0)
    t["relative_trend_pct"] = ((shrunk_change / city_change - 1.0) * 100.0).fillna(0.0)
    t["trend_score"] = 50.0 - np.clip(t["relative_trend_pct"], -TREND_CAP_PCT, TREND_CAP_PCT)

    t["trend_city_change_pct"] = (city_change - 1.0) * 100.0
    meta = {
        "latest": latest,
        "recent_start": recent_start,
        "prior_start": prior_start,
        "city_change_pct": (city_change - 1.0) * 100.0,
    }
    return t, meta
