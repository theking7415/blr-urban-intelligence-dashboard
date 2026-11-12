"""
Should the access grid use a gridded population product, which one, and how?

Candidates (see CLAUDE.md "Gridded population" note for why these files):
  GHSL  GHS-POP R2023A, 100 m Mollweide tile R8_C26, epochs 2000-2025.
        2011 = 0.8 * E2010 + 0.2 * E2015 (census date 1 March 2011).
  WP    WorldPop Global1 unconstrained 2011, 100 m (ind_ppp_2011.tif).
        The newer Global2 (R2025A) was rejected without download: its India
        input is state-level and it puts BBMP at ~6.0M, below 2011's 8.44M.

Neither product used ward data (both take India's 2011 Census at taluk
level), so our 198 ward totals are a genuine out-of-sample test.

Tests
  T1  Raw ward totals vs 2011 Census ("use as is" viability).
  T2  Allocation skill inside a known total: scale the product to each
      assembly constituency's census total (27 ACs, ~7 wards each) and
      predict the wards within it. Baselines: split by area (what our even
      spread implies) and by grid-cell count. This is the test that matters
      for "scale each ward to census, keep the product's pattern inside it".
  T3  People placed where nobody lives: share on OSM water, public parks,
      industrial / military / airport land.
  T4  Change 2001 -> 2011 per ward vs the census (only relevant if a later
      epoch were to be used as is).
Option A (as is) vs B (scale each ward to its census total) is decided from
T1/T2/T4; T3 is checked for both.

Run: .venv/bin/python scripts/evaluate_gridded_population.py
Writes data/processed/gridded_population_eval.json.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import shapely
from pyproj import Transformer
from shapely.geometry import shape
from shapely.ops import transform, unary_union

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gridded_population as gp  # noqa: E402
from gridded_population import ROOT  # noqa: E402
from backend import access_model as am  # noqa: E402

CACHE = ROOT / "data/cache"
GRID_DIR = CACHE / "gridded"
GHSL = {e: GRID_DIR / f"GHS_POP_E{e}_GLOBE_R2023A_54009_100_V1_0_R8_C26.tif" for e in (2000, 2010, 2015, 2020, 2025)}
BUILT_V = {e: GRID_DIR / f"GHS_BUILT_V_E{e}_GLOBE_R2023A_54009_100_V1_0_R8_C26.tif" for e in (2010, 2015)}
BUILT_V_NRES = {e: GRID_DIR / f"GHS_BUILT_V_NRES_E{e}_GLOBE_R2023A_54009_100_V1_0_R8_C26.tif" for e in (2010, 2015)}
BOOTSTRAP = 2000
WP_2011 = GRID_DIR / "ind_ppp_2011_bbmp.tif"  # cropped from ind_ppp_2011.tif
OUT = ROOT / "data/processed/gridded_population_eval.json"

to_utm = Transformer.from_crs("EPSG:4326", "EPSG:32643", always_xy=True).transform


def spearman(a, b):
    return float(pd.Series(a).rank().corr(pd.Series(b).rank()))


def err_stats(pred: pd.Series, truth: pd.Series) -> dict:
    ape = (pred / truth - 1).abs() * 100
    lr = np.log(pred.clip(lower=1) / truth)
    return {
        "spearman": round(spearman(pred, truth), 3),
        "median_abs_pct_err": round(float(ape.median()), 1),
        "mean_abs_pct_err": round(float(ape.mean()), 1),
        "share_within_20pct": round(float((ape <= 20).mean()), 3),
        "log_ratio_sd": round(float(lr.std()), 3),
    }


def osm_polys(path: Path, keep=lambda tags: True):
    from shapely.geometry import Polygon
    els = json.loads(path.read_text())["elements"]
    out = []
    for e in els:
        tags = e.get("tags", {})
        if not keep(tags):
            continue
        rings = []
        if e["type"] == "way" and "geometry" in e:
            rings = [e["geometry"]]
        elif e["type"] == "relation":
            rings = [m["geometry"] for m in e.get("members", []) if m.get("role") == "outer" and "geometry" in m]
        for r in rings:
            if len(r) >= 4:
                p = Polygon([to_utm(pt["lon"], pt["lat"]) for pt in r])
                if p.is_valid and p.area > 0:
                    out.append(p)
    return unary_union(out) if out else None


def share_inside(geom, pix_xy, vals, inside_bbmp) -> float:
    if geom is None:
        return float("nan")
    m = inside_bbmp.copy()
    m[m] = shapely.contains_xy(geom, pix_xy[m, 0], pix_xy[m, 1])
    return float(vals[m].sum() / vals[inside_bbmp].sum())


def compare_1km(wp_path: Path, fine: dict, wards, ward_nos, census, area, ac) -> dict:
    """`fine` = {name: (pixel_xy_utm, values)} for 100 m products to bin into
    WorldPop's 1 km cells."""
    import rasterio
    from rasterio.windows import from_bounds

    with rasterio.open(wp_path) as src:
        win = from_bounds(*gp.BBOX_LONLAT, src.transform).round_offsets().round_lengths()
        wp = src.read(1, window=win, masked=True).astype("float64").filled(0.0).clip(min=0)
        t = src.window_transform(win)
    to_ll = Transformer.from_crs("EPSG:32643", "EPSG:4326", always_xy=True).transform
    binned = {}
    for name, (fxy, fv) in fine.items():
        lon, lat = to_ll(fxy[:, 0], fxy[:, 1])
        col = np.floor((np.asarray(lon) - t.c) / t.a).astype(int)
        row = np.floor((np.asarray(lat) - t.f) / t.e).astype(int)
        ok = (col >= 0) & (col < wp.shape[1]) & (row >= 0) & (row < wp.shape[0])
        arr = np.zeros_like(wp)
        np.add.at(arr, (row[ok], col[ok]), fv[ok])
        binned[name] = arr

    # identical sub-point spreading for both
    k = 10
    sub = (np.arange(k) + 0.5) / k
    rr, cc = np.indices(wp.shape)
    pts_lon = (t.c + (cc[..., None, None] + sub[None, None, None, :]) * t.a)
    pts_lat = (t.f + (rr[..., None, None] + sub[None, None, :, None]) * t.e)
    pts_lon = np.broadcast_to(pts_lon, wp.shape + (k, k)).ravel()
    pts_lat = np.broadcast_to(pts_lat, wp.shape + (k, k)).ravel()
    ux, uy = to_utm(pts_lon, pts_lat)
    sxy = np.column_stack([ux, uy])
    spw = gp.pixel_wards(sxy, wards)
    out = {}
    ac_census = census.groupby(ac).sum()
    preds = {}
    for name, arr in (("WorldPop_1km", wp), *binned.items()):
        vals = np.repeat(arr.ravel(), k * k) / (k * k)
        tot = pd.Series(gp.ward_totals(vals, spw, ward_nos))
        raw = tot * census.sum() / tot.sum()
        within = tot.clip(lower=1e-9) / tot.clip(lower=1e-9).groupby(ac).transform("sum") * ac.map(ac_census)
        out[name] = {"bbmp_total_2011": int(tot.sum()), "T1_raw_ward": err_stats(raw, census),
                     "T2_within_AC": err_stats(within, census)}
        preds[name] = within
    area_pred = area / area.groupby(ac).transform("sum") * ac.map(ac_census)
    out["baseline_area_T2"] = err_stats(area_pred, census)
    out["bootstrap"] = {f"{n}_minus_WorldPop_1km": bootstrap_diff(preds[n], preds["WorldPop_1km"], census, ac)
                        for n in binned}
    out["bootstrap"]["WorldPop_1km_minus_area"] = bootstrap_diff(preds["WorldPop_1km"], area_pred, census, ac)
    return out


def bootstrap_diff(pred_a: pd.Series, pred_b: pd.Series, truth: pd.Series, groups: pd.Series) -> dict:
    """95% interval for (a - b) on log-ratio SD and median abs % error,
    resampling whole groups (ACs) with replacement. Deterministic seed."""
    rng = np.random.default_rng(0)
    gs = groups.unique()
    la, lb = np.log(pred_a / truth), np.log(pred_b / truth)
    ea, eb = (pred_a / truth - 1).abs() * 100, (pred_b / truth - 1).abs() * 100
    sd, md = [], []
    for _ in range(BOOTSTRAP):
        pick = rng.choice(gs, len(gs))
        idx = np.concatenate([groups.index[groups == g].to_numpy() for g in pick])
        sd.append(la[idx].std() - lb[idx].std())
        md.append(ea[idx].median() - eb[idx].median())
    q = lambda x: [round(float(v), 3) for v in np.quantile(x, [0.025, 0.5, 0.975])]  # noqa: E731
    return {"log_ratio_sd": q(sd), "median_abs_pct_err": q(md)}


def main() -> None:
    import rasterio  # noqa: F401  (fail early if missing)

    wards = gp.ward_geoms_utm()
    ward_nos = [w for w, _ in wards]
    feats = {int(f["properties"]["WARD_NO"]): f["properties"]
             for f in json.loads(am.BOUNDARIES_PATH.read_text())["features"]}
    pop = pd.read_csv(ROOT / "data/processed/ward_population.csv").set_index("ward_no")
    census = pop["pop_2011"].astype(float)
    census01 = pop["pop_2001"].astype(float)
    area = pop["area_sq_km"].astype(float)
    ac = pd.Series({w: feats[w]["ASS_CONST1"] for w in ward_nos})
    grid = am.build_grid(census.to_dict())
    cells_ward = grid["cells_ward"]
    ncells = pd.Series(cells_ward).value_counts()

    # Non-residential masks (UTM)
    masks = {
        "water": osm_polys(CACHE / "osm_water.json"),
        "public_parks": unary_union([transform(to_utm, shape(f["geometry"])) for f in
                                     json.loads((ROOT / "data/raw/osm/public_parks.geojson").read_text())["features"]]),
    }
    nonres = CACHE / "osm_nonresidential.json"
    if nonres.exists():
        masks["industrial"] = osm_polys(nonres, lambda t: t.get("landuse") == "industrial")
        masks["military_airport"] = osm_polys(nonres, lambda t: t.get("landuse") == "military" or t.get("aeroway") == "aerodrome")

    products: dict[str, tuple] = {}
    # GHSL: all epochs share one pixel grid, so ward assignment is done once.
    xy, v2010 = gp.read_pixels(GHSL[2010])
    pw = gp.pixel_wards(xy, wards)
    ghsl = {e: gp.read_pixels(GHSL[e])[1] for e in GHSL}
    ghsl[2011] = 0.8 * ghsl[2010] + 0.2 * ghsl[2015]
    products["GHSL"] = (xy, ghsl[2011], pw)
    # GHS-POP is, inside each of its input units, exactly residential built
    # volume times a per-unit constant (pop / residential volume takes only a
    # handful of values inside BBMP, the main ones 0.00024 / 0.00036 / 0.00968:
    # a 40x spread that is an input artefact). Residential volume itself is therefore GHS-POP's
    # pattern with the input-unit cliff removed - no boundary to guess.
    resv = {e: np.clip(gp.read_pixels(BUILT_V[e])[1] - gp.read_pixels(BUILT_V_NRES[e])[1], 0, None) for e in (2010, 2015)}
    products["GHSL_residential_volume"] = (xy, 0.8 * resv[2010] + 0.2 * resv[2015], pw)
    ratio = ghsl[2010][(pw > 0) & (resv[2010] > 100)] / resv[2010][(pw > 0) & (resv[2010] > 100)]
    distinct_ratios = sorted({float(f"{x:.2g}") for x in ratio})
    if WP_2011.exists():
        wxy, wv = gp.read_pixels(WP_2011)
        products["WorldPop"] = (wxy, wv, gp.pixel_wards(wxy, wards))

    report: dict = {"census_bbmp_2011": int(census.sum()),
                    "ghs_pop_per_residential_m3_distinct_values": distinct_ratios}
    for name, (pxy, vals, pwd) in products.items():
        r: dict = {}
        tot = pd.Series(gp.ward_totals(vals, pwd, ward_nos))
        r["bbmp_total_2011"] = int(tot.sum())
        # T1: raw, after matching the BBMP total (shares, not level)
        raw = tot * census.sum() / tot.sum()
        r["T1_raw_ward"] = err_stats(raw, census)
        r["T1_worst_ratio"] = {f"{feats[w]['WARD_NAME']} ({w})": round(float(raw[w] / census[w]), 2)
                               for w in (raw / census).sort_values().index[[0, 1, 2, -3, -2, -1]]}
        # T2: within-AC allocation skill vs baselines
        ac_census = census.groupby(ac).sum()
        def within_ac(weight: pd.Series) -> pd.Series:
            return weight / weight.groupby(ac).transform("sum") * ac.map(ac_census)
        prod_pred = within_ac(tot.clip(lower=1e-9))
        area_pred = within_ac(area)
        r["T2_within_AC"] = {
            "product": err_stats(prod_pred, census),
            "baseline_area": err_stats(area_pred, census),
            "baseline_cells": err_stats(within_ac(ncells.reindex(ward_nos).astype(float)), census),
            # All 27 ACs, resampled by AC: interval on (product - area) for
            # the spread of log errors and the median error. Negative = product
            # better. No subset chosen by the product's own errors.
            "bootstrap_product_minus_area": bootstrap_diff(prod_pred, area_pred, census, ac),
        }
        # T3: shares on land nobody lives on, for the product's own pattern
        inside = pwd > 0
        r["T3_share_of_pop_on"] = {k: round(share_inside(g, pxy, vals, inside), 4) for k, g in masks.items()}
        # Within-ward variation the product would add (coefficient of variation
        # of cell populations within a ward, population-weighted mean)
        cells = gp.pixels_to_grid(pxy, vals, pwd, grid["cells_xy"], cells_ward)
        cv = []
        for w in ward_nos:
            c = cells[cells_ward == w]
            if len(c) > 1 and c.mean() > 0:
                cv.append((c.std() / c.mean(), census[w]))
        cv = np.array(cv)
        r["within_ward_cv"] = round(float((cv[:, 0] * cv[:, 1]).sum() / cv[:, 1].sum()), 2)
        r["cells_with_zero_pop_share"] = round(float((cells <= 0.5).mean()), 3)
        report[name] = r

    # Census's own even spread for T3 comparison (what we have today)
    cxy = grid["cells_xy"]
    cp = grid["cells_pop"]
    report["current_even_spread"] = {"T3_share_of_pop_on": {
        k: round(float(cp[shapely.contains_xy(g, cxy[:, 0], cxy[:, 1])].sum() / cp.sum()), 4) if g is not None else None
        for k, g in masks.items()}}

    # T4: change 2001->2011 (GHSL E2000 -> 2011 blend) vs census
    t00 = pd.Series(gp.ward_totals(ghsl[2000], pw, ward_nos))
    t11 = pd.Series(gp.ward_totals(ghsl[2011], pw, ward_nos))
    g_pred = t11 / t00 - 1
    g_true = census / census01 - 1
    report["GHSL"]["T4_change_2001_2011"] = {
        "spearman_vs_census_growth": round(spearman(g_pred, g_true), 3),
        "foresight_proxy_benchmark": 0.74,
    }
    t20 = pd.Series(gp.ward_totals(ghsl[2020], pw, ward_nos))
    t25 = pd.Series(gp.ward_totals(ghsl[2025], pw, ward_nos))
    report["GHSL"]["bbmp_total_2020"] = int(t20.sum())
    report["GHSL"]["bbmp_total_2025"] = int(t25.sum())
    # Option A's only advantage would be recency. Ward shares in 2025 can't be
    # checked against a census, but if they still track the 2011 census no
    # better than 2011's own epoch did, the recency comes with the same defect.
    report["GHSL"]["T1_2025_shares_vs_2011_census"] = err_stats(t25 * census.sum() / t25.sum(), census)

    # Like-for-like at 1 km: WorldPop's own 1 km aggregate of its 2011 100 m
    # grid, against GHSL summed into exactly the same 1 km cells. Both are then
    # spread evenly inside each 1 km cell (10 x 10 sub-points), so any
    # difference comes from the products, not their resolution. Used when the
    # 1.85 GB WorldPop 100 m file can't be downloaded (its server drops long
    # transfers and ignores resume requests).
    wp1k = GRID_DIR / "ind_ppp_2011_1km.tif"
    if wp1k.exists():
        report["like_for_like_1km"] = compare_1km(
            wp1k, {"GHSL_at_same_1km": (xy, ghsl[2011]),
                   "ResVolume_at_same_1km": products["GHSL_residential_volume"][:2]},
            wards, ward_nos, census, area, ac)
    else:
        print("WorldPop 1 km file missing - skipping the like-for-like comparison")
    if not WP_2011.exists():
        print("WorldPop 100 m file missing (its server drops long downloads) - 100 m comparison skipped")

    # T3 on the layer actually used: each ward's census total spread over its
    # 200 m cells by the residential-volume weights, measured at cell centres
    # exactly like the even-spread baseline above.
    w = gp.pixels_to_grid(*products["GHSL_residential_volume"], cxy, cells_ward)
    adopted = am.build_grid(census.to_dict(), {"cells_xy": cxy, "weight": w, "source": "eval"})["cells_pop"]
    report["adopted_layer"] = {"T3_share_of_pop_on": {
        k: round(float(adopted[shapely.contains_xy(g, cxy[:, 0], cxy[:, 1])].sum() / adopted.sum()), 4)
        if g is not None else None for k, g in masks.items()}}
    report["T1_reference_area_spearman"] = round(spearman(area, census), 3)

    OUT.write_text(json.dumps(report, indent=2, ensure_ascii=False))
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
