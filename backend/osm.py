"""
Which facilities count as existing, and where they come from.

Shared by scripts/compute_accessibility.py (scoring) and backend/recommender.py
(placement) so the two can never disagree about what already exists. Stdlib
only, so importing it costs the request path nothing.

Sources per category (2026-11-11 data-source upgrade - each switch was made
only after the new source tested better than the old; evidence in CLAUDE.md):

  schools         official KGIS school locations (data/raw/official/kgis_schools.geojson).
                  OSM held only 28% of the schools inside BBMP, and its gaps were
                  concentrated in poorly-mapped wards.
  public_hospitals   (2026-11-22: hospitals split into public and private, scored as
  private_hospitals  separate categories.) Public = the official KGIS health registry
                  (219 PHCs/UPHCs/CHCs) plus OSM amenity=hospital points that are
                  clearly public: tagged operator:type=government, or named
                  as one (Government/Govt, ESI, BBMP, Corporation, Referral, General
                  Hospital, PHC/UPHC/CHC, and the big state institutions - see
                  PUBLIC_HOSPITAL_NAME). An OSM point within DUPLICATE_M of a KGIS
                  centre is taken to be that centre and not counted twice.
                  Private = every other OSM hospital. OSM rarely records ownership
                  (118 of 1,136 points), so "not recognisably public" is treated as
                  private - the right default in Bengaluru, where most hospitals
                  are private, but a public hospital with an unusual name lands on
                  the private side.
  parks           OSM public park *polygons*, water bodies removed
                  (data/raw/osm/public_parks.geojson). Scored by area, not count.
  bus_stops       BMTC GTFS stops, weighted by weekday departures
                  (data/raw/bmtc/stop_weekday_departures.csv).
  metro_stations  OSM, filtered to operational stations (below).

Why metro stations need filtering: the raw Overpass pull has 91 features but
only 82 real, open stations - stop_position nodes duplicated Benniganahalli,
Kengeri and Challaghatta three times each, and "Nagawara (Proposed)" and
"Jayadeva Interchange (u/c)" don't exist yet. Raw files are left untouched on
purpose: filtering is a scoring decision, not a data correction.
"""
from __future__ import annotations

import csv
import json
import math
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OSM_DIR = ROOT / "data/raw/osm"
KGIS_SCHOOLS_PATH = ROOT / "data/raw/official/kgis_schools.geojson"
BUS_DEPARTURES_PATH = ROOT / "data/raw/bmtc/stop_weekday_departures.csv"
PUBLIC_PARKS_PATH = OSM_DIR / "public_parks.geojson"
KGIS_HEALTH_PATH = ROOT / "data/raw/official/kgis_health_centres.geojson"

# What one unit of each category means, for labels in the API and UI.
UNITS = {
    "schools": "schools",
    "public_hospitals": "public hospitals and health centres",
    "private_hospitals": "private hospitals",
    "parks": "hectares of public park",
    "bus_stops": "weekday bus departures",
    "metro_stations": "metro stations",
}


# Name patterns that mark an OSM hospital as public. Deliberately specific:
# a bare "Maternity Home" or "Nursing Home" is usually private, so only
# "Government Maternity ..." / "BBMP Maternity ..." count.
PUBLIC_HOSPITAL_NAME = re.compile(
    r"\b(govt|government|e\.?s\.?i\.?|employees'? state insurance|bbmp|corporation|referral|"
    r"general hospital|phc|uphc|chc|primary health|community health|"
    r"victoria hospital|bowring|vani vilas|minto|nimhans|jayadeva|kidwai|institute of nephro|"
    r"rajiv gandhi institute|sanjay gandhi|ghousia|hsis|isolation hospital|epidemic|"
    r"command hospital|military|railway hospital|police)\b",
    re.I,
)
DUPLICATE_M = 150.0


def _is_public_osm_hospital(props: dict) -> bool:
    # Only "government" is trusted: mappers often use operator:type=public to
    # mean "open to the public" (it's on a private dentist and two clinics).
    op = (props.get("operator:type") or "").lower()
    if op == "government":
        return True
    if op in ("private", "business"):
        return False
    return bool(PUBLIC_HOSPITAL_NAME.search(props.get("name") or ""))


def _metres(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Equirectangular distance - plenty for a 150 m duplicate check."""
    lat = math.radians((a[1] + b[1]) / 2)
    dx = math.radians(b[0] - a[0]) * math.cos(lat)
    dy = math.radians(b[1] - a[1])
    return 6_371_000 * math.hypot(dx, dy)


def hospital_split() -> dict[str, list[tuple[float, float, float]]]:
    """(lon, lat, 1.0) points for public_hospitals and private_hospitals."""
    kgis = [(lon, lat) for lon, lat, _ in _geojson_points(KGIS_HEALTH_PATH)]
    public = [(lon, lat, 1.0) for lon, lat in kgis]
    private = []
    for feature in json.loads((OSM_DIR / "hospitals.geojson").read_text())["features"]:
        if feature["geometry"]["type"] != "Point":
            continue
        lon, lat = feature["geometry"]["coordinates"]
        props = feature["properties"]
        if "veterinary" in (props.get("name") or "").lower():
            continue  # not human healthcare
        is_public = _is_public_osm_hospital(props)
        near_kgis = any(_metres((lon, lat), k) <= DUPLICATE_M for k in kgis)
        if near_kgis and (props.get("operator:type") or "").lower() not in ("private", "business"):
            continue  # the same facility as a KGIS centre
        (public if is_public else private).append((lon, lat, 1.0))
    return {"public_hospitals": public, "private_hospitals": private}


def is_operational_metro_station(props: dict) -> bool:
    return (
        props.get("railway") == "station"
        and not props.get("construction")
        and not props.get("proposed")
    )


def _geojson_points(path: Path, keep=lambda props: True) -> list[tuple[float, float, float]]:
    out = []
    for feature in json.loads(path.read_text())["features"]:
        if feature["geometry"]["type"] != "Point" or not keep(feature["properties"]):
            continue
        lon, lat = feature["geometry"]["coordinates"]
        out.append((lon, lat, 1.0))
    return out


def park_polygons() -> list[dict]:
    """GeoJSON geometries (lon/lat) of public green space."""
    return [f["geometry"] for f in json.loads(PUBLIC_PARKS_PATH.read_text())["features"]]


def weighted_points(category: str) -> list[tuple[float, float, float]]:
    """(lon, lat, weight) for a point category. Weight is 1 per facility,
    except bus stops, where it's the stop's weekday departures."""
    if category == "schools":
        return _geojson_points(KGIS_SCHOOLS_PATH)
    if category == "bus_stops":
        with open(BUS_DEPARTURES_PATH, newline="") as f:
            return [(float(r["stop_lon"]), float(r["stop_lat"]), float(r["weekday_departures"]))
                    for r in csv.DictReader(f)]
    if category == "metro_stations":
        return _geojson_points(OSM_DIR / "metro_stations.geojson", is_operational_metro_station)
    if category in ("public_hospitals", "private_hospitals"):
        return hospital_split()[category]
    raise ValueError(f"{category} is not a point category")



def engine_points(facility_type: str) -> list[tuple[float, float, float]]:
    """(lon, lat, weight) of the facilities the Recommendation Engine plans
    for, which for two types is narrower than what the Accessibility Score
    counts: schools = *government* primary schools (what public money builds,
    and what a family that can't pay fees can use); hospitals = official
    public health centres from the KGIS health registry. Weight is weekday
    departures for bus stops, else 1. Parks are handled from polygons."""
    if facility_type == "schools":
        return _geojson_points(KGIS_SCHOOLS_PATH, lambda p: p.get("government") and p.get("primary"))
    if facility_type == "hospitals":
        return _geojson_points(KGIS_HEALTH_PATH)
    return weighted_points(facility_type)

