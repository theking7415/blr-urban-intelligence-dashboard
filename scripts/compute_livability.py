"""
Computes the Livability Score - a simple average of a ward's Accessibility
Score and Governance Score (README § Scoring methodology). Deliberately the
thinnest script in scripts/: it's a documented average, not a new model, so
there's nothing to tune here beyond reading the other two scripts' output.

Only wards with BOTH an Accessibility row and a Governance row get a
Livability row (195 of 198 - the same 3 wards Governance already excludes;
see compute_governance.py for why). There is no fallback to "Accessibility
alone" for those 3 wards: per README, Livability is specifically the
Accessibility/Governance blend, and silently substituting a different
definition for a few wards would misrepresent what the number means. The map
and ward page fall back to their existing muted "no data" treatment for
those wards, same as the Governance layer already does.

Output: data/processed/livability_scores.csv (one row per ward with both
component scores).

Run with: .venv/bin/python scripts/compute_livability.py
"""
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
ACCESSIBILITY_PATH = ROOT / "data/processed/accessibility_scores.csv"
GOVERNANCE_PATH = ROOT / "data/processed/governance_scores.csv"
OUT_PATH = ROOT / "data/processed/livability_scores.csv"


def main() -> None:
    accessibility = pd.read_csv(ACCESSIBILITY_PATH)[["ward_no", "ward_name", "population", "accessibility_score"]]
    governance = pd.read_csv(GOVERNANCE_PATH)[["ward_no", "governance_score"]]

    df = accessibility.merge(governance, on="ward_no", how="inner")
    df["livability_score"] = ((df["accessibility_score"] + df["governance_score"]) / 2.0).round(2)

    df = df.sort_values("ward_no").reset_index(drop=True)

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT_PATH, index=False)

    s = df["livability_score"]
    print(f"Livability score  min={s.min():.1f}  median={s.median():.1f}  mean={s.mean():.1f}  max={s.max():.1f}")
    print("Worst:", df.nsmallest(3, "livability_score")[["ward_no", "ward_name", "livability_score"]].to_dict("records"))
    print("Best: ", df.nlargest(3, "livability_score")[["ward_no", "ward_name", "livability_score"]].to_dict("records"))
    print(f"\nWrote {len(df)} wards to {OUT_PATH}")


if __name__ == "__main__":
    main()
