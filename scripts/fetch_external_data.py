"""
Fetches and prepares the non-OSM-point data sources adopted on 2026-11-11,
each only after it was tested against what it replaced (see CLAUDE.md,
"Data-source upgrade" note, for the evidence):

1. Ward population, 2011 Census  -> data/processed/ward_population.csv
   The boundary file's POP_TOTAL turned out to be the *2001* Census (it sums
   to exactly 58,40,155, BBMP's 2001 figure; 2011 is 84,43,675). OpenCity's
   "BBMP Ward-wise Public Goods" dataset carries the real 2011 figure per
   ward. Both are kept: pop_2001 (the old POP_TOTAL) and pop_2011.

2. Schools: official KGIS school locations -> data/raw/official/kgis_schools.geojson
   OSM held only 1,411 of the 4,965 schools inside BBMP (28%), and how well a
   ward was mapped correlated 0.64 with its Accessibility score. KGIS
   (Karnataka GIS, via OpenCity) has every recognised school with coordinates.

3. Bus service: weekday departures per stop -> data/raw/bmtc/stop_weekday_departures.csv
   From the community BMTC GTFS feed (Vonter/bmtc-gtfs, scraped from the
   Namma BMTC app - unofficial, refreshed daily). A stop with 2 buses a day
   no longer counts the same as one with 1,000.

4. Parks: public green area -> data/raw/osm/public_parks.geojson
   OSM leisure=park polygons, minus access=private/no (gated-community
   parks), minus natural=water (many "Lake Park" polygons include the lake).

Downloads are cached in data/cache/ (gitignored); delete a file there to
force a refresh. Overpass is retried because it is often busy.

Run with: .venv/bin/python scripts/fetch_external_data.py
"""
from pathlib import Path

import io
import json
import re
import sys
import time
import urllib.parse
import urllib.request
import zipfile

import pandas as pd
from pyproj import Transformer
from shapely.geometry import Polygon, mapping, shape
from shapely.ops import transform, unary_union

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "data/cache"
BOUNDARIES_PATH = ROOT / "data/boundaries/198wards.geojson"
USER_AGENT = "BengaluruUrbanIntelligencePlatform/1.0 (civic data research project)"

PUBLIC_GOODS_URL = ("https://data.opencity.in/dataset/9a628682-af88-4302-96ca-bf6025ac7a37/resource/"
                    "2ddeb218-aa84-48d8-a6ea-3d0108413557/download/821a58f6-3d7a-4e98-91aa-2356580d4ba6.csv")
KGIS_SCHOOLS_URL = ("https://data.opencity.in/dataset/947c79ea-7377-463d-8aae-2816b423b94f/resource/"
                    "93d55d2b-5d5f-4f8c-b46f-03f294867a9a/download/bd02f7b2-4c06-4e5d-9ecd-b78a1a142761.kml")
GTFS_URL = "https://github.com/Vonter/bmtc-gtfs/raw/main/gtfs/bmtc.zip"
OVERPASS_URL = "https://overpass-api.de/api/interpreter"
BBOX = "12.80,77.40,13.20,77.85"

_to_utm = Transformer.from_crs("EPSG:4326", "EPSG:32643", always_xy=True).transform
_to_wgs = Transformer.from_crs("EPSG:32643", "EPSG:4326", always_xy=True).transform


def download(url: str, name: str, data: bytes | None = None, attempts: int = 4) -> Path:
    dest = CACHE / name
    if dest.exists():
        return dest
    CACHE.mkdir(parents=True, exist_ok=True)
    for attempt in range(1, attempts + 1):
        req = urllib.request.Request(url, data=data, headers={"User-Agent": USER_AGENT})
        try:
            body = urllib.request.urlopen(req, timeout=300).read()
            if name.endswith(".json") and not body.lstrip().startswith(b"{"):
                raise RuntimeError("Overpass returned an error page (server busy)")
            dest.write_bytes(body)
            return dest
        except Exception as exc:  # noqa: BLE001 - report and retry
            print(f"  {name}: attempt {attempt} failed ({exc})")
            time.sleep(20 * attempt)
    raise SystemExit(f"Could not download {url}")


def overpass(query: str, name: str) -> list[dict]:
    body = urllib.parse.urlencode({"data": query}).encode()
    return json.loads(download(OVERPASS_URL, name, data=body).read_text())["elements"]


def ward_population() -> None:
    raw = pd.read_csv(download(PUBLIC_GOODS_URL, "bbmp_ward_public_goods.csv"))
    raw["ward_no"] = pd.to_numeric(raw["Ward_No"], errors="coerce")
    raw = raw[raw["ward_no"].notna()]
    geo = json.loads(BOUNDARIES_PATH.read_text())
    pop_2001 = {int(f["properties"]["WARD_NO"]): float(f["properties"]["POP_TOTAL"]) for f in geo["features"]}
    out = pd.DataFrame({
        "ward_no": raw["ward_no"].astype(int),
        "pop_2011": pd.to_numeric(raw["Population (2011)"], errors="coerce").astype(int),
        "households_2011": pd.to_numeric(raw["Households # (Census 2011)"], errors="coerce").astype(int),
    })
    out["pop_2001"] = out["ward_no"].map(pop_2001).astype(int)
    # Self-check: the dataset's own decadal growth column must match
    # pop_2011 / our 2001 figure, or the two sources aren't the same wards.
    stated = pd.to_numeric(raw["Decadal popn growth rate % 2011/2001"].astype(str).str.rstrip("%"), errors="coerce")
    implied = (out["pop_2011"] / out["pop_2001"] - 1) * 100
    gap = (stated.to_numpy() - implied.to_numpy())
    if len(out) != 198 or abs(gap).max() > 3:
        raise SystemExit(f"Ward population check failed: {len(out)} wards, max growth gap {abs(gap).max():.1f} pts")
    out["growth_2001_2011_pct"] = implied.round(2)
    # Ward area from the boundary geometry (UTM metres), not the file's
    # AREA_SQ_KM: that field lists ward 164 (Vidyapeeta) as 34,535 sq km
    # against a true 1.24. Geometry areas agree with the other 197 wards
    # (within 10%) and sum to 711.6 sq km vs the official 709.1.
    areas = {int(f["properties"]["WARD_NO"]): transform(_to_utm, shape(f["geometry"])).area / 1e6
             for f in geo["features"]}
    out["area_sq_km"] = out["ward_no"].map(areas).round(2)
    out = out.sort_values("ward_no")
    path = ROOT / "data/processed/ward_population.csv"
    out.to_csv(path, index=False)
    print(f"ward_population: 198 wards, 2001 total {out.pop_2001.sum():,} -> 2011 total {out.pop_2011.sum():,}")


# KGIS has no management field, so government schools are recognised by name:
# "GOVERNMENT/GOVT ...", the standard abbreviations (GLPS, GHPS, GUHPS, GMPS,
# GTHPS... = Government Lower/Higher/Urdu/Model/Tamil Primary School), GHS,
# BBMP / Corporation schools and Karnataka Public Schools. Checked by hand
# (2026-11-12): the matches are government schools; names like "KHPS" or
# "... HPS" without the G are private and are deliberately not matched.
GOVT_SCHOOL = re.compile(r"\b(GOVERNMENT|GOVT|G[A-Z]{0,3}(LPS|HPS|MPS)|GHS|BBMP|KARNATAKA PUBLIC SCHOOL|KPS|CORPORATION)\b", re.I)
# Categories that teach primary (classes 1-5) and/or upper primary (6-8).
PRIMARY_CATEGORIES = {
    "Primary", "Primary with Upper Primary", "PrimarywithUpperPrimary", "Pr. Up Pr. and Secondary Only",
    "Pr.UpPr.andSecondaryOnly", "Pr. with Up.Pr. sec. and H.Sec.", "Upper Primary only", "Upper Pr. and Secondary",
}


def kgis_schools() -> None:
    kml = download(KGIS_SCHOOLS_URL, "kgis_schools.kml").read_text(encoding="utf-8")
    features = []
    for pm in re.findall(r"<Placemark.*?</Placemark>", kml, re.S):
        fields = dict(re.findall(r'<SimpleData name="([^"]+)">([^<]*)</SimpleData>', pm))
        c = re.search(r"<coordinates>\s*([-\d.]+),([-\d.]+)", pm)
        if not c:
            continue
        features.append({
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [float(c.group(1)), float(c.group(2))]},
            "properties": {"name": fields.get("SCHName"), "category": fields.get("Category"),
                           "kgis_id": fields.get("KGISSCHID"),
                           "government": bool(GOVT_SCHOOL.search(fields.get("SCHName") or "")),
                           "primary": fields.get("Category") in PRIMARY_CATEGORIES},
        })
    path = ROOT / "data/raw/official/kgis_schools.geojson"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"type": "FeatureCollection", "features": features}))
    gov = sum(1 for f in features if f["properties"]["government"] and f["properties"]["primary"])
    print(f"kgis_schools: {len(features)} schools (Bengaluru Urban district), {gov} government primary")


KGIS_HEALTH = "https://kgis.ksrsac.in/kgismaps1/rest/services/Health/Health/MapServer/{layer}/query"


def kgis_health_centres() -> None:
    """Public primary health centres (urban PHCs, rural PHCs at the edge, and
    community health centres) from the Karnataka GIS health layer - the
    state's own registry, with national facility IDs. Centres the 2019 status
    marks as discontinued ("N-Discord") are dropped."""
    out = []
    for layer, prefix in ((5, "HEALTH.dbo.PHC_TBL."), (4, "HEALTH.DBO.CHC_TBL.")):
        q = urllib.parse.urlencode({
            "geometry": "77.40,12.80,77.85,13.20", "geometryType": "esriGeometryEnvelope", "inSR": 4326,
            "spatialRel": "esriSpatialRelIntersects", "where": "1=1", "outFields": "*", "outSR": 4326, "f": "geojson"})
        data = json.loads(download(f"{KGIS_HEALTH.format(layer=layer)}?{q}", f"kgis_health_{layer}.geojson").read_text())
        for f in data["features"]:
            p = f["properties"]
            if "Discord" in str(p.get(prefix + "AvailableStatus2019")):
                continue
            out.append({"type": "Feature", "geometry": f["geometry"], "properties": {
                "name": p.get(prefix + "FacilityName"),
                "type": p.get(prefix + "ServicesType"),
                "beds": p.get(prefix + "BedCount"),
                "serves_slum": p.get(prefix + "ServingUrbanSlum"),
                "nin": p.get(prefix + "NIN_No"),
            }})
    path = ROOT / "data/raw/official/kgis_health_centres.geojson"
    path.write_text(json.dumps({"type": "FeatureCollection", "features": out}))
    print(f"kgis_health_centres: {len(out)} public health centres")


def bmtc_departures() -> None:
    z = zipfile.ZipFile(download(GTFS_URL, "bmtc_gtfs.zip"))
    stops = pd.read_csv(z.open("stops.txt"))
    cal = pd.read_csv(z.open("calendar.txt"))
    trips = pd.read_csv(z.open("trips.txt"), usecols=["trip_id", "service_id"])
    # A representative weekday: every trip whose service runs on Wednesday.
    weekday_trips = set(trips[trips["service_id"].isin(cal.loc[cal["wednesday"] == 1, "service_id"])]["trip_id"])
    deps = pd.Series(dtype=float)
    for chunk in pd.read_csv(z.open("stop_times.txt"), usecols=["trip_id", "stop_id"], chunksize=2_000_000):
        deps = deps.add(chunk[chunk["trip_id"].isin(weekday_trips)].groupby("stop_id").size(), fill_value=0)
    stops["weekday_departures"] = stops["stop_id"].map(deps).fillna(0).astype(int)
    out = stops[stops["weekday_departures"] > 0][["stop_id", "stop_name", "stop_lat", "stop_lon", "weekday_departures"]]
    path = ROOT / "data/raw/bmtc/stop_weekday_departures.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(path, index=False)
    print(f"bmtc: {len(out)} stops with weekday service, {out.weekday_departures.sum():,} weekday departures")


def _polygons(elements: list[dict], skip=lambda tags: False) -> list[Polygon]:
    out = []
    for e in elements:
        if skip(e.get("tags", {})):
            continue
        if e["type"] == "way":
            rings = [e["geometry"]] if e.get("geometry") else []
        else:
            rings = [m["geometry"] for m in e.get("members", []) if m.get("role") == "outer" and m.get("geometry")]
        for ring in rings:
            coords = [(p["lon"], p["lat"]) for p in ring]
            if len(coords) >= 4 and coords[0] == coords[-1]:
                out.append(transform(_to_utm, Polygon(coords)).buffer(0))
    return out


def public_parks() -> None:
    parks = overpass(f'[out:json][timeout:240];(way["leisure"="park"]({BBOX});'
                     f'relation["leisure"="park"]({BBOX}););out geom;', "osm_parks.json")
    water = overpass(f'[out:json][timeout:240];(way["natural"="water"]({BBOX});'
                     f'relation["natural"="water"]({BBOX}););out geom;', "osm_water.json")
    green = unary_union(_polygons(parks, skip=lambda t: t.get("access") in ("private", "no")))
    green = green.difference(unary_union(_polygons(water)))
    pieces = [g for g in getattr(green, "geoms", [green]) if g.area >= 100]  # drop slivers < 100 m2
    features = [{"type": "Feature", "properties": {"area_m2": round(g.area, 1)},
                 "geometry": mapping(transform(_to_wgs, g))} for g in pieces]
    path = ROOT / "data/raw/osm/public_parks.geojson"
    path.write_text(json.dumps({"type": "FeatureCollection", "features": features}))
    print(f"public_parks: {len(features)} polygons, {sum(g.area for g in pieces) / 1e6:.2f} km2")


GHSL_TILE_URL = ("https://jeodpp.jrc.ec.europa.eu/ftp/jrc-opendata/GHSL/{family}/"
                 "{product}_E{e}_GLOBE_R2023A_54009_100/V1-0/tiles/{product}_E{e}_GLOBE_R2023A_54009_100_V1_0_R8_C26.zip")


def _ghsl_tile(product: str, e: int) -> Path:
    """Download (cached) and unzip one GHSL R2023A 100 m tile covering BBMP."""
    family = "GHS_POP_GLOBE_R2023A" if product == "GHS_POP" else "GHS_BUILT_V_GLOBE_R2023A"
    z = download(GHSL_TILE_URL.format(family=family, product=product, e=e), f"gridded/{product}_E{e}_R8_C26.zip")
    tif = z.with_suffix(".tif")
    if not tif.exists():
        with zipfile.ZipFile(z) as zf:
            member = next(n for n in zf.namelist() if n.endswith(".tif"))
            tif.write_bytes(zf.read(member))
    return tif


def gridded_population() -> None:
    """Where people live *within* each ward: residential built volume from
    GHS-BUILT-V R2023A (JRC, 100 m; total volume minus non-residential),
    blended to the census date (0.8 x 2010 + 0.2 x 2015), summed into the
    200 m access grid. Written as per-cell weights; access_model.build_grid
    rescales each ward to its exact 2011 Census total, so only the pattern
    inside a ward comes from GHSL.

    Why residential volume rather than GHS-POP itself: inside each of its
    census input units GHS-POP *is* residential volume times a constant, but
    those constants differ ~40x between the units covering BBMP (an input
    artefact), and the jump runs through the middle of some wards. Residential
    volume is the same pattern without that cliff. Evidence:
    scripts/evaluate_gridded_population.py and the CLAUDE.md note."""
    import numpy as np
    import gridded_population as gp
    from backend import access_model as am

    vol = {}
    for e in (2010, 2015):
        total = gp.read_pixels(_ghsl_tile("GHS_BUILT_V", e))
        nres = gp.read_pixels(_ghsl_tile("GHS_BUILT_V_NRES", e))
        if not np.allclose(total[0], nres[0]):
            raise SystemExit("GHS-BUILT-V total and non-residential tiles are not on the same grid")
        vol[e] = (total[0], np.clip(total[1] - nres[1], 0, None))
    xy = vol[2010][0]
    v = 0.8 * vol[2010][1] + 0.2 * vol[2015][1]
    wards = gp.ward_geoms_utm()
    pw = gp.pixel_wards(xy, wards)
    pops = {int(r.ward_no): float(r.pop_2011) for r in pd.read_csv(ROOT / "data/processed/ward_population.csv").itertuples()}
    grid = am.build_grid(pops)  # even spread: just for the cell layout
    weight = gp.pixels_to_grid(xy, v, pw, grid["cells_xy"], grid["cells_ward"])
    # Cells inside defence land or airports: the Recommendation Engine never
    # proposes a site there (backend/recommender.py).
    import shapely
    els = overpass(f'[out:json][timeout:180];(way["landuse"="military"]({BBOX});relation["landuse"="military"]({BBOX});'
                   f'way["aeroway"="aerodrome"]({BBOX});relation["aeroway"="aerodrome"]({BBOX}););out geom;',
                   "osm_military_aerodrome.json")
    off_limits = unary_union(_polygons(els))
    blocked = shapely.contains_xy(off_limits, grid["cells_xy"][:, 0], grid["cells_xy"][:, 1])
    np.savez_compressed(am.CELL_WEIGHTS_PATH, cells_xy=grid["cells_xy"], weight=weight, blocked=blocked,
                        source=np.array("residential building volume, GHS-BUILT-V R2023A (JRC), 2011 blend, "
                                        "scaled to each ward's 2011 Census total"))
    empty = [w for w in pops if weight[grid["cells_ward"] == w].sum() <= 0]
    print(f"Gridded population weights: {len(weight):,} cells, {int((weight <= 0).sum()):,} with no housing, "
          f"{int(blocked.sum()):,} on defence land/airports; "
          f"wards falling back to an even spread: {empty or 'none'}")


if __name__ == "__main__":
    ward_population()
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from build_frontend_data import build_wards
    build_wards()  # the map's static copy of the ward boundaries carries these populations/areas
    kgis_schools()
    kgis_health_centres()
    bmtc_departures()
    public_parks()
    gridded_population()
