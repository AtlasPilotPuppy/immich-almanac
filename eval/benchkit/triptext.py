"""Titles and facts for trips, from the place layer alone. Local: no model and no upload.

    python -m benchkit.triptext    # BENCH_DSN: write local/trips-preview.md for a person to accept or correct

The facts are also what a writing model would get later. A place counts as visited only if photos were taken
there; an activity counts only if it was seen in the photos. Names people gave their albums are not used, neither
as a source nor to score the result: they are inconsistent.
"""
from __future__ import annotations

import json
import os
from collections import Counter, defaultdict
from datetime import date, timedelta

import numpy as np

from benchkit.places import AIRPORTS, load
from benchkit.tasks import FAMILY, taxonomy
from benchkit.timeline import DAY, NIGHT, fill, homes, outings, trips

RUNWAYS = {kind for kind, _ in AIRPORTS.values()} - {"former airfield", "large airport"}
AT_STRIP = 0.8  # km from the middle of a runway
FLYING = {f"air/{x}" for x in ("small_plane", "piloting", "bush_flying", "float_plane", "scenic_flight")}
AREAS = ("national park", "national monument", "national preserve", "national seashore", "national lakeshore",
         "national recreation area", "national park area", "island", "desert")
MINOR = {"resort", "campground", "former airfield", "stadium", "large airport", "airport", "mountain range"}


def facts(stops, activities=()):
    """stops: [(day, photos, city, state, country, [places])], one per outing with a location.

    activities: [{ids}] seen in the photos, one set per moment that was looked at.
    """
    days = {s[0] for s in stops}
    seen, regions, towns, countries = defaultdict(set), defaultdict(set), defaultdict(set), defaultdict(set)
    kinds, weight = {}, Counter()
    for day, photos, city, state, country, places in stops:
        for group, name in ((towns, city), (regions, state), (countries, country)):
            if name:
                group[name].add(day)
        strips = sorted((p for p in places if p["kind"] in RUNWAYS), key=lambda p: p["km"])
        # Only the nearest strip, and only when standing at it: small fields often lie side by side.
        for p in [p for p in places if p["kind"] not in RUNWAYS] + [p for p in strips[:1] if p["km"] <= AT_STRIP]:
            if p["name"]:
                seen[p["name"]].add(day)
                kinds[p["name"]] = p["kind"]
                weight[p["name"]] += photos
    share = lambda group: sorted(((len(v) / len(days), k) for k, v in group.items()), reverse=True)
    strips = [n for n in seen if kinds[n] in RUNWAYS]
    sights = sorted((n for n in seen if kinds[n] not in MINOR | RUNWAYS and kinds[n] not in AREAS), key=lambda n: -weight[n])
    return {"days": len(days), "countries": share(countries), "regions": share(regions), "towns": share(towns),
            "areas": [(s, n) for s, n in share(seen) if kinds[n] in AREAS],
            "ranges": [(s, n) for s, n in share(seen) if kinds[n] == "mountain range"],
            "strips": strips, "sights": sights[:6], "kinds": kinds,
            "activities": Counter(a for seen_here in activities for a in seen_here).most_common(), "looked_at": len(activities)}


def title(f):
    """The smallest area that still covers the trip; a second one when it holds a real part of it."""
    places = [n for s, n in f["areas"] if s >= 0.3][:2]
    if not places:
        if f["towns"] and f["towns"][0][0] >= 0.6:
            places = [f["towns"][0][1]]
        else:
            level = f["countries"] if len(f["countries"]) > 1 and f["countries"][1][0] >= 0.2 else f["regions"] or f["countries"]
            places = [n for s, n in level if s >= 0.2][:3] or [n for _, n in level[:1]]
    name = " and ".join(filter(None, [", ".join(places[:-1]), places[-1]])) if places else "Trip"
    flying = sum(n for a, n in f["activities"] if a in FLYING)
    return f"Flying in {name}" if flying and flying * 2 >= f["looked_at"] else name


def when(first, last):
    a, b = (date(1970, 1, 1) + timedelta(days=int(d)) for d in (first, last))
    return f"{a.day} {a:%b} to {b.day} {b:%b %Y}" if (a.month, a.year) != (b.month, b.year) else f"{a.day}-{b.day} {b:%b %Y}"


def lines(f):
    out = []
    if f["areas"]:
        out.append("Areas: " + ", ".join(n for _, n in f["areas"][:4]))
    if f["activities"]:
        known = {f"{g}/{k}": d for g, v in taxonomy().items() for k, d in v["activities"].items()}
        out.append(f"Seen in the photos ({f['looked_at']} moments looked at): "
                   + ", ".join(known.get(a, a).split(":")[0] for a, _ in f["activities"][:6]))
    if f["strips"]:
        out.append("Photos taken at airfields: " + ", ".join(f["strips"][:8]))
    if f["sights"]:
        out.append("Near, to confirm: " + ", ".join(f"{n} ({f['kinds'][n]})" for n in f["sights"]))
    if f["towns"]:
        out.append("Towns: " + ", ".join(n for _, n in f["towns"][:5]))
    return out


def main():
    import psycopg

    from benchkit.family import LOCAL
    with psycopg.connect(os.environ["BENCH_DSN"]) as conn:
        rows = conn.execute("""
            select a."ownerId"::text, extract(epoch from a."localDateTime")::float8, e.latitude, e.longitude, a.id::text,
                   e.city, e.state, e.country
            from asset a left join asset_exif e on e."assetId" = a.id
            where a.type = 'IMAGE' and a."deletedAt" is null and a.visibility = 'timeline'
              and a."localDateTime" >= '2022-01-01' order by 1, 2""").fetchall()
    index, owner, found = load(), np.array([r[0] for r in rows]), []
    labels = json.loads((FAMILY / "labels.json").read_text())
    chosen = json.loads((LOCAL / "family-map.json").read_text())
    seen = {ids[0]: {x for x in labels[f"event:{m}"]["labels"] if x.split("/")[1] and x.split("/")[0] not in ("reference", "other")}
            for m, ids in chosen.items() if labels.get(f"event:{m}", {}).get("send") is True}
    for n, o in enumerate(np.unique(owner)):
        ix = np.flatnonzero(owner == o)
        t = np.array([rows[i][1] for i in ix])
        raw = np.array([(np.nan, np.nan) if rows[i][2] is None else rows[i][2:4] for i in ix], float)
        place, day = fill(t, raw), ((t - NIGHT) // DAY).astype(int)
        cuts = np.r_[outings(t, place), len(ix)]
        for first, last, chapters in trips(t, place, homes(day, place)):
            stops = []
            for a, b in zip(cuts, cuts[1:]):
                spot = place[a:b][~np.isnan(place[a:b, 0])]
                if first <= day[a] <= last and len(spot):
                    text = Counter(rows[ix[k]][5:8] for k in range(a, b) if rows[ix[k]][7]).most_common(1)
                    stops.append((int(day[a]), b - a, *(text[0][0] if text else (None,) * 3), index.near(*np.median(spot, 0))))
            looked = [seen[rows[i][4]] for i, d in zip(ix, day) if first <= d <= last and rows[i][4] in seen]
            if stops:
                found.append((n, first, last, len(chapters), int(((day >= first) & (day <= last)).sum()), facts(stops, looked)))
    with open(os.open(LOCAL / "trips-preview.md", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as out:
        for n in sorted({f[0] for f in found}):
            out.write(f"\n# Library {n}\n")
            for _, first, last, chapters, photos, f in sorted((f for f in found if f[0] == n), key=lambda f: -f[1]):
                out.write(f"\n## {title(f)}, {when(first, last)}\n{photos} photos, {chapters} part{'s' * (chapters > 1)}\n"
                          + "".join(f"- {x}\n" for x in lines(f)))
    # Facts that must hold for every title, checked on all trips.
    def covers(f):
        level = {n: s for g in ("areas", "towns", "regions", "countries") for s, n in f[g]}
        return sum(s for n, s in level.items() if n in title(f))
    print("titles naming a place seen on at least half of the days:", sum(covers(f[-1]) >= 0.5 for f in found), "of", len(found))
    print(len(found), "trips;", sum(bool(f[-1]["areas"]) for f in found), "with a park, island or desert;",
          sum(bool(f[-1]["strips"]) for f in found), "with an airfield;", sum(bool(f[-1]["sights"]) for f in found), "with a sight nearby;",
          sum(bool(f[-1]["activities"]) for f in found), "with activities seen")


if __name__ == "__main__":
    main()
