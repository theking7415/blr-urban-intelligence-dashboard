"""
Generates a review-ready ward name mapping between the grievance CSVs'
`Ward Name` values and the `WARD_NAME` field in data/boundaries/198wards.geojson.

Exact matches are passed through with similarity 1.0. Everything else gets a
best-guess fuzzy match for a human to confirm or correct in
data/processed/ward_name_mapping.csv before it's used to join the datasets.
"""
import csv
import difflib
import json
import re
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
GEOJSON_PATH = ROOT / "data/boundaries/198wards.geojson"
RAW_DIR = ROOT / "data/raw"
OUT_PATH = ROOT / "data/processed/ward_name_mapping.csv"


def normalize(name: str) -> str:
    name = name.strip().lower()
    name = re.sub(r"\bward\b", "", name)
    name = re.sub(r"[.\-]", " ", name)
    name = re.sub(r"\s+", " ", name)
    return name.strip()


def main() -> None:
    geo = json.loads(GEOJSON_PATH.read_text())
    geo_wards = sorted({f["properties"]["WARD_NAME"].strip() for f in geo["features"]})

    csv_wards: set[str] = set()
    for year in range(2020, 2026):
        df = pd.read_csv(RAW_DIR / f"GrievanceData_{year}.csv", usecols=["Ward Name"])
        csv_wards |= set(df["Ward Name"].dropna().str.strip().unique())
    csv_wards = sorted(csv_wards)

    norm_to_geo = {normalize(w): w for w in geo_wards}

    rows = []
    for csv_ward in csv_wards:
        norm = normalize(csv_ward)
        if csv_ward in geo_wards:
            rows.append((csv_ward, csv_ward, 1.0, "exact"))
            continue
        if norm in norm_to_geo:
            rows.append((csv_ward, norm_to_geo[norm], 1.0, "normalized_exact"))
            continue
        match = difflib.get_close_matches(norm, norm_to_geo.keys(), n=1, cutoff=0.0)
        best_norm = match[0]
        score = difflib.SequenceMatcher(None, norm, best_norm).ratio()
        flag = "review" if score < 0.85 else "fuzzy"
        rows.append((csv_ward, norm_to_geo[best_norm], round(score, 3), flag))

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with OUT_PATH.open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["csv_ward_name", "matched_geojson_ward", "similarity", "status"])
        writer.writerows(sorted(rows, key=lambda r: r[2]))

    counts = {}
    for *_rest, status in rows:
        counts[status] = counts.get(status, 0) + 1
    print(f"Wrote {len(rows)} rows to {OUT_PATH}")
    print("Breakdown:", counts)
    print(f"CSV wards: {len(csv_wards)}, GeoJSON wards: {len(geo_wards)}")


if __name__ == "__main__":
    main()
