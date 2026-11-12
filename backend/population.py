"""
Ward population - the single place every score gets its denominator from.

Found 2026-11-11: the boundary file's POP_TOTAL is the *2001* Census, not 2011
as the platform had assumed and labelled. It sums to exactly 58,40,155, BBMP's
2001 population; the 2011 Census figure is 84,43,675, and ward by ward the two
barely resemble each other (2011 ward populations run 21k-95k, 2001's 19k-37k;
decadal growth ranged from -24% to +315%). The 2011 figures come from
OpenCity's "BBMP Ward-wise Public Goods" dataset - see
scripts/fetch_external_data.py, which also self-checks them against that
dataset's own 2001->2011 growth column.

Stdlib only (request path).
"""
from __future__ import annotations

import csv
from functools import lru_cache
from pathlib import Path

POPULATION_PATH = Path(__file__).resolve().parent.parent / "data/processed/ward_population.csv"
CENSUS_YEAR = 2011


@lru_cache
def ward_population() -> dict[int, dict]:
    """ward_no -> {pop_2011, pop_2001, households_2011, growth_2001_2011_pct,
    area_sq_km}. area_sq_km is computed from the ward geometry, because the
    boundary file's AREA_SQ_KM has a corrupt value (ward 164: 34,535 sq km)."""
    with open(POPULATION_PATH, newline="") as f:
        return {
            int(r["ward_no"]): {
                "pop_2011": int(r["pop_2011"]),
                "pop_2001": int(r["pop_2001"]),
                "households_2011": int(r["households_2011"]),
                "growth_2001_2011_pct": float(r["growth_2001_2011_pct"]),
                "area_sq_km": float(r["area_sq_km"]),
            }
            for r in csv.DictReader(f)
        }


def population(ward_no: int) -> int:
    """The population every per-capita score divides by (2011 Census)."""
    return ward_population()[ward_no]["pop_2011"]
