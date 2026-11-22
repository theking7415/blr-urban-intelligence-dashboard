"""
Writes frontend/data/wards.geojson: the ward boundaries exactly as the
backend serves them at /api/wards (2011 Census population and geometry-based
ward areas already swapped in by backend/data.py load_ward_boundaries()).

Why: it's the largest response on the site (~1.7 MB, sent on every map load).
Served as a static file by the frontend host, it doesn't count against the
backend host's monthly bandwidth, and static hosts compress and cache it.
map.js falls back to /api/wards if the static file can't be loaded.

Rerun when ward boundaries, populations or areas change.
fetch_external_data.py calls this after rebuilding ward_population.csv.

  .venv/bin/python scripts/build_frontend_data.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

WARDS_STATIC_PATH = ROOT / "frontend/data/wards.geojson"


def build_wards() -> None:
    from backend import data, population

    # Pick up a ward_population.csv rebuilt earlier in this same process.
    for mod in (data, population):
        for fn in vars(mod).values():
            if hasattr(fn, "cache_clear"):
                fn.cache_clear()
    WARDS_STATIC_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(WARDS_STATIC_PATH, "w") as f:
        json.dump(data.load_ward_boundaries(), f, separators=(",", ":"))
    print(f"Wrote {WARDS_STATIC_PATH.relative_to(ROOT)} ({WARDS_STATIC_PATH.stat().st_size / 1e6:.2f} MB)")


if __name__ == "__main__":
    build_wards()
