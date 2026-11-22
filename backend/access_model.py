"""
Two-step floating catchment area (2SFCA) accessibility - the one definition
of "access" shared by the Accessibility score, Foresight's projection and the
Recommendation Engine (adopted 2026-11-11).

WHY 2SFCA. The platform previously had two different ideas of access: the
score counted facilities per person inside a ward (+ a half-weighted border
buffer), while the Recommendation Engine minimised distance to the nearest
facility. Per-person counts capture crowding but treat the ward boundary as a
wall and ignore where in the ward people live; nearest distance captures reach
but ignores crowding (one school 300 m from 100,000 people looks perfect).
2SFCA, the standard measure in health and urban geography, combines both:

  Step 1  each facility j gets a supply-to-demand ratio
              R_j = S_j / sum_k( P_k * w(d_kj) )
          - its capacity S_j shared among everyone within reach, nearer people
          counting more;
  Step 2  each place i where people live gets
              A_i = sum_j( R_j * w(d_ij) )
          - effectively "facilities per person, as seen from where people
          actually live".

w(d) is a Gaussian decay that is 1 at the facility and falls to 0 at the
catchment radius d0 (CATCHMENT_M), so nearer facilities count for more and
nothing beyond d0 counts at all (the "Gaussian 2SFCA" variant).

WHERE PEOPLE LIVE. A 200 m grid (CELL_M) over the 198 wards; each cell is
assigned to the ward containing its centre. Each ward's 2011 Census total is
then spread over its cells in proportion to residential building volume
(GHS-BUILT-V R2023A, JRC, 100 m: total built volume minus non-residential),
so lakes, parks and empty land get few or no people, and the ward total stays
exactly the census figure. That volume is the pattern GHS-POP uses inside
each of its census input units; GHS-POP itself is not used because its
per-unit totals differ ~40x across BBMP (an input artefact) and the jump runs
through some wards. Evidence and the WorldPop comparison:
scripts/evaluate_gridded_population.py and CLAUDE.md. Without the weights
file, build_grid falls back to an even spread within each ward.

EDGE CORRECTION. Facilities near or beyond the BBMP boundary also serve people
outside it, whom we can't see - left alone, they'd look under-used and inflate
access for border wards. Each facility's demand is therefore scaled up by the
share of its catchment that lies inside the grid:
    demand_j = (sum over cells in reach of P_k w) / f_j,
    f_j = (sum over cells in reach of w) / (that sum for a full catchment)
i.e. the unseen part of the catchment is assumed to be as densely populated as
the seen part. Outside BBMP is usually *less* dense, so if anything this
slightly under-states border wards' access - the conservative direction.

SUPPLY per category (what one facility "is worth"; see backend/osm.py for
sources): schools, public and private hospitals, metro stations - 1 each (no capacity data);
bus stops - weekday departures; parks - hectares, with each park polygon
sampled on a 100 m lattice so a large park is reachable from all sides.

Distances are straight-line in UTM 43N metres, like everywhere else on the
platform (there is no road network in this repo).

Imports numpy at module level, so the request path imports this lazily
(backend/recommender.py does, inside its functions).
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
BOUNDARIES_PATH = ROOT / "data/boundaries/198wards.geojson"
GRID_PATH = ROOT / "data/processed/access_grid.npz"
GROWTH_GRID_PATH = ROOT / "data/processed/access_grid_growth.npz"
CELL_WEIGHTS_PATH = ROOT / "data/processed/grid_population_weights.npz"

CATEGORIES = ["schools", "public_hospitals", "private_hospitals", "parks", "bus_stops", "metro_stations"]
CELL_M = 200.0
PARK_LATTICE_M = 100.0

# Catchment radius d0 (metres): beyond this a facility contributes nothing,
# and within it its weight falls off as a Gaussian. Judgement calls, each
# anchored to a planning norm where one exists:
#   schools   2 km  - India's RTE norms: primary within 1 km, upper primary
#                     within 3 km of every habitation.
#   hospitals 5 km  - a common urban planning radius for hospital access;
#                     people travel for healthcare. Same for public and
#                     private (scored separately since 2026-11-22).
#   parks     1 km  - roughly a 12-minute walk; parks are visited on foot.
#   bus_stops 800 m - the usual 400-800 m walk-to-transit range.
#   metro     2 km  - walking or a short feeder ride to a station.
CATCHMENT_M = {
    "schools": 2000.0,
    "public_hospitals": 5000.0,
    "private_hospitals": 5000.0,
    "parks": 1000.0,
    "bus_stops": 800.0,
    "metro_stations": 2000.0,
}

_CHUNK = 800  # cells per distance block; bounds memory to ~CHUNK x supplies floats


def gaussian_weight(d: np.ndarray, d0: float) -> np.ndarray:
    """1 at d=0, 0 at d>=d0, Gaussian in between (Dai 2010's Gaussian 2SFCA)."""
    e = np.exp(-0.5)
    w = (np.exp(-0.5 * (d / d0) ** 2) - e) / (1.0 - e)
    return np.where(d < d0, w, 0.0).astype(np.float32)


def full_catchment_weight(sup_xy: np.ndarray, origin: np.ndarray, d0: float) -> np.ndarray:
    """Per supply point: the sum of w over *every* lattice position of the
    grid within d0 - inside BBMP or not - i.e. what the seen-cell sum would be
    if the catchment were never cut. Summing on the same lattice (rather than
    using the continuous integral) matters: at 200 m cells an 800 m catchment
    holds only ~50 cells, and the smooth integral is off by enough that most
    interior bus stops would look "cut" (found on the first run: 78%)."""
    k = int(np.ceil(d0 / CELL_M)) + 1
    offs = np.arange(-k, k + 1) * CELL_M
    ox, oy = np.meshgrid(offs, offs)
    ox, oy = ox.ravel(), oy.ravel()
    # Position of each supply point relative to the nearest lattice node.
    rel = (sup_xy - origin) / CELL_M
    frac = (rel - np.round(rel)) * CELL_M
    out = np.empty(len(sup_xy))
    for i in range(0, len(sup_xy), 2000):
        f = frac[i:i + 2000]
        dx = ox[None, :] - f[:, 0:1]
        dy = oy[None, :] - f[:, 1:2]
        out[i:i + 2000] = gaussian_weight(np.sqrt(dx * dx + dy * dy), d0).sum(axis=1)
    return out


def _block(cells_xy: np.ndarray, sup_xy: np.ndarray, d0: float):
    d = np.sqrt(((cells_xy[:, None, :] - sup_xy[None, :, :]) ** 2).sum(axis=2)).astype(np.float32)
    return d, gaussian_weight(d, d0)


def grid_origin(cells_xy: np.ndarray) -> np.ndarray:
    """A lattice node of the grid (cells sit at origin + i*CELL_M)."""
    return cells_xy[0]


def two_step(cells_xy, cells_pop, sup_xy, sup_s, d0) -> dict:
    """Gaussian 2SFCA with edge correction. Returns per-cell `access` (supply
    per person), `reach` (distance-weighted supply within reach) and
    `nearest_m` (distance to the nearest supply point), plus per-supply
    `ratio` (R_j), `demand` and `inside_share` (f_j)."""
    n_sup = len(sup_xy)
    demand_seen = np.zeros(n_sup)
    weight_seen = np.zeros(n_sup)
    for i in range(0, len(cells_xy), _CHUNK):
        _, w = _block(cells_xy[i:i + _CHUNK], sup_xy, d0)
        demand_seen += cells_pop[i:i + _CHUNK] @ w
        weight_seen += w.sum(axis=0)
    full = full_catchment_weight(sup_xy, grid_origin(cells_xy), d0)
    inside_share = np.clip(np.divide(weight_seen, full, out=np.zeros(n_sup), where=full > 0), 0.0, 1.0)
    demand = np.divide(demand_seen, inside_share, out=np.zeros(n_sup), where=inside_share > 0)
    ratio = np.divide(sup_s, demand, out=np.zeros(n_sup), where=demand > 0)

    access = np.zeros(len(cells_xy))
    reach = np.zeros(len(cells_xy))
    nearest = np.full(len(cells_xy), np.inf)
    for i in range(0, len(cells_xy), _CHUNK):
        d, w = _block(cells_xy[i:i + _CHUNK], sup_xy, d0)
        access[i:i + _CHUNK] = w @ ratio
        reach[i:i + _CHUNK] = w @ sup_s
        if n_sup:
            nearest[i:i + _CHUNK] = d.min(axis=1)
    return {"access": access, "reach": reach, "nearest_m": nearest,
            "ratio": ratio, "demand": demand, "inside_share": inside_share}


def ward_mean(values: np.ndarray, cells_ward: np.ndarray, cells_pop: np.ndarray, ward_nos) -> np.ndarray:
    """Population-weighted mean of a per-cell value for each ward, in the
    order of `ward_nos`."""
    order = {w: i for i, w in enumerate(ward_nos)}
    idx = np.array([order[w] for w in cells_ward])
    num = np.bincount(idx, weights=values * cells_pop, minlength=len(ward_nos))
    den = np.bincount(idx, weights=cells_pop, minlength=len(ward_nos))
    return num / den


def weighted_median(values: np.ndarray, weights: np.ndarray) -> float:
    order = np.argsort(values)
    cum = np.cumsum(weights[order])
    return float(values[order][np.searchsorted(cum, cum[-1] / 2.0)])


# --- Building the grid and supplies (offline scripts only: needs shapely) ----

def _to_utm():
    from pyproj import Transformer
    return Transformer.from_crs("EPSG:4326", "EPSG:32643", always_xy=True).transform


def load_cell_weights() -> dict | None:
    """Per-cell population weights from a gridded product, if adopted (see
    scripts/fetch_external_data.py gridded_population()). None = even spread."""
    if not CELL_WEIGHTS_PATH.exists():
        return None
    d = np.load(CELL_WEIGHTS_PATH, allow_pickle=False)
    return {"cells_xy": d["cells_xy"], "weight": d["weight"], "source": str(d["source"]),
            "blocked": d["blocked"] if "blocked" in d.files else None}


def build_grid(ward_population: dict[int, float], cell_weights: dict | None = None) -> dict:
    """200 m cells over the wards. Returns cells_xy (UTM), cells_ward and
    cells_pop: each ward's census population spread over its cells, in
    proportion to `cell_weights` if given (dasymetric - the ward total is
    always exactly the census figure), else equally. A ward whose cells all
    have zero weight falls back to an equal split."""
    import json
    from shapely.geometry import Point, shape
    from shapely.ops import transform
    from shapely.strtree import STRtree

    to_utm = _to_utm()
    feats = json.loads(BOUNDARIES_PATH.read_text())["features"]
    wards = [(int(f["properties"]["WARD_NO"]), transform(to_utm, shape(f["geometry"])))
             for f in feats if f["properties"].get("WARD_NO") is not None]
    minx = min(g.bounds[0] for _, g in wards)
    miny = min(g.bounds[1] for _, g in wards)
    maxx = max(g.bounds[2] for _, g in wards)
    maxy = max(g.bounds[3] for _, g in wards)
    xs = np.arange(minx + CELL_M / 2, maxx, CELL_M)
    ys = np.arange(miny + CELL_M / 2, maxy, CELL_M)
    tree = STRtree([g for _, g in wards])
    cells, owner = [], []
    for x in xs:
        for y in ys:
            p = Point(x, y)
            for i in tree.query(p):
                if wards[i][1].contains(p):
                    cells.append((x, y))
                    owner.append(wards[i][0])
                    break
    # A ward too small or thin to hold a cell centre still needs a cell.
    present = set(owner)
    for wn, g in wards:
        if wn not in present:
            p = g.representative_point()
            cells.append((p.x, p.y))
            owner.append(wn)
    cells_xy = np.array(cells)
    cells_ward = np.array(owner)
    counts = {wn: int((cells_ward == wn).sum()) for wn, _ in wards}
    cells_pop = np.array([ward_population[w] / counts[w] for w in cells_ward])
    source = "even spread within each ward"
    if cell_weights is not None:
        if (cell_weights["cells_xy"].shape != cells_xy.shape
                or not np.allclose(cell_weights["cells_xy"], cells_xy)):
            raise ValueError("Cell weights don't match the grid; re-run scripts/fetch_external_data.py")
        w = cell_weights["weight"].astype(float)
        for wn, _ in wards:
            m = cells_ward == wn
            s = w[m].sum()
            if s > 0:
                cells_pop[m] = ward_population[wn] * w[m] / s
        source = cell_weights["source"]
    return {"cells_xy": cells_xy, "cells_ward": cells_ward, "cells_pop": cells_pop,
            "ward_nos": [wn for wn, _ in wards], "population_source": source}


def supply_points(category: str) -> tuple[np.ndarray, np.ndarray]:
    """(xy in UTM metres, supply per point) for a category."""
    from backend.osm import park_polygons, weighted_points

    to_utm = _to_utm()
    if category != "parks":
        pts = weighted_points(category)
        xy = np.array([to_utm(lon, lat) for lon, lat, _ in pts]).reshape(-1, 2)
        return xy, np.array([s for _, _, s in pts], dtype=float)

    from shapely.geometry import Point, shape
    from shapely.ops import transform
    from shapely.prepared import prep

    xy, supply = [], []
    for geom in park_polygons():
        poly = transform(to_utm, shape(geom))
        area_ha = poly.area / 10_000
        x0, y0, x1, y1 = poly.bounds
        inside = []
        if poly.area >= PARK_LATTICE_M ** 2:
            pp = prep(poly)
            for x in np.arange(x0 + PARK_LATTICE_M / 2, x1, PARK_LATTICE_M):
                for y in np.arange(y0 + PARK_LATTICE_M / 2, y1, PARK_LATTICE_M):
                    if pp.contains(Point(x, y)):
                        inside.append((x, y))
        if not inside:
            p = poly.representative_point()
            inside = [(p.x, p.y)]
        xy.extend(inside)
        supply.extend([area_ha / len(inside)] * len(inside))
    return np.array(xy), np.array(supply)


def park_median_area_ha() -> float:
    """Size assumed for one new park in the Recommendation Engine."""
    from shapely.geometry import shape
    from shapely.ops import transform
    from backend.osm import park_polygons

    to_utm = _to_utm()
    return float(np.median([transform(to_utm, shape(g)).area / 10_000 for g in park_polygons()]))
