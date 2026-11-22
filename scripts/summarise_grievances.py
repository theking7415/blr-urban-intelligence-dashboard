"""
Precomputes the citywide grievance summary served by /api/grievances/summary
into data/processed/grievance_summary.json (a few KB).

Why: building it live meant loading all 766,646 complaints with pandas on the
server (~330 MB of memory), more than a free-tier host offers, for a summary
that only changes when the grievance data is re-merged. merge_grievance_data.py
calls this at the end, so a re-merge keeps it current; it can also be run on
its own:

  .venv/bin/python scripts/summarise_grievances.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

GRIEVANCES_PATH = ROOT / "data/processed/grievances_merged.parquet"
SUMMARY_PATH = ROOT / "data/processed/grievance_summary.json"


def _counts(series) -> dict:
    return {str(k): int(v) for k, v in series.items()}


def summarise(df) -> dict:
    """Citywide totals, by year and by department (`category`) and status.
    Ward-level breakdowns belong to the Responsiveness module, not here."""
    return {
        "total_complaints": int(len(df)),
        "date_range": {
            "min": df["grievance_date"].min().date().isoformat(),
            "max": df["grievance_date"].max().date().isoformat(),
        },
        "by_year": _counts(df["year"].value_counts().sort_index()),
        "by_department": _counts(df["category"].value_counts()),
        "by_status": _counts(df["status"].value_counts()),
    }


def write_summary(df) -> None:
    with open(SUMMARY_PATH, "w") as f:
        json.dump(summarise(df), f, indent=1)
    print(f"Wrote {SUMMARY_PATH.relative_to(ROOT)}")


def main() -> None:
    import pandas as pd

    write_summary(pd.read_parquet(GRIEVANCES_PATH))


if __name__ == "__main__":
    main()
