"""The parts of a long journey: where people stayed, who was there, and the big days."""
from __future__ import annotations

from collections import Counter, defaultdict

import numpy as np

from almanac.moments.timeline import AWAY_KM, km

STAY = 2          # nights in one area that make a chapter of its own
ROAD = 3          # this many single nights in a row are a chapter on the road
MOST_DAYS = 5     # more big days than this and none is special: the biggest are kept. On a long journey one in four days
MATTERS = 1.8     # an occasion of this weight (0 to 3, see almanac.judge) makes its day a big one
BIG, TIMES = 40, 2.5  # a big day has this many photos, and this many times those of the journey's usual day


def nights(photos, lib) -> dict[int, np.ndarray]:
    """{day: where it ended}. With several people, where most of them were; the later photo decides a tie."""
    last: dict[int, dict] = defaultdict(dict)
    for o, i in photos:
        p = lib(o)
        if p.counts(i) and not np.isnan(p.own_place[i, 0]):
            last[int(p.day[i])][o or p.rows["owner"][i]] = (p.when[i], p.own_place[i])
    out = {}
    for d, ends in last.items():
        ends = list(ends.values())
        near = [sum(km(a, b) <= AWAY_KM for _, b in ends) for _, a in ends]
        out[d] = max(zip(near, (w for w, _ in ends), range(len(ends))))[2]
        out[d] = ends[out[d]][1]
    return out


def split(photos, lib) -> list[list]:
    """A journey's photos in chapters, in time order. Empty when it has no two stays: then it is simply one trip.

    The way to a new place belongs to that place. The way back to somewhere they stayed before belongs to the outing.
    """
    ends = nights(photos, lib)
    stays: list[dict] = []
    for d in sorted(ends):
        if stays and km(ends[d], stays[-1]["at"]) <= AWAY_KM:
            stays[-1]["last"] = d
        else:
            stays.append({"at": ends[d], "first": d, "last": d})
    long = lambda s: s["last"] - s["first"] + 1 >= STAY
    if sum(map(long, stays)) < 2:
        return []
    merged: list[dict] = []
    for n, s in enumerate(stays):
        run = [x for x in stays[n:]]
        run = run[:next((k for k, x in enumerate(run) if long(x)), len(run))]
        if merged and merged[-1].get("road") and not long(s):
            merged[-1]["last"], merged[-1]["at"] = s["last"], s["at"]
        elif long(s) and merged and not merged[-1].get("road") and km(s["at"], merged[-1]["at"]) <= AWAY_KM:
            merged[-1]["last"] = s["last"]  # back after one night elsewhere
        elif long(s):
            merged.append(dict(s))
        elif len(run) >= ROAD:
            merged.append({**s, "road": True})
        # a night or two in between: on the way
    if len(merged) < 2:
        return []
    when = np.array([lib(o).when[i] for o, i in photos])
    day = np.array([lib(o).day[i] for o, i in photos])
    place = np.array([lib(o).own_place[i] if lib(o).counts(i) else (np.nan, np.nan) for o, i in photos])
    at = lambda s: np.nan_to_num(km(place, s["at"]), nan=np.inf) <= AWAY_KM
    again = [any(k != n and km(s["at"], x["at"]) <= AWAY_KM for k, x in enumerate(merged)) for n, s in enumerate(merged)]
    cuts = [0]
    for n, (x, y) in enumerate(zip(merged, merged[1:])):
        between = (day >= x["last"]) & (day <= y["first"])
        there = np.flatnonzero(at(y) & between)
        arrive = int(there[0]) if len(there) else int(np.argmax(day >= y["first"]))
        here = np.flatnonzero(at(x) & (day >= x["first"]) & (np.arange(len(day)) < arrive))
        leave = int(here[-1]) + 1 if len(here) else arrive
        cuts.append(max(cuts[-1], arrive if again[n + 1] and not again[n] else leave))
    return [part for a, b in zip(cuts, [*cuts[1:], len(when)]) if (part := photos[a:b])]


def big_days(kept, lib, weights=None, fewest=1) -> list[list]:
    """The days that mattered most, once the occasions were weighed. Until then those with far more photos than the others: a party, a
    ceremony, a flight. kept: the photos an album would hold. weights: {photo: weight of its occasion}."""
    days = defaultdict(list)
    for o, i in kept:
        days[int(lib(o).day[i])].append((o, i))
    if weights:
        heavy = {d: max(weights.get(lib(o).rows["id"][i], 0) for o, i in v) for d, v in days.items() if len(v) >= fewest}
        most = max(MOST_DAYS, (max(days) - min(days) + 1) // 3)
        return [days[d] for d in sorted(sorted((d for d in heavy if heavy[d] >= MATTERS), key=lambda d: (-heavy[d], -len(days[d])))[:most])]
    usual = float(np.median([len(v) for v in days.values()])) if days else 0
    big = sorted((d for d in days if len(days[d]) >= max(BIG, TIMES * usual)), key=lambda d: -len(days[d]))
    return [days[d] for d in sorted(big[:MOST_DAYS])]


def present(photos, lib, names_on, users, leave_out=(), few: bool | None = False) -> list[str]:
    """Who was there: seen on two days or in five photos, or gave two photos to a shared album. few: two photos are enough,
    for a single day; None: one is, to ask about. users: user -> name. leave_out: first names in lower case."""
    first = lambda name: (name.split() or [""])[0].casefold()
    shown, seen, days, gave = {}, Counter(), defaultdict(set), Counter()
    for o, i in photos:
        p = lib(o)
        if not p.counts(i):
            continue
        for name in {first(n): n.strip() for _, n in names_on.get(p.rows["id"][i], ()) if p.rows["id"][i] not in p.prints}.values():  # who is on an old print was not there
            shown.setdefault(first(name), name)
            seen[first(name)] += 1
            days[first(name)].add(int(p.day[i]))
        if not o and not np.isnan(p.own_place[i, 0]) and (name := users.get(p.rows["owner"][i], "").strip()):
            shown.setdefault(first(name), name.split()[0])
            gave[first(name)] += 1
    ok = [k for k in shown if k and k not in leave_out and (
        few is None or gave[k] >= 2 or seen[k] >= (2 if few else 5) or not few and len(days[k]) >= 2)]
    return [shown[k] for k in sorted(ok, key=lambda k: (-len(days[k]), -seen[k] - gave[k], k))]
