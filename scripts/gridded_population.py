"""
Gridded population (WorldPop / GHSL) on the platform's 200 m access grid.

Shared by scripts/evaluate_gridded_population.py (which decides whether and
how to use a product) and scripts/fetch_external_data.py (which writes the
adopted layer). Offline only: needs rasterio, never imported by the backend.

The core operation is `pixels_to_grid`: every raster pixel inside BBMP is
assigned to the ward containing its centre (exact point-in-polygon, so ward
totals are exact), then to the nearest grid cell *of that ward*. Population
therefore never leaks across a ward boundary, which the dasymetric option
(scale each ward to its census total) depends on.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import shapely
from pyproj import Transformer
from shapely.geometry import shape
from shapely.ops import transform

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from backend import access_model as am  # noqa: E402

BBOX_LONLAT = (77.40, 12.80, 77.85, 13.20)  # minx, miny, maxx, maxy


def ward_geoms_utm() -> list[tuple[int, object]]:
    to_utm = Transformer.from_crs("EPSG:4326", "EPSG:32643", always_xy=True).transform
    feats = json.loads(am.BOUNDARIES_PATH.read_text())["features"]
    return [(int(f["properties"]["WARD_NO"]), transform(to_utm, shape(f["geometry"])))
            for f in feats if f["properties"].get("WARD_NO") is not None]


def read_pixels(path: Path) -> tuple[np.ndarray, np.ndarray]:
    """Pixel centres (UTM 43N metres) and values for the BBMP bbox.
    No-data and negative values become 0."""
    import rasterio
    from rasterio.windows import from_bounds

    with rasterio.open(path) as src:
        to_src = Transformer.from_crs("EPSG:4326", src.crs, always_xy=True).transform
        xs, ys = to_src([BBOX_LONLAT[0], BBOX_LONLAT[2], BBOX_LONLAT[0], BBOX_LONLAT[2]],
                        [BBOX_LONLAT[1], BBOX_LONLAT[1], BBOX_LONLAT[3], BBOX_LONLAT[3]])
        win = from_bounds(min(xs), min(ys), max(xs), max(ys), src.transform).round_offsets().round_lengths()
        data = src.read(1, window=win, masked=True).astype("float64").filled(0.0)
        t = src.window_transform(win)
        rows, cols = np.indices(data.shape)
        px = t.c + (cols + 0.5) * t.a + (rows + 0.5) * t.b
        py = t.f + (cols + 0.5) * t.d + (rows + 0.5) * t.e
        to_utm = Transformer.from_crs(src.crs, "EPSG:32643", always_xy=True).transform
        ux, uy = to_utm(px.ravel(), py.ravel())
    vals = np.clip(data.ravel(), 0.0, None)
    return np.column_stack([ux, uy]), vals


def pixel_wards(pix_xy: np.ndarray, wards) -> np.ndarray:
    """Ward number per pixel (0 = outside BBMP)."""
    out = np.zeros(len(pix_xy), dtype=np.int64)
    for wn, g in wards:
        minx, miny, maxx, maxy = g.bounds
        cand = np.flatnonzero((pix_xy[:, 0] >= minx) & (pix_xy[:, 0] <= maxx)
                              & (pix_xy[:, 1] >= miny) & (pix_xy[:, 1] <= maxy) & (out == 0))
        if len(cand):
            inside = shapely.contains_xy(g, pix_xy[cand, 0], pix_xy[cand, 1])
            out[cand[inside]] = wn
    return out


def pixels_to_grid(pix_xy, vals, pix_ward, cells_xy, cells_ward) -> np.ndarray:
    """Sum pixel values into grid cells, never across a ward boundary."""
    cell_pop = np.zeros(len(cells_xy))
    for wn in np.unique(pix_ward[pix_ward > 0]):
        p = np.flatnonzero(pix_ward == wn)
        c = np.flatnonzero(cells_ward == wn)
        if not len(c):
            continue
        # nearest cell of the same ward; chunked to bound memory
        for s in range(0, len(p), 4096):
            chunk = p[s:s + 4096]
            d2 = ((pix_xy[chunk, None, :] - cells_xy[None, c, :]) ** 2).sum(axis=2)
            np.add.at(cell_pop, c[d2.argmin(axis=1)], vals[chunk])
    return cell_pop


def ward_totals(vals, pix_ward, ward_nos) -> dict[int, float]:
    sums = np.bincount(pix_ward, weights=vals, minlength=max(ward_nos) + 1)
    return {int(w): float(sums[w]) for w in ward_nos}


def dasymetric(cell_pop: np.ndarray, cells_ward: np.ndarray, ward_target: dict[int, float]) -> np.ndarray:
    """Rescale each ward's cells so the ward sums to `ward_target`, keeping the
    product's pattern inside the ward. A ward the product puts nobody in falls
    back to an even spread."""
    out = np.zeros_like(cell_pop)
    for wn, target in ward_target.items():
        m = cells_ward == wn
        s = cell_pop[m].sum()
        out[m] = cell_pop[m] * (target / s) if s > 0 else target / m.sum()
    return out
