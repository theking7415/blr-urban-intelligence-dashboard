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
  hospitals       OSM amenity=hospital. Official lists only cover public facilities
                  (and mostly primary clinics), so they can't replace OSM without
                  silently changing what "hospitals" means.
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
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OSM_DIR = ROOT / "data/raw/osm"
KGIS_SCHOOLS_PATH = ROOT / "data/raw/official/kgis_schools.geojson"
BUS_DEPARTURES_PATH = ROOT / "data/raw/bmtc/stop_weekday_departures.csv"
PUBLIC_PARKS_PATH = OSM_DIR / "public_parks.geojson"

# What one unit of each category means, for labels in the API and UI.
UNITS = {
    "schools": "schools",
    "hospitals": "hospitals",
    "parks": "hectares of public park",
    "bus_stops": "weekday bus departures",
    "metro_stations": "metro stations",
}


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
    if category == "hospitals":
        return _geojson_points(OSM_DIR / "hospitals.geojson")
    raise ValueError(f"{category} is not a point category")


KGIS_HEALTH_PATH = ROOT / "data/raw/official/kgis_health_centres.geojson"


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


def facility_lonlats(category: str) -> list[tuple[float, float]]:
    """(lon, lat) of every existing facility in a category - for distance
    work (the Recommendation Engine). Each park is represented by a point
    guaranteed to lie inside its polygon (a centroid isn't, for odd shapes)."""
    if category != "parks":
        return [(lon, lat) for lon, lat, _ in weighted_points(category)]
    from shapely.geometry import shape  # lazy: only the recommender needs it here
    out = []
    for geom in park_polygons():
        p = shape(geom).representative_point()
        out.append((p.x, p.y))
    return out
