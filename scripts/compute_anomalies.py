"""
Flags wards whose governance metrics are statistical outliers relative to
their peers, for the /anomalies page (README § Website structure — "Currently
flagged governance anomalies").

Runs entirely off data/processed/governance_scores.csv (already computed by
scripts/compute_governance.py) rather than re-reading the raw grievance
parquet - every input this needs (per-10k complaint rate, resolution rate,
trend delta) is already sitting in that CSV, so there's no reason to re-derive
it here. Anomaly detection is deliberately a downstream, read-only pass over
governance's own output.

Method: a plain z-score per metric across the 195 governed wards
(z = (x - citywide_mean) / citywide_std). A ward is flagged if any one metric
crosses |z| > Z_THRESHOLD (2.0 - roughly the top/bottom ~2.5% under a normal
approximation; this is a real-world grievance dataset, not a normal
distribution, so treat the threshold as "notably unusual", not a formal
p-value). Three independent checks, each one-directional (only the "bad"
side triggers a flag - a ward with an unusually low complaint volume or an
unusually improving trend isn't an anomaly to chase, it's what everyone
wants):

- high_volume       complaints_per_10k z-score > Z_THRESHOLD (unusual strain)
- poor_resolution    resolution_rate z-score < -Z_THRESHOLD (unusually bad)
- worsening_trend    trend_delta_pct z-score > Z_THRESHOLD (sharp recent
                     complaint surge - see compute_governance.py for why
                     trend is measured as volume change, not rate change)

A ward can trigger more than one flag. `severity` is the largest of its
triggered |z|-scores, and the output is sorted by severity descending so the
most anomalous wards surface first. Only flagged wards are written out - this
file is a worklist, not a per-ward score like accessibility/governance/
livability, so an unflagged ward simply has no row (not a hidden zero).

Output: data/processed/anomalies.csv (one row per flagged ward).

Run with: .venv/bin/python scripts/compute_anomalies.py
"""
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
GOVERNANCE_PATH = ROOT / "data/processed/governance_scores.csv"
OUT_PATH = ROOT / "data/processed/anomalies.csv"

Z_THRESHOLD = 2.0


def zscore(series: pd.Series) -> pd.Series:
    return (series - series.mean()) / series.std(ddof=0)


def main() -> None:
    df = pd.read_csv(GOVERNANCE_PATH)

    df["complaints_per_10k_zscore"] = zscore(df["complaints_per_10k"])
    df["resolution_rate_zscore"] = zscore(df["resolution_rate"])
    df["trend_delta_pct_zscore"] = zscore(df["trend_delta_pct"])

    high_volume = df["complaints_per_10k_zscore"] > Z_THRESHOLD
    poor_resolution = df["resolution_rate_zscore"] < -Z_THRESHOLD
    worsening_trend = df["trend_delta_pct_zscore"] > Z_THRESHOLD
    flagged = high_volume | poor_resolution | worsening_trend

    def flags_for(row) -> str:
        reasons = []
        if row["complaints_per_10k_zscore"] > Z_THRESHOLD:
            reasons.append("high_volume")
        if row["resolution_rate_zscore"] < -Z_THRESHOLD:
            reasons.append("poor_resolution")
        if row["trend_delta_pct_zscore"] > Z_THRESHOLD:
            reasons.append("worsening_trend")
        return ";".join(reasons)

    def severity_for(row) -> float:
        candidates = [
            abs(row["complaints_per_10k_zscore"]) if row["complaints_per_10k_zscore"] > Z_THRESHOLD else 0.0,
            abs(row["resolution_rate_zscore"]) if row["resolution_rate_zscore"] < -Z_THRESHOLD else 0.0,
            abs(row["trend_delta_pct_zscore"]) if row["trend_delta_pct_zscore"] > Z_THRESHOLD else 0.0,
        ]
        return max(candidates)

    out = df[flagged].copy()
    out["flags"] = out.apply(flags_for, axis=1)
    out["severity"] = out.apply(severity_for, axis=1)

    for col in ["complaints_per_10k_zscore", "resolution_rate_zscore", "trend_delta_pct_zscore", "severity"]:
        out[col] = out[col].round(2)

    out = out[[
        "ward_no", "ward_name", "population",
        "complaints_per_10k", "complaints_per_10k_zscore",
        "resolution_rate", "resolution_rate_zscore",
        "trend_delta_pct", "trend_delta_pct_zscore",
        "governance_score", "flags", "severity",
    ]].sort_values("severity", ascending=False).reset_index(drop=True)

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(OUT_PATH, index=False)

    print(f"Citywide (n={len(df)}): complaints_per_10k mean={df['complaints_per_10k'].mean():.1f} std={df['complaints_per_10k'].std():.1f}; "
          f"resolution_rate mean={df['resolution_rate'].mean():.3f} std={df['resolution_rate'].std():.3f}; "
          f"trend_delta_pct mean={df['trend_delta_pct'].mean():.1f} std={df['trend_delta_pct'].std():.1f}")
    print(f"Flagged {len(out)} of {len(df)} wards (|z| > {Z_THRESHOLD}):")
    print(out[["ward_no", "ward_name", "flags", "severity"]].to_string(index=False))
    print(f"\nWrote {len(out)} anomalies to {OUT_PATH}")


if __name__ == "__main__":
    main()
