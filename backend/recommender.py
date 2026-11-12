"""
Recommendation Engine - where should new facilities go?

Given a budget (e.g. 5 schools, 2 health centres), recommend sites chosen by
how many people each one brings within a walking-distance standard, listed
neediest ward first (largest share of residents outside the standard today),
with the numbers behind every placement and an impact report for the whole
budget.

OBJECTIVE: people newly within a standard distance (coverage). Redesigned
2026-11-12. The previous objective (shrink the 2SFCA access shortfall below the
citywide median) was correct but answered the wrong question: the median
resident can already reach 131 schools within 2 km and 164 hospitals within
5 km, so any one new facility is ~1/130th of what people already have and every
recommendation read "access improves about 4%". Distance standards turn each
site into something a resident or planner can picture ("4,200 people newly
within 1 km of a government primary school") and they are the standards the
city is actually held to where official ones exist.

STANDARDS per facility type (STANDARDS below; `basis` says where each comes
from - official where one exists, otherwise a labelled judgement):
  schools        government primary school within 1 km (Karnataka RTE Rules 2012)
  hospitals      public health centre within 2 km (judgement; NUHM sets only a
                 population norm, 1 urban PHC per 50,000 people)
  parks          public park within 500 m (judgement; WHO Europe suggests 300 m)
  bus_stops      a stop with at least typical service (>= the median stop's
                 weekday departures) within 500 m
  metro_stations metro station within 1 km (judgement)
Schools and hospitals are deliberately narrower than the Accessibility
Score's categories: *government* primary schools and *public* health centres
(official KGIS registries), because private schools and clinics don't serve
everyone and public money builds the public ones. See backend/osm.py
engine_points().

METHOD (maximal covering location, greedy): candidate sites are grid cells
(200 m, or coarser for wide standards); a candidate's value is the population
(basis-weighted) in cells within the standard distance that no existing or
already-placed facility covers. Place the best, mark its cells covered,
repeat. Because greedy covering never looks ahead, the order of picks doesn't
depend on the budget, so the full sequence is computed once per (type, basis)
and cached: a budget of k is its first k picks, and "what it would take" (the
impact report) is read off the same sequence.

Site rules: never inside OSM defence land or airports (`blocked`, from
scripts/fetch_external_data.py), and not where almost nobody lives
(MIN_SITE_NEIGHBOURHOOD_POP in the surrounding 600 m square).

POPULATION BASIS: "current" (2011 Census placed within wards by GHSL building
volume) or "growth" (Foresight's scenario, labelled "weighted toward wards
expected to grow"). The basis only steers which sites win. Every people count
shown to readers is the census, because Foresight's growth model is trusted
for *which* wards grow, not *how much*.

Distances are straight-line (no road network in this repo).
numpy/pyproj are imported lazily so backend.app doesn't pay for them until
/api/recommend is called.
"""
from __future__ import annotations

import math
from functools import lru_cache

from backend.data import load_ward_index

FACILITY_TYPES = ["schools", "hospitals", "parks", "bus_stops", "metro_stations"]
POPULATION_BASES = {
    "current": "2011 Census population",
    "growth": "weighted toward wards expected to grow",
}
STANDARDS = {
    "schools": {"radius_m": 1000, "one": "government primary school", "many": "government primary schools",
                "basis": "official: Karnataka's Right to Education rules (2012) require a lower primary school "
                         "within 1 km of every child's home",
                "official": True},
    "hospitals": {"radius_m": 2000, "one": "public health centre", "many": "public health centres",
                  "basis": "our judgement, about a 25-minute walk. India's urban health mission sets only "
                           "a population norm, one urban primary health centre per 50,000 people",
                  "official": False},
    "parks": {"radius_m": 500, "one": "public park", "many": "public parks",
              "basis": "our judgement, about a 6-minute walk. WHO Europe suggests green space within 300 m",
              "official": False},
    "bus_stops": {"radius_m": 500, "one": "bus stop with regular service", "many": "bus stops with regular service",
                  "basis": "our judgement, about a 6-minute walk, to a stop with at least as many buses as a "
                           "typical Bengaluru stop",
                  "official": False},
    "metro_stations": {"radius_m": 1000, "one": "metro station", "many": "metro stations",
                       "basis": "our judgement, about a 12-minute walk", "official": False},
}
MIN_SITE_NEIGHBOURHOOD_POP = 100  # people in the 600 m square around a candidate site
COVER_TARGET_SHARE = 0.95  # "what it would take" = facilities to reach 95% of the people outside the standard
MAX_SEQUENCE = 3000        # safety cap on the cached greedy sequence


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


def _recommend_one(facility_type: str, count: int, basis: str) -> dict:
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
    chosen = seq[:max(0, count)]
    placements = []
    for pick, (cell, newly) in enumerate(chosen, start=1):
        site = g["cells_xy"][cell]
        ward_no = int(g["cells_ward"][cell])
        lon, lat = to_lonlat(float(site[0]), float(site[1]))
        d_std, _ = _nearest(site[None, :], std_xy)
        share = shares[ward_no]
        p = {
            # Order the greedy chose it in. Each site's people_newly_within is
            # counted after the earlier picks (no double-counting overlaps).
            "pick_order": pick,
            "ward_no": ward_no,
            "ward_name": ward_props[ward_no]["properties"]["WARD_NAME"],
            "lat": round(lat, 6),
            "lon": round(lon, 6),
            "people_newly_within": int(round(float(census[newly].sum()))),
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
        placements.append(p)

    # The greedy decides WHICH sites (most people reached per facility); the
    # list is shown neediest ward first: largest share of the ward outside the
    # standard today, then most people outside, then most people reached.
    placements.sort(key=lambda p: (-outside_by_ward[p["ward_no"]][0],
                                   -outside_by_ward[p["ward_no"]][1],
                                   -p["people_newly_within"]))
    for rank, p in enumerate(placements, start=1):
        p["rank"] = rank

    newly_total = int(round(float(sum(census[newly].sum() for _, newly in chosen))))
    unit = {
        "bus_stops": f"a new stop served by {_typical_bus_departures():.0f} buses each weekday (a typical stop's service)",
        "parks": "a new public park (the standard is about having one nearby, whatever its size)",
    }.get(facility_type, f"one new {std['one']}")
    return {
        "facility_type": facility_type,
        "requested": count,
        "placed": len(placements),
        "stopped_early": len(placements) < count,
        "population_basis": basis,
        "population_basis_label": POPULATION_BASES[basis],
        "standard": {"radius_m": std["radius_m"], "facility_one": std["one"], "facility_many": std["many"],
                     "basis": std["basis"], "official": std["official"]},
        "new_unit": unit,
        "existing_meeting_standard": int(len(std_xy)) if facility_type != "parks" else None,
        # Impact report (census head counts)
        "people_outside_before": int(round(outside_before)),
        "share_outside_before_pct": round(outside_before / float(census.sum()) * 100, 1),
        "people_newly_within": newly_total,
        "people_outside_after": int(round(outside_before - newly_total)),
        "facilities_to_reach_most": need,
        "most_share_pct": int(COVER_TARGET_SHARE * 100),
        "budget_share_of_need_pct": round(min(len(placements), need) / need * 100, 1) if need else None,
        "placements": placements,
    }


def recommend(budget: dict[str, int], population_basis: str = "current") -> dict:
    """Top-level entry point. budget = {"schools": 5, "hospitals": 2, ...};
    unlisted/zero facility types are skipped. population_basis is "current"
    (2011 Census) or "growth" (weighted toward wards expected to grow)."""
    unknown = set(budget) - set(FACILITY_TYPES)
    if unknown:
        raise ValueError(f"Unknown facility type(s): {sorted(unknown)}")
    if population_basis not in POPULATION_BASES:
        raise ValueError(f"population_basis must be one of {sorted(POPULATION_BASES)}")
    return {
        "population_basis": population_basis,
        "population_basis_label": POPULATION_BASES[population_basis],
        "results": [
            _recommend_one(ft, int(n), population_basis)
            for ft, n in budget.items()
            if int(n) > 0
        ],
    }
