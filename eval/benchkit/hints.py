"""Places for each chosen moment of a family sample -> hints.json. Needs BENCH_DSN; run on the host.

    python -m benchkit.hints
"""
from __future__ import annotations

import json
import os
from collections import defaultdict

import numpy as np

from almanac.places import load
from benchkit import DATA

MANY_DAYS = 21


def hints():
    import psycopg

    from benchkit.family import LOCAL, SINCE, _write
    from benchkit.tasks import FAMILY, SAMPLE
    chosen = json.loads((LOCAL / f"{SAMPLE}-map.json").read_text())
    with psycopg.connect(os.environ["BENCH_DSN"]) as conn:
        rows = conn.execute("""
            select a.id::text, a."ownerId"::text, a."localDateTime"::date, e.latitude, e.longitude
            from asset a join asset_exif e on e."assetId" = a.id
            where a.type = 'IMAGE' and a."deletedAt" is null and e.latitude is not null
              and a."localDateTime" >= %s""", (SINCE,)).fetchall()
    where, days = {}, defaultdict(set)
    cell = lambda lat, lon: (round(lat / 0.005), round(lon / 0.005))
    for i, owner, day, lat, lon in rows:
        where[i] = (lat, lon)
        days[cell(lat, lon)].add((day.year, day))
    often = {c for c, seen in days.items() if max(sum(y == year for y, _ in seen) for year, _ in seen) >= MANY_DAYS}
    index, out = load(DATA / "places"), {}
    for m, ids in chosen.items():
        got = np.array([where[i] for i in ids if i in where])
        if len(got):
            lat, lon = np.median(got, 0)
            a, b = cell(lat, lon)
            private = any((a + i, b + j) in often for i in (-1, 0, 1) for j in (-1, 0, 1))
            out[m] = {"places": index.near(lat, lon), "spot": None if private else [round(lat, 2), round(lon, 2)]}
    _write(FAMILY / "hints.json", out)
    print(f"{len(out)} of {len(chosen)} moments have a location, {sum(bool(h['places']) for h in out.values())} have a "
          f"named place, {sum(h['spot'] is None for h in out.values())} are at an often-visited spot (coordinates withheld)")


if __name__ == "__main__":
    hints()
