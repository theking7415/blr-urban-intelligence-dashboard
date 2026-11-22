"""
Computes the per-ward Accessibility Score (0-100).

Access is measured with two-step floating catchment area (2SFCA) - see
backend/access_model.py for the method and why it replaced per-ward counting
on 2026-11-11. The same model drives Foresight's projection and the
Recommendation Engine, so all three agree on what "access" means.

Per category, per ward:
  {cat}_per_10k   population-weighted mean 2SFCA access x 10,000: supply per
                  10,000 residents, counting everyone who shares it and
                  weighting by distance. This is what's scored.
  {cat}_reach     the typical resident's distance-weighted supply within the
                  catchment (before sharing it with anyone) - context only.
  {cat}_nearest_m the typical resident's straight-line distance to the
                  nearest facility - context only.
Units: schools / public hospitals / private hospitals / metro stations are facilities; bus stops are
weekday bus departures; parks are hectares of public park. Population is the
2011 Census (backend/population.py).

Scoring (unchanged from before 2SFCA):
  - each category scaled 0-100 against the 95th-percentile ward (P95_CAP):
    0 -> 0, >= p95 -> 100, linear between, so a handful of extreme wards
    can't compress everyone else;
  - Transport = 0.65 bus + 0.35 metro (bus is citywide coverage; metro is
    high-value but sparse);
  - Accessibility = 25% Schools, 12.5% Public hospitals, 12.5% Private
    hospitals, 25% Parks, 25% Transport (CATEGORY_WEIGHTS).

Also writes data/processed/access_grid.npz - the grid, supplies and per-cell
access - which compute_foresight.py and backend/recommender.py build on.

Output: data/processed/accessibility_scores.csv (one row per ward).

Run with: .venv/bin/python scripts/compute_accessibility.py
"""
from pathlib import Path

import json
import sys

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))  # so `backend.*` resolves when run as a script
from backend import access_model as am  # noqa: E402
from backend.population import ward_population  # noqa: E402

BOUNDARIES_PATH = ROOT / "data/boundaries/198wards.geojson"
OUT_PATH = ROOT / "data/processed/accessibility_scores.csv"

P95_CAP = 95
# Hospitals were split into public and private on 2026-11-22. Healthcare keeps
# its original 25% share, divided equally, so the split doesn't quietly
# reweight schools, parks or transport.
CATEGORY_WEIGHTS = {"schools": 0.25, "public_hospitals": 0.125, "private_hospitals": 0.125,
                    "parks": 0.25, "transport": 0.25}
TRANSPORT_WEIGHTS = {"bus_stops": 0.65, "metro_stations": 0.35}
RAW_CATEGORIES = am.CATEGORIES


def robust_score(rate: np.ndarray, cap: float | None = None) -> np.ndarray:
    """Scale to 0-100 against the 95th percentile (or a given cap)."""
    cap = np.percentile(rate, P95_CAP) if cap is None else cap
    if cap <= 0:
        return np.zeros_like(rate)
    return np.clip(rate / cap * 100.0, 0.0, 100.0)


def combine(df: pd.DataFrame, prefix: str = "") -> pd.DataFrame:
    """Transport and overall scores from the five category scores. `prefix`
    lets Foresight reuse it on its projected_* columns."""
    df[f"{prefix}transport_score"] = sum(
        TRANSPORT_WEIGHTS[m] * df[f"{prefix}{m}_score"] for m in TRANSPORT_WEIGHTS
    ).round(2)
    df[f"{prefix}accessibility_score"] = sum(
        CATEGORY_WEIGHTS[c] * df[f"{prefix}{c}_score"] for c in CATEGORY_WEIGHTS
    ).round(2)
    return df


def main() -> None:
    from backend.scoring import CATCHMENT_M as served_catchments
    if served_catchments != am.CATCHMENT_M:
        raise SystemExit("backend/scoring.py CATCHMENT_M has drifted from backend/access_model.py - update it.")
    pops = {w: p["pop_2011"] for w, p in ward_population().items()}
    grid = am.build_grid(pops, am.load_cell_weights())
    cells_xy, cells_ward, cells_pop, ward_nos = grid["cells_xy"], grid["cells_ward"], grid["cells_pop"], grid["ward_nos"]
    print(f"Grid: {len(cells_xy):,} cells of {am.CELL_M:.0f} m over {len(ward_nos)} wards; "
          f"population within wards: {grid['population_source']}")

    names = {int(f["properties"]["WARD_NO"]): f["properties"]["WARD_NAME"]
             for f in json.loads(BOUNDARIES_PATH.read_text())["features"]}
    df = pd.DataFrame({"ward_no": ward_nos})
    df["ward_name"] = df["ward_no"].map(names)
    df["population"] = df["ward_no"].map(pops).astype(int)

    npz = {"cells_xy": cells_xy, "cells_ward": cells_ward, "cells_pop": cells_pop,
           "ward_nos": np.array(ward_nos), "park_new_unit_ha": am.park_median_area_ha()}
    for cat in RAW_CATEGORIES:
        sup_xy, sup_s = am.supply_points(cat)
        res = am.two_step(cells_xy, cells_pop, sup_xy, sup_s, am.CATCHMENT_M[cat])
        per_10k = am.ward_mean(res["access"], cells_ward, cells_pop, ward_nos) * 10_000
        cap = float(np.percentile(per_10k, P95_CAP))
        df[f"{cat}_reach"] = am.ward_mean(res["reach"], cells_ward, cells_pop, ward_nos).round(3)
        df[f"{cat}_nearest_m"] = am.ward_mean(res["nearest_m"], cells_ward, cells_pop, ward_nos).round(0)
        df[f"{cat}_per_10k"] = per_10k.round(4)
        df[f"{cat}_score"] = robust_score(per_10k, cap).round(2)
        npz.update({f"{cat}_sup_xy": sup_xy, f"{cat}_sup_s": sup_s,
                    f"{cat}_access": res["access"], f"{cat}_cap_per_10k": cap})
        print(f"{cat:16s} {len(sup_xy):6,d} supply points  catchment {am.CATCHMENT_M[cat]:5.0f} m  "
              f"p95 per 10k={cap:10.3f}  share of points with cut catchment="
              f"{(res['inside_share'] < 0.999).mean():.2f}")

    df = combine(df).sort_values("ward_no").reset_index(drop=True)
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT_PATH, index=False)
    np.savez_compressed(am.GRID_PATH, **npz)

    s = df["accessibility_score"]
    print(f"\nAccessibility score  min={s.min():.1f}  median={s.median():.1f}  "
          f"mean={s.mean():.1f}  max={s.max():.1f}")
    print("Least served:", df.nsmallest(3, "accessibility_score")[["ward_no", "ward_name", "accessibility_score"]].to_dict("records"))
    print("Best served: ", df.nlargest(3, "accessibility_score")[["ward_no", "ward_name", "accessibility_score"]].to_dict("records"))
    print(f"\nWrote {len(df)} wards to {OUT_PATH} and the grid to {am.GRID_PATH}")


if __name__ == "__main__":
    main()
