"""Outings and trips above moments, from time and place only. Local: no model and no upload.

    python -m benchkit.timeline    # BENCH_DSN: build them for the restored library, compare with its albums

Photos of one owner in time order -> outings (one day, one area) -> trips (nights away from every home;
chapters are runs of nights around one base) or, near home, multi-day events (neighbouring busy days). Rules: docs/pipeline/moments-and-trips.md.
"""
from __future__ import annotations

import os
from collections import Counter, defaultdict

import numpy as np

DAY, NIGHT = 86400, 4 * 3600  # a day runs from 04:00 to 04:00, so a late party stays in one day
AWAY_KM, OUTING_KM, OUTING_PAUSE, BORROW, BRIDGE = 50, 25, 3 * 3600, 1800, 2
BASE_DAYS = 21  # a place lived in for this many days within a year is a home too, not a trip


def km(a, b):
    a, b = np.radians(a), np.radians(b)
    h = np.sin((b[..., 0] - a[..., 0]) / 2) ** 2 + np.cos(a[..., 0]) * np.cos(b[..., 0]) * np.sin((b[..., 1] - a[..., 1]) / 2) ** 2
    return 12742 * np.arcsin(np.sqrt(np.clip(h, 0, 1)))


def fill(when, place):
    """Borrow the nearest located photo's place, within half an hour. NaN where there is none."""
    known = np.flatnonzero(~np.isnan(place[:, 0]))
    if not len(known):
        return place
    after = np.clip(np.searchsorted(when[known], when), 0, len(known) - 1)
    before = np.clip(after - 1, 0, None)
    near = np.where(np.abs(when[known[after]] - when) <= np.abs(when[known[before]] - when), after, before)
    out = place[known[near]].copy()
    out[np.abs(when[known[near]] - when) > BORROW] = np.nan
    return out


def homes(day, place):
    """{half-year: homes}. Homes are the ~5 km cell seen on most days in the year around each half-year, and
    any other seen on at least BASE_DAYS days: second homes, family homes, long stays."""
    ok = ~np.isnan(place[:, 0])
    cells = np.unique(np.c_[day[ok], np.round(place[ok] / 0.05)], axis=0)
    out = {}
    for half in np.unique(day // 182):
        near = cells[np.abs(cells[:, 0] - (half * 182 + 91)) <= 182]
        if len(near):
            seen = Counter(map(tuple, near[:, 1:])).most_common()
            out[int(half)] = np.array([c for k, (c, n) in enumerate(seen) if not k or n >= BASE_DAYS]) * 0.05
    return out


def from_home(place, bases):
    """Distance to the nearest home, per place."""
    return np.min([km(place, b) for b in bases], axis=0)


def outings(when, place):
    """Start indices of outings: a new day, a long pause, or a jump to another area."""
    day = (when - NIGHT) // DAY
    jump = np.nan_to_num(km(place[1:], place[:-1])) > OUTING_KM
    return np.flatnonzero(np.r_[True, (np.diff(day) > 0) | (np.diff(when) > OUTING_PAUSE) | jump])


def trips(when, place, home):
    """[(first day, last day, [(first day, last day) of each chapter])] with at least one night away."""
    day = ((when - NIGHT) // DAY).astype(int)
    away, last = {}, {}
    for d in np.unique(day):
        here = place[(day == d) & ~np.isnan(place[:, 0])]
        base = home.get(int(d // 182))
        if len(here) and base is not None:
            far = from_home(here, base) > AWAY_KM
            # Leaving or coming home counts as part of the trip only beside a full day away.
            away[int(d)] = "away" if far.all() else "partly" if far.any() else "home"
            last[int(d)] = here[-1]
    runs, run = [], []
    for d in sorted(away):
        if run and (d - run[-1] > BRIDGE + 1 or away[d] == "home"):
            runs.append(run)
            run = []
        if away[d] != "home":
            run.append(d)
            if away[d] == "partly" and len(run) > 1 and from_home(last[d], home[d // 182]) <= AWAY_KM:
                runs.append(run)  # back home that evening
                run = []
    out = []
    for run in [*runs, run]:
        if len(run) < 2:
            continue
        chapters = [[run[0], run[0]]]
        for a, b in zip(run, run[1:]):
            if km(last[a], last[b]) > AWAY_KM and b != run[-1]:
                chapters.append([b, b])
            chapters[-1][1] = b
        out.append((run[0], run[-1], [tuple(c) for c in chapters]))
    return out


def events(when, known_trips):
    """[(first day, last day)] of neighbouring busy days outside trips: a wedding, a holiday, a visit.

    Busy is relative to the owner: at least 20 photos and three times their usual (median) day.
    """
    day = ((when - NIGHT) // DAY).astype(int)
    days, count = np.unique(day, return_counts=True)
    busy = [int(d) for d, n in zip(days, count) if n >= max(20, 3 * np.median(count))
            and not any(a <= d <= b for a, b, _ in known_trips)]
    runs = []
    for d in busy:
        if runs and d - runs[-1][-1] <= 2:
            runs[-1].append(d)
        else:
            runs.append([d])
    return [(r[0], r[-1]) for r in runs if len(r) > 1]


def main():
    import psycopg
    with psycopg.connect(os.environ["BENCH_DSN"]) as conn:
        rows = conn.execute("""
            select a."ownerId"::text, extract(epoch from a."localDateTime")::float8, e.latitude, e.longitude, a.id::text
            from asset a left join asset_exif e on e."assetId" = a.id
            where a.type = 'IMAGE' and a."deletedAt" is null and a.visibility = 'timeline'
              and a."localDateTime" >= '2022-01-01' order by 1, 2""").fetchall()
        albums = defaultdict(list)
        for album, asset in conn.execute("""select x."albumId"::text, x."assetId"::text from album_asset x
                                            join album b on b.id = x."albumId" where b."deletedAt" is null"""):
            albums[album].append(asset)
    owner = np.array([r[0] for r in rows])
    where, found, near, total = {}, {}, {}, Counter()
    for o in np.unique(owner):
        ix = np.flatnonzero(owner == o)
        when = np.array([rows[i][1] for i in ix])
        raw = np.array([(np.nan, np.nan) if rows[i][2] is None else rows[i][2:4] for i in ix], float)
        place = fill(when, raw)
        day = ((when - NIGHT) // DAY).astype(int)
        home = homes(day, place)
        found[o] = trips(when, place, home)
        near[o] = events(when, found[o])
        total["events near home"] += len(near[o])
        total["owner half-years with several homes"] += sum(len(h) > 1 for h in home.values())
        far = np.array([d // 182 in home and not np.isnan(p[0]) and from_home(p, home[d // 182]) > AWAY_KM
                        for d, p in zip(day, place)])
        starts = outings(when, place)
        total.update(photos=len(ix), own_place=int((~np.isnan(raw[:, 0])).sum()),
                     placed=int((~np.isnan(place[:, 0])).sum()), outings=len(starts),
                     outings_6=int((np.diff(np.r_[starts, len(ix)]) >= 6).sum()), trips=len(found[o]))
        for i, d, f, p in zip(ix, day, far, place):
            where[rows[i][4]] = (o, int(d), None if np.isnan(p[0]) else bool(f))
            total["photos on trips"] += any(a <= d <= b for a, b, _ in found[o])
    print(dict(total))
    nights = Counter(min(b - a, 15) for t in found.values() for a, b, _ in t)
    print("nights away (15 = 15 or more):", sorted(nights.items()))
    print("chapters:", sorted(Counter(len(c) for t in found.values() for *_, c in t).items()))
    scores = defaultdict(list)
    for assets in albums.values():
        got = [where[a] for a in assets if a in where]
        if len(got) < 20:
            continue
        o = Counter(g[0] for g in got).most_common(1)[0][0]
        days = np.array(sorted(d for w, d, _ in got if w == o))
        first, last = np.quantile(days, [0.02, 0.98]).round()  # ignore a few misdated photos
        if not 1 <= last - first <= 45 or len(days) < 20:
            continue
        seen = [f for w, _, f in got if w == o and f is not None]
        kind = "no location" if len(seen) < len(days) / 4 else "away" if np.mean(seen) > 0.5 else "near home"

        def share(spans):
            return max((np.mean((days >= a) & (days <= b)) for a, b in spans), default=0)

        def overlap(spans):
            return max(((min(b, last) - max(a, first) + 1) / (max(b, last) - min(a, first) + 1) for a, b in spans), default=0)
        whole = [(a, b) for a, b, _ in found[o]] + near[o]
        parts = [c for *_, chapters in found[o] for c in chapters]
        scores[kind].append((share(whole) >= 0.8, overlap(whole + parts) >= 0.5))
    for kind, s in sorted(scores.items()):
        inside, same = np.array(s).sum(0)
        print(f"albums of 2-46 days, {kind}: {len(s)}; inside one trip or event {inside}, about the same dates {same}")


if __name__ == "__main__":
    main()
