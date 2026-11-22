"""
Flags wards whose responsiveness metrics are statistical outliers relative to
their peers, for the /anomalies page (README § Website structure - "Currently
flagged responsiveness anomalies").

Runs entirely off data/processed/responsiveness_scores.csv (computed by
scripts/compute_responsiveness.py) - a downstream, read-only pass, no raw-data
re-read.

Method (revised 2026-11-11): a *robust* z-score per metric,

    z = 0.6745 x (x - median) / MAD          (MAD = median absolute deviation)

i.e. distance from the typical ward in units that a few extreme wards can't
inflate. The previous plain z-score ((x - mean) / std) assumed a bell curve:
heavy tails (trend percentages in particular explode for wards with few prior
complaints) dragged the mean and standard deviation around, and 32 of 195
wards were flagged where a normal distribution would give roughly 13.

Each metric is put on a log scale first, so "twice as much" and "half as
much" are equal-sized departures and the tails are tamed:

- high_volume      log(complaints_per_10k)                z > Z_THRESHOLD
- high_backlog     log2(backlog_ratio)                    z > Z_THRESHOLD
                   (replaced poor_resolution along with Responsiveness's
                   Resolution Rate - see scripts/grievance_metrics.py)
- worsening_trend  log(1 + relative_trend_pct / 100)      z > Z_THRESHOLD
                   (complaints growing much faster than the city's own
                   year-on-year growth)

Each check is one-directional: only the bad side triggers. Z_THRESHOLD = 2.5
was chosen by looking at the result, not from a table: on the log-scaled data
3.5 (the usual cutoff for robust z) flags 3 wards - too few for a worklist -
2.0 flags 31, and 2.5 flags 17 across all three checks. Treat it as "notably
unusual", not a significance test.

A ward can trigger more than one flag. `severity` is its largest triggered z,
and output is sorted most-severe first. Only flagged wards are written - this
is a worklist, so an unflagged ward has no row rather than a hidden zero.

Output: data/processed/anomalies.csv (one row per flagged ward).

Run with: .venv/bin/python scripts/compute_anomalies.py
"""
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
RESPONSIVENESS_PATH = ROOT / "data/processed/responsiveness_scores.csv"
OUT_PATH = ROOT / "data/processed/anomalies.csv"

Z_THRESHOLD = 2.5

# flag name -> (z-score column written to the CSV, transform of the responsiveness row)
CHECKS = {
    "high_volume": ("complaints_per_10k_zscore", lambda df: np.log(df["complaints_per_10k"])),
    "high_backlog": ("backlog_zscore", lambda df: np.log2(df["backlog_ratio"])),
    "worsening_trend": ("trend_zscore", lambda df: np.log1p(df["relative_trend_pct"] / 100.0)),
}


def robust_zscore(series: pd.Series) -> pd.Series:
    median = series.median()
    mad = (series - median).abs().median()
    return 0.6745 * (series - median) / mad


def main() -> None:
    df = pd.read_csv(RESPONSIVENESS_PATH)

    for zcol, transform in CHECKS.values():
        df[zcol] = robust_zscore(transform(df))

    triggered = pd.DataFrame({flag: df[zcol] > Z_THRESHOLD for flag, (zcol, _) in CHECKS.items()})
    flagged = triggered.any(axis=1)

    out = df[flagged].copy()
    out["flags"] = triggered[flagged].apply(lambda row: ";".join(f for f, hit in row.items() if hit), axis=1)
    out["severity"] = pd.concat(
        [out[zcol].where(triggered.loc[flagged, flag], 0.0) for flag, (zcol, _) in CHECKS.items()], axis=1
    ).max(axis=1)

    for col in ["complaints_per_10k_zscore", "backlog_zscore", "trend_zscore", "severity"]:
        out[col] = out[col].round(2)

    out = out[[
        "ward_no", "ward_name", "population",
        "complaints_per_10k", "complaints_per_10k_zscore",
        "backlog_open", "backlog_eligible", "backlog_rate", "backlog_expected_rate", "backlog_ratio", "backlog_zscore",
        "recent_complaints", "prior_complaints", "trend_delta_pct", "relative_trend_pct", "trend_city_change_pct",
        "trend_zscore",
        "responsiveness_score", "flags", "severity",
    ]].sort_values("severity", ascending=False).reset_index(drop=True)

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(OUT_PATH, index=False)

    print(f"Flagged {len(out)} of {len(df)} wards (robust z > {Z_THRESHOLD}):")
    print(out[["ward_no", "ward_name", "flags", "severity"]].to_string(index=False))
    print(f"\nWrote {len(out)} anomalies to {OUT_PATH}")


if __name__ == "__main__":
    main()
