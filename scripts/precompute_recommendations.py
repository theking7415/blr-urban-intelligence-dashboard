"""
Precomputes the Recommendation Engine's site sequences, so the backend only
has to read them (backend/recommender.py).

Why precompute: the engine is a greedy maximal-covering model (see the
backend/recommender.py docstring), and greedy covering never looks ahead, so
the order of picks doesn't depend on the budget. A budget of k is simply the
first k picks of one fixed sequence per (facility type, population basis).
Computing those sequences needs numpy/pyproj and ~600 MB of memory, which is
more than a free-tier host offers; reading them back needs neither. Each
sequence runs until nothing is left to cover (or MAX_SEQUENCE), so every
budget the API accepts is answered exactly as the live engine answered it.

Writes data/processed/recommendation_sequences.json with, per basis and type:
every pick in greedy order (all the per-site fields the API returns), the
impact-report figures, each ward's share of residents outside the standard,
plus a fingerprint: the engine settings and a hash of every input file. The
backend refuses to start if either no longer matches, so a stale file can't
quietly serve old plans.

Rerun after anything the engine reads changes: run fetch_external_data.py /
compute_accessibility.py / compute_foresight.py first (they rebuild its
inputs), then this. ~10 s.

  .venv/bin/python scripts/precompute_recommendations.py
"""
from __future__ import annotations

import json
import math
import sys
import time
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.data import load_ward_index  # noqa: E402
from backend.recommender import (  # noqa: E402
    COVER_TARGET_SHARE,
    FACILITY_TYPES,
    MAX_SEQUENCE,
    MIN_SITE_NEIGHBOURHOOD_POP,
    POPULATION_BASES,
    SEQUENCES_PATH,
    STANDARDS,
    engine_fingerprint,
)




@lru_cache
def _grid() -> dict:
    import numpy as np
    from backend import access_model as am

    return dict(np.load(am.GRID_PATH))


@lru_cache
def _growth_grid() -> dict:
    import numpy as np
    from backend import access_model as am

    return dict(np.load(am.GROWTH_GRID_PATH))


@lru_cache
def _to_lonlat():
    from pyproj import Transformer
    return Transformer.from_crs("EPSG:32643", "EPSG:4326", always_xy=True).transform


@lru_cache
def _to_utm():
    from pyproj import Transformer
    return Transformer.from_crs("EPSG:4326", "EPSG:32643", always_xy=True).transform


@lru_cache
def _typical_bus_departures() -> float:
    import numpy as np
    return float(np.median(_grid()["bus_stops_sup_s"]))


@lru_cache
def _existing(facility_type: str):
    """(xy UTM of facilities that meet the standard, xy of all stops, their
    departures) - the last two only for bus stops, for the "nearest stop has
    3 buses a day" explanation."""
    import numpy as np
    from backend.osm import engine_points

    g = _grid()
    if facility_type == "parks":
        return g["parks_sup_xy"], None, None  # 100 m lattice over every public park polygon
    pts = engine_points(facility_type)
    to_utm = _to_utm()
    x, y = to_utm([p[0] for p in pts], [p[1] for p in pts])
    xy = np.column_stack([x, y])
    if facility_type == "bus_stops":
        dep = np.array([p[2] for p in pts])
        return xy[dep >= _typical_bus_departures()], xy, dep
    return xy, None, None


def _nearest(points, targets):
    """Distance from each point to its nearest target, plus that target's index."""
    import numpy as np
    d_out = np.full(len(points), np.inf)
    i_out = np.zeros(len(points), dtype=np.int64)
    if len(targets) == 0:
        return d_out, i_out
    for s in range(0, len(points), 2000):
        d = np.sqrt(((points[s:s + 2000, None, :] - targets[None, :, :]) ** 2).sum(axis=2))
        i_out[s:s + 2000] = d.argmin(axis=1)
        d_out[s:s + 2000] = d.min(axis=1)
    return d_out, i_out


@lru_cache
def _coverage(facility_type: str) -> dict:
    """Which cells already meet the standard, the candidate sites, and for
    each candidate the cells within the standard distance (pairs, plus the
    inverse cell -> candidates index for fast greedy updates)."""
    import numpy as np
    from backend import access_model as am

    g = _grid()
    cells = g["cells_xy"]
    r = STANDARDS[facility_type]["radius_m"]
    std_xy, _, _ = _existing(facility_type)
    d_cell, _ = _nearest(cells, std_xy)
    covered = d_cell <= r

    origin = am.grid_origin(cells)
    rel = (cells - origin) / am.CELL_M
    ij = np.round(rel).astype(int)
    on_lattice = np.abs(rel - ij).max(axis=1) < 1e-6
    step = max(1, int(round(r / 5 / am.CELL_M)))
    cand = np.flatnonzero(on_lattice & (ij[:, 0] % step == 0) & (ij[:, 1] % step == 0))
    lo = ij[on_lattice].min(axis=0)
    hi = ij[on_lattice].max(axis=0)
    lookup = np.full(tuple(hi - lo + 1), -1, dtype=np.int64)
    lookup[tuple((ij[on_lattice] - lo).T)] = np.flatnonzero(on_lattice)

    def cells_at(offsets, centres):
        pos = ij[centres][:, None, :] + offsets[None, :, :] - lo
        ok = (pos >= 0).all(axis=2) & (pos[..., 0] < lookup.shape[0]) & (pos[..., 1] < lookup.shape[1])
        hit = np.full(ok.shape, -1, dtype=np.int64)
        hit[ok] = lookup[pos[ok][:, 0], pos[ok][:, 1]]
        return hit

    # Site rules: people nearby, and not on defence land / airports.
    h = cells_at(np.array([[a, b] for a in (-1, 0, 1) for b in (-1, 0, 1)]), cand)
    near = np.where(h >= 0, g["cells_pop"][np.maximum(h, 0)], 0.0).sum(axis=1)
    keep = near >= MIN_SITE_NEIGHBOURHOOD_POP
    weights = am.load_cell_weights()
    if weights is not None and weights.get("blocked") is not None:
        keep &= ~weights["blocked"][cand]
    cand = cand[keep]

    k = int(np.ceil(r / am.CELL_M))
    di, dj = np.meshgrid(np.arange(-k, k + 1), np.arange(-k, k + 1), indexing="ij")
    offs = np.stack([di.ravel(), dj.ravel()], axis=1)
    offs = offs[np.sqrt((offs ** 2).sum(axis=1)) * am.CELL_M <= r]
    hit = cells_at(offs, cand)
    cand_idx, col = np.nonzero(hit >= 0)
    cell_idx = hit[cand_idx, col]
    # Off-lattice cells (tiny wards represented by one point): by brute force.
    extra_c, extra_k = [], []
    for cell in np.flatnonzero(~on_lattice):
        d = np.sqrt(((cells[cand] - cells[cell]) ** 2).sum(axis=1))
        nearby = np.flatnonzero(d <= r)
        extra_c.append(nearby)
        extra_k.append(np.full(len(nearby), cell))
    if extra_c:
        cand_idx = np.concatenate([cand_idx, *extra_c])
        cell_idx = np.concatenate([cell_idx, *extra_k])
    order = np.argsort(cell_idx, kind="stable")
    return {"covered": covered, "cand": cand, "cand_idx": cand_idx, "cell_idx": cell_idx,
            "by_cell_order": order, "by_cell_start": np.searchsorted(cell_idx[order], np.arange(len(cells) + 1))}


@lru_cache
def _sequence(facility_type: str, basis: str) -> tuple:
    """The full greedy covering sequence (see module docstring): each entry is
    a placed candidate cell and the cells it newly covers."""
    import numpy as np

    g = _grid()
    weight = _growth_grid()["cells_pop"] if basis == "growth" else g["cells_pop"]
    c = _coverage(facility_type)
    uncovered = ~c["covered"]
    gain = np.bincount(c["cand_idx"], weights=weight[c["cell_idx"]] * uncovered[c["cell_idx"]],
                       minlength=len(c["cand"]))
    order, start = c["by_cell_order"], c["by_cell_start"]
    seq = []
    while len(seq) < MAX_SEQUENCE:
        best = int(np.argmax(gain))
        if gain[best] <= 1e-9:
            break
        newly = c["cell_idx"][c["cand_idx"] == best]
        newly = newly[uncovered[newly]]
        uncovered[newly] = False
        for cell in newly:  # every candidate that could also have covered this cell loses it
            gain[c["cand_idx"][order[start[cell]:start[cell + 1]]]] -= weight[cell]
        gain[best] = 0.0
        seq.append((int(c["cand"][best]), newly))
    return tuple(seq)


@lru_cache
def _ward_outside_share(facility_type: str) -> dict:
    """Each ward's residents outside the standard today (census):
    {ward_no: (share of the ward, head count)}."""
    import numpy as np

    g = _grid()
    pop, ward = g["cells_pop"], g["cells_ward"]
    out = ~_coverage(facility_type)["covered"]
    tot = np.bincount(ward, weights=pop)
    outside = np.bincount(ward, weights=pop * out)
    return {int(w): (float(outside[w] / tot[w]) if tot[w] > 0 else 0.0, float(outside[w]))
            for w in g["ward_nos"]}


def _type_data(facility_type: str, basis: str) -> dict:
    """Everything the backend needs for one (type, basis): the same figures
    the live engine computed per request, for every pick in the sequence."""
    import numpy as np

    g = _grid()
    census = g["cells_pop"]
    std = STANDARDS[facility_type]
    c = _coverage(facility_type)
    seq = _sequence(facility_type, basis)
    outside_before = float(census[~c["covered"]].sum())
    # "What it would take": facilities (in this same greedy order) to bring
    # COVER_TARGET_SHARE of today's outside population within the standard.
    cum = np.cumsum([census[cells].sum() for _, cells in seq]) if seq else np.array([0.0])
    target = COVER_TARGET_SHARE * outside_before
    need = int(np.searchsorted(cum, target) + 1) if seq and cum[-1] >= target else None

    std_xy, all_xy, all_dep = _existing(facility_type)
    outside_by_ward = _ward_outside_share(facility_type)
    shares = {w: v[0] for w, v in outside_by_ward.items()}
    ranked = sorted(shares.values(), reverse=True)
    to_lonlat = _to_lonlat()
    ward_props = load_ward_index()
    picks = []
    for pick, (cell, newly) in enumerate(seq, start=1):
        site = g["cells_xy"][cell]
        ward_no = int(g["cells_ward"][cell])
        lon, lat = to_lonlat(float(site[0]), float(site[1]))
        d_std, _ = _nearest(site[None, :], std_xy)
        share = shares[ward_no]
        newly_raw = float(census[newly].sum())
        p = {
            # Order the greedy chose it in. Each site's people_newly_within is
            # counted after the earlier picks (no double-counting overlaps).
            "pick_order": pick,
            "ward_no": ward_no,
            "ward_name": ward_props[ward_no]["properties"]["WARD_NAME"],
            "lat": round(lat, 6),
            "lon": round(lon, 6),
            "people_newly_within": int(round(newly_raw)),
            "distance_before_m": round(float(d_std[0])) if math.isfinite(d_std[0]) else None,
            # The ward today: share of its residents outside the standard, and
            # how many wards have a larger share (0 = the worst ward).
            "ward_share_outside_pct": round(share * 100, 1),
            "wards_with_larger_share_outside": sum(1 for v in ranked if v > share + 1e-9),
            "wards_with_same_share_outside": sum(1 for v in ranked if abs(v - share) <= 1e-9) - 1,
            "wards_total": len(ranked),
        }
        if facility_type == "bus_stops":
            d_any, i_any = _nearest(site[None, :], all_xy)
            p["nearest_any_stop_m"] = round(float(d_any[0]))
            p["nearest_any_stop_departures"] = int(round(float(all_dep[i_any[0]])))
        picks.append({"placement": p, "newly_raw": newly_raw})

    unit = {
        "bus_stops": f"a new stop served by {_typical_bus_departures():.0f} buses each weekday (a typical stop's service)",
        "parks": "a new public park (the standard is about having one nearby, whatever its size)",
    }.get(facility_type, f"one new {std['one']}")
    return {
        "new_unit": unit,
        "existing_meeting_standard": int(len(std_xy)) if facility_type != "parks" else None,
        "outside_before": outside_before,
        "census_total": float(census.sum()),
        "facilities_to_reach_most": need,
        # {ward_no: [share outside, people outside]}, the neediest-first sort keys
        "ward_outside": {str(w): [s, n] for w, (s, n) in outside_by_ward.items()},
        "picks": picks,
    }


def main() -> None:
    t0 = time.time()
    out = {
        "fingerprint": engine_fingerprint(),
        "bases": {
            basis: {ft: _type_data(ft, basis) for ft in FACILITY_TYPES}
            for basis in POPULATION_BASES
        },
    }
    with open(SEQUENCES_PATH, "w") as f:
        json.dump(out, f, separators=(",", ":"))
    for basis, types in out["bases"].items():
        print(basis + ": " + ", ".join(f"{ft} {len(d['picks'])} picks" for ft, d in types.items()))
    print(f"Wrote {SEQUENCES_PATH.relative_to(ROOT)} ({SEQUENCES_PATH.stat().st_size / 1e6:.2f} MB) "
          f"in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
