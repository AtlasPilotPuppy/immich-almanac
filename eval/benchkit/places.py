"""Optional knowledge layer: named public places around a moment, from downloaded open data.

    python -m benchkit.places build     # download open data (whole world) and build the local index
    python -m benchkit.places hints     # BENCH_DSN: places for each chosen moment -> hints.json

Every lookup is local: no coordinates are sent to a map service. What a model sees is chosen per task with a
level: "off", "kind" (small airfield), "name" (and its name) or "coordinates" (and where the photos were taken,
to about 1 km, never for a spot someone is at on many days, such as a home).
Sources and licences: docs/research/knowledge-graphs.md.
"""
from __future__ import annotations

import csv
import json
import os
import re
import sys
import zipfile
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from benchkit import DATA

FOLDER = DATA / "places"
LEVELS = ("off", "kind", "name", "coordinates")
NE = ("https://raw.githubusercontent.com/nvkelso/natural-earth-vector/"
      "ca96624a56bd078437bca8184e78163e5039ad19/geojson/ne_10m_{}.geojson")
SOURCES = {
    "airports.csv": "https://davidmegginson.github.io/ourairports-data/airports.csv",
    "geonames.zip": "https://download.geonames.org/export/dump/allCountries.zip",
    "sights.csv": "https://huggingface.co/datasets/Flightmussy/detourmap-places/resolve/"
                  "ea765f2a0d1e29b79e2b59b6e550f2ac2e351952/places.csv",
    **{f"{n}.geojson": NE.format(n) for n in ("parks_and_protected_lands_area", "lakes", "lakes_north_america",
                                              "glaciated_areas", "geography_regions_polys")},
}
# Kind -> how near (km) a point must be to be worth a mention.
AIRPORTS = {"small_airport": ("small airfield", 1.5), "seaplane_base": ("seaplane base", 1.5),
            "medium_airport": ("airport", 2.5), "large_airport": ("large airport", 4), "closed": ("former airfield", 1)}
GEONAMES = {"H.FLLS": ("waterfall", 1), "H.GYSR": ("geyser", 1), "H.SPNT": ("hot spring", 1), "T.BCH": ("beach", 1),
            "T.PK": ("peak", 1), "T.VLC": ("volcano", 5), "T.PASS": ("mountain pass", 1), "S.MUS": ("museum", 0.3),
            "S.ZOO": ("zoo", 0.7), "S.CSTL": ("castle", 0.5), "S.PAL": ("palace", 0.5), "S.RUIN": ("ruins", 0.5),
            "S.MNMT": ("monument", 0.3), "S.HSTS": ("historic site", 0.3), "S.TMPL": ("temple", 0.2),
            "S.AMTH": ("amphitheatre", 0.3), "S.STDM": ("stadium", 0.4), "S.CMP": ("campground", 0.7),
            "S.RSRT": ("resort", 1), "S.OBPT": ("viewpoint", 0.7), "T.CNYN": ("canyon", 2)}
OUTLINES = {"National Park Service": ("national park area", 0), "Lake": ("lake", 1), "Reservoir": ("reservoir", 1),
            "Alkaline Lake": ("lake", 1), "Glaciated areas": ("glacier", 2), "Range/mtn": ("mountain range", 0),
            "Desert": ("desert", 0), "Island": ("island", 0)}
MANY_DAYS = 21
# Accident and crime sites are mapped as "ruins" or "monuments". They never belong in a family album.
TRAGIC = re.compile(r"(?i)\b(flight \w*\d|air ?crash|crash(es)?|collision|disaster|derailment|massacre|murders?|killings?|"
                    r"shootings?|bombings?|attacks?|execution|genocide|concentration camp|extermination|suicide|"
                    r"cemetery|graveyard|mass grave|prison|jail)\b")


def km(lat, lon, lats, lons):
    """Good to well under 1% at the few km that matter here."""
    dy, dx = np.radians(lats - lat), np.radians((lons - lon + 180) % 360 - 180) * np.cos(np.radians(lat))
    return 6371 * np.hypot(dx, dy)


def outline_km(lat, lon, rings):
    """0 inside the outline (holes count as outside), else the distance to its edge."""
    inside, nearest = False, np.inf
    for ring in rings:
        x = np.radians((ring[:, 0] - lon + 180) % 360 - 180) * np.cos(np.radians(lat)) * 6371
        y = np.radians(ring[:, 1] - lat) * 6371
        x2, y2 = np.roll(x, -1), np.roll(y, -1)
        crosses = (y > 0) != (y2 > 0)
        with np.errstate(divide="ignore", invalid="ignore"):
            inside ^= bool(np.sum(crosses & (x - y * (x2 - x) / (y2 - y) > 0)) % 2)
            t = np.clip(-(x * (x2 - x) + y * (y2 - y)) / ((x2 - x) ** 2 + (y2 - y) ** 2), 0, 1)
        nearest = min(nearest, float(np.min(np.hypot(x + np.nan_to_num(t) * (x2 - x), y + np.nan_to_num(t) * (y2 - y)))))
    return 0.0 if inside else nearest


class Index:
    def __init__(self, points, outlines):
        """points: (lat, lon, name, kind, reach, source); outlines: (name, kind, reach, [rings of lon, lat])."""
        self.points = sorted(p for p in points if not TRAGIC.search(p[2]))
        self.lat = np.array([p[0] for p in self.points])
        self.lon = np.array([p[1] for p in self.points])
        self.reach = np.array([p[4] for p in self.points])
        self.outlines = [(*o, np.min([r.min(0) for r in o[3]], 0), np.max([r.max(0) for r in o[3]], 0)) for o in outlines]

    def near(self, lat, lon, limit=5):
        """[{"name", "kind", "km", "source"}], areas the spot lies in first, then the nearest places."""
        found = []
        for name, kind, reach, rings, low, high in self.outlines:
            pad = reach / 111 / max(0.05, np.cos(np.radians(lat))) + 0.001
            if low[1] - pad <= lat <= high[1] + pad and low[0] - pad <= lon <= high[0] + pad:
                d = outline_km(lat, lon, rings)
                if d <= reach:
                    found.append({"name": name, "kind": kind, "km": round(d, 1), "source": "Natural Earth"})
        a, b = np.searchsorted(self.lat, [lat - 0.05, lat + 0.05])
        d = km(lat, lon, self.lat[a:b], self.lon[a:b])
        for i in np.flatnonzero(d <= self.reach[a:b]):
            _, _, name, kind, _, source = self.points[a + i]
            found.append({"name": name, "kind": kind, "km": round(float(d[i]), 1), "source": source})
        out, seen = [], set()
        for f in sorted(found, key=lambda f: (f["km"] > 0, f["km"])):
            key = (f["name"] or f["kind"]).casefold()
            if key not in seen:
                seen.add(key)
                out.append(f)
        return out[:limit]


def clean(name):
    return " ".join("".join(c for c in str(name or "") if c.isprintable()).split())[:60]


def load(folder=FOLDER):
    points, outlines = [], []
    for r in csv.DictReader((folder / "airports.csv").open()):
        if r["type"] in AIRPORTS:
            points.append((float(r["latitude_deg"]), float(r["longitude_deg"]), clean(r["name"]), *AIRPORTS[r["type"]], "OurAirports"))
    for r in csv.DictReader((folder / "sights.csv").open()):
        points.append((float(r["latitude"]), float(r["longitude"]), clean(r["name"]), clean(r["kind"]).lower(), 1.5, "Wikidata"))
    for line in (folder / "geonames.tsv").open():
        name, lat, lon, code = line.rstrip("\n").split("\t")
        points.append((float(lat), float(lon), clean(name), *GEONAMES[code], "GeoNames"))
    for path in sorted(folder.glob("*.geojson")):
        for f in json.loads(path.read_text())["features"]:
            p = {k.lower(): v for k, v in f["properties"].items()}
            if p["featurecla"] not in OUTLINES or not f["geometry"]:
                continue
            shapes = f["geometry"]["coordinates"]
            shapes = [shapes] if f["geometry"]["type"] == "Polygon" else shapes if f["geometry"]["type"] == "MultiPolygon" else []
            rings = [np.array(ring, float)[:, :2] for shape in shapes for ring in shape]
            if rings:
                kind, reach = OUTLINES[p["featurecla"]]
                kind = clean(p.get("unit_type")).lower() or kind
                name = re.sub(r" NP$", " National Park", clean(p.get("name_en") or p.get("unit_name") or p.get("name")))
                if kind == "lake" and name and not re.search(r"(?i)lake|lago|lac |sea|loch|lough", name):
                    name += " Lake"
                outlines.append((name, kind, reach, rings))
    return Index(points, outlines)


def build():
    import httpx
    FOLDER.mkdir(parents=True, exist_ok=True)

    def fetch(item):
        name, url = item
        if not (FOLDER / name).exists() and not (name == "geonames.zip" and (FOLDER / "geonames.tsv").exists()):
            part = FOLDER / f"{name}.part"
            with httpx.stream("GET", url, follow_redirects=True, timeout=60) as r, part.open("wb") as f:
                r.raise_for_status()
                for chunk in r.iter_bytes():
                    f.write(chunk)
            part.rename(FOLDER / name)
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(fetch, SOURCES.items()))
    if not (FOLDER / "geonames.tsv").exists():
        with zipfile.ZipFile(FOLDER / "geonames.zip") as z, z.open("allCountries.txt") as f, \
                (FOLDER / "geonames.part").open("w") as out:
            for line in f:
                c = line.decode().split("\t")
                if f"{c[6]}.{c[7]}" in GEONAMES:
                    out.write(f"{c[1]}\t{c[4]}\t{c[5]}\t{c[6]}.{c[7]}\n")
        (FOLDER / "geonames.part").rename(FOLDER / "geonames.tsv")
        (FOLDER / "geonames.zip").unlink()
    index = load()
    print(len(index.points), "points,", len(index.outlines), "outlines")


def text(hint, level):
    """The line a model sees. Names are data from public maps, so they are quoted and called uncertain."""
    if level not in LEVELS:
        raise ValueError(level)
    if level == "off" or not hint:
        return ""
    lines = []
    if hint["places"]:
        def one(p):
            named = f' "{p["name"]}"' if level != "kind" and p["name"] else ""
            return f"{'in or at' if p['km'] == 0 else str(p['km']) + ' km from'} {p['kind']}{named}"
        lines.append("Public map, may be unrelated to the photos: " + "; ".join(map(one, hint["places"])) + ".")
    if level == "coordinates" and hint.get("spot"):
        lines.append("Coordinates: {:.2f}, {:.2f}.".format(*hint["spot"]))
    return "".join("\n" + x for x in lines)


def hints():
    import psycopg

    from benchkit.family import LOCAL, _write
    from benchkit.tasks import FAMILY, SAMPLE
    chosen = json.loads((LOCAL / f"{SAMPLE}-map.json").read_text())
    with psycopg.connect(os.environ["BENCH_DSN"]) as conn:
        rows = conn.execute("""
            select a.id::text, a."ownerId"::text, a."localDateTime"::date, e.latitude, e.longitude
            from asset a join asset_exif e on e."assetId" = a.id
            where a.type = 'IMAGE' and a."deletedAt" is null and e.latitude is not null
              and a."localDateTime" >= '2022-01-01'""").fetchall()
    where, days = {}, defaultdict(set)
    cell = lambda lat, lon: (round(lat / 0.005), round(lon / 0.005))
    for i, owner, day, lat, lon in rows:
        where[i] = (lat, lon)
        days[cell(lat, lon)].add((day.year, day))
    often = {c for c, seen in days.items() if max(sum(y == year for y, _ in seen) for year, _ in seen) >= MANY_DAYS}
    index, out = load(), {}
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
    {"build": build, "hints": hints}[sys.argv[1]]()
