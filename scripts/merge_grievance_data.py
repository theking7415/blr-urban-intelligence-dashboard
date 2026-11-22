"""
Merges the 6 yearly grievance CSVs into one cleaned dataset.

- Standardizes Ward Name into `ward_name_matched` using
  data/processed/ward_name_mapping.csv (see scripts/build_ward_mapping.py).
- Rows mapped to status "excluded" (e.g. "NON Ward") are dropped.
- Rows with status "unmatched" are kept with `ward_name_matched` left blank —
  they count toward citywide/department totals but should be excluded from
  any ward-level scoring or map rendering.
- Adds a `year` column and parses Grievance Date into a real datetime.
- Writes both CSV (for eyeballing/diffing) and Parquet (for fast reloads in
  notebooks and the offline scoring scripts), plus the small precomputed
  summary the backend serves (summarise_grievances.py).
"""
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data/raw"
MAPPING_PATH = ROOT / "data/processed/ward_name_mapping.csv"
OUT_CSV_PATH = ROOT / "data/processed/grievances_merged.csv"
OUT_PARQUET_PATH = ROOT / "data/processed/grievances_merged.parquet"


def main() -> None:
    mapping = pd.read_csv(MAPPING_PATH)
    excluded_wards = set(mapping.loc[mapping["status"] == "excluded", "csv_ward_name"])
    name_to_matched = dict(zip(mapping["csv_ward_name"], mapping["matched_geojson_ward"]))

    frames = []
    for year in range(2020, 2026):
        df = pd.read_csv(RAW_DIR / f"GrievanceData_{year}.csv")
        df["year"] = year
        frames.append(df)

    merged = pd.concat(frames, ignore_index=True)

    before = len(merged)
    merged = merged[~merged["Ward Name"].isin(excluded_wards)].copy()
    print(f"Dropped {before - len(merged)} rows with excluded ward names")

    merged["ward_name_matched"] = merged["Ward Name"].str.strip().map(name_to_matched)
    merged["ward_name_matched"] = merged["ward_name_matched"].replace("", pd.NA)

    unmatched_count = merged["ward_name_matched"].isna().sum()
    print(f"{unmatched_count} rows have no ward-level match (kept, ward_name_matched is blank)")

    merged["Grievance Date"] = pd.to_datetime(merged["Grievance Date"], errors="coerce")
    bad_dates = merged["Grievance Date"].isna().sum()
    if bad_dates:
        print(f"Warning: {bad_dates} rows had unparseable Grievance Date")

    merged = merged.rename(columns={
        "Complaint ID": "complaint_id",
        "Category": "category",
        "Sub Category": "sub_category",
        "Grievance Date": "grievance_date",
        "Ward Name": "ward_name_raw",
        "Grievance Status": "status",
        "Staff Remarks": "staff_remarks",
        "Staff Name": "staff_name",
    })

    column_order = [
        "complaint_id", "year", "category", "sub_category", "grievance_date",
        "ward_name_raw", "ward_name_matched", "status", "staff_remarks", "staff_name",
    ]
    merged = merged[column_order]

    OUT_CSV_PATH.parent.mkdir(parents=True, exist_ok=True)
    merged.to_csv(OUT_CSV_PATH, index=False)
    merged.to_parquet(OUT_PARQUET_PATH, index=False)
    print(f"Wrote {len(merged)} rows to {OUT_CSV_PATH} and {OUT_PARQUET_PATH}")

    # Keep the precomputed /api/grievances/summary in step with the data.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from summarise_grievances import write_summary
    write_summary(pd.read_parquet(OUT_PARQUET_PATH))


if __name__ == "__main__":
    main()
