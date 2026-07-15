"""
Pulls schools, hospitals, parks, bus stops, and metro stations for Bengaluru
from OpenStreetMap via the Overpass API.

Bounding box is the extent of the 198-ward boundary file (data/boundaries/198wards.geojson),
padded slightly so edge-of-city amenities aren't clipped. Results are written as one
GeoJSON FeatureCollection per category to data/raw/osm/.

Re-run any time to refresh — OSM data changes continuously and this is a point-in-time pull.
"""
import json
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "data/raw/osm"

OVERPASS_URL = "https://overpass-api.de/api/interpreter"
# Padded bbox around the 198-ward extent (south, west, north, east)
BBOX = (12.80, 77.42, 13.18, 77.82)

QUERIES = {
    "schools": """
        [out:json][timeout:180];
        (
          node["amenity"="school"]({bbox});
          way["amenity"="school"]({bbox});
        );
        out center;
    """,
    "hospitals": """
        [out:json][timeout:180];
        (
          node["amenity"="hospital"]({bbox});
          way["amenity"="hospital"]({bbox});
        );
        out center;
    """,
    "parks": """
        [out:json][timeout:180];
        (
          node["leisure"="park"]({bbox});
          way["leisure"="park"]({bbox});
        );
        out center;
    """,
    "bus_stops": """
        [out:json][timeout:180];
        (
          node["highway"="bus_stop"]({bbox});
          node["amenity"="bus_station"]({bbox});
        );
        out center;
    """,
    "metro_stations": """
        [out:json][timeout:180];
        (
          node["railway"="station"]["station"="subway"]({bbox});
          node["railway"="station"]["network"~"Namma Metro",i]({bbox});
          node["station"="subway"]({bbox});
        );
        out center;
    """,
}


HEADERS = {"User-Agent": "bbmp-grievance-dashboard/1.0 (research project; github.com/theking7415)"}


def fetch(category: str, query_template: str) -> dict:
    query = query_template.format(bbox=",".join(str(x) for x in BBOX))
    for attempt in range(5):
        resp = requests.post(OVERPASS_URL, data={"data": query}, headers=HEADERS, timeout=200)
        if resp.status_code == 429:
            wait = 30 * (attempt + 1)
            print(f"  rate limited, waiting {wait}s...")
            time.sleep(wait)
            continue
        resp.raise_for_status()
        return resp.json()
    raise RuntimeError(f"Overpass API still rate-limiting after retries for {query_template[:30]}")


def to_geojson(overpass_json: dict, category: str) -> dict:
    features = []
    for el in overpass_json.get("elements", []):
        if el["type"] == "node":
            lon, lat = el["lon"], el["lat"]
        elif "center" in el:
            lon, lat = el["center"]["lon"], el["center"]["lat"]
        else:
            continue
        props = dict(el.get("tags", {}))
        props["osm_type"] = el["type"]
        props["osm_id"] = el["id"]
        features.append(
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [lon, lat]},
                "properties": props,
            }
        )
    return {"type": "FeatureCollection", "category": category, "features": features}


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for category, query_template in QUERIES.items():
        out_path = OUT_DIR / f"{category}.geojson"
        if out_path.exists():
            print(f"Skipping {category} (already fetched at {out_path})")
            continue
        print(f"Fetching {category}...")
        overpass_json = fetch(category, query_template)
        geojson = to_geojson(overpass_json, category)
        with open(out_path, "w") as f:
            json.dump(geojson, f)
        print(f"  {len(geojson['features'])} features -> {out_path}")
        time.sleep(15)  # be polite to the shared Overpass instance


if __name__ == "__main__":
    main()
