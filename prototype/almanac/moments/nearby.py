"""Big moments at home or near it: a birthday, a festival, an evening with people who are seldom there. Local: no model and no upload.

No single sign is enough, as a busy day can be a day of house work, and the local tagger sees festivals where there are none. Two of them together
are: see `signs`. Rules and what was measured: docs/pipeline/moments-and-trips.md.
"""
from __future__ import annotations

from collections import Counter, defaultdict

import numpy as np

from almanac.moments.trips import Trip, _met

FEW = 10          # good photos that a moment needs
MANY = 20         # and that make a day a busy one, if they are also three times what this person usually takes
COMPANY = 4       # people recognised on it
SELDOM = 0.03     # of the days at home: somebody seen on fewer is a visitor
VISITORS = 2
EACH = 5          # photos each of two people took, for both to have thought it worth it
MOSTLY = 0.3      # of the photos look like a celebration


def usual(p, taken: set, owner, names: dict, chores=frozenset()) -> tuple[float, Counter, int]:
    """(photos on a usual day at home, {name: days}, days) of one person."""
    seen, days = defaultdict(set), Counter()
    for i in good(p, range(len(p)), chores):
        d = int(p.day[i])
        if (owner, d) not in taken:
            days[d] += 1
            for n in names.get(p.rows["id"][i], ()):
                seen[n].add(d)
    return float(np.median(list(days.values()))) if days else 0, Counter({n: len(d) for n, d in seen.items()}), len(days)


def good(p, some, chores=frozenset()) -> list[int]:
    """chores: photos of house work, papers and shopping. Many of them are no big day."""
    ids = p.rows["id"]
    return [int(i) for i in some if p.counts(i) and ids[i] not in chores and ids[i] not in p.left_out and ids[i] not in p.behind and not (p.guests is not None and p.guests[i])]


def signs(day: int, them: dict, libraries: dict, know: dict, names: dict, looks: dict, birthdays: dict, albums: list[tuple[str, set]]) -> dict:
    """What says that something happened. them: {owner: their good photos of the day}. looks: {photo: (celebration or None, festival or None)}.
    birthdays: {(month, day): {name}}. know: {owner: what `usual` says}."""
    ids = [libraries[o].rows["id"][i] for o, ix in them.items() for i in ix]
    who = Counter(n for a in ids for n in names.get(a, ()))
    out: dict = {}
    if any(len(ix) >= max(MANY, 3 * know[o][0]) for o, ix in them.items()):
        out["many"] = len(ids)
    feast, kept = (Counter(x for a in ids if (x := looks.get(a, (None, None))[k])).most_common(1) for k in (0, 1))
    if feast and feast[0][1] >= MOSTLY * len(ids):
        out["feast"] = feast[0][0]
    if kept and kept[0][1] >= MOSTLY * len(ids):
        out["kept"] = kept[0][0]
    if whose := sorted(n for n in birthdays.get(_month_day(day), ()) if who[n] > 1):
        out["birthday"] = whose
    if len(who) >= COMPANY:
        out["company"] = len(who)
    if len(rare := [n for n, k in who.items() if k > 1 and all(know[o][2] >= 30 and know[o][1][n] <= SELDOM * know[o][2] for o in them)]) >= VISITORS:
        out["visitors"] = len(rare)
    if sum(len(ix) >= EACH for ix in them.values()) > 1:
        out["both"] = True
    mine = set(ids)
    if any(len(mine & a) >= max(EACH, 0.5 * len(a)) for _, a in albums):
        out["album"] = True
    return out


def weight(found: dict) -> int:
    """A birthday with the person in the photos is as good as two signs."""
    return len(found) + ("birthday" in found)


def _month_day(day: int) -> tuple[int, int]:
    d = np.datetime64(int(day), "D").astype(object)
    return d.month, d.day


def find(libraries: dict, taken: set, least: int, names: dict, looks: dict, birthdays: dict, albums=(), chores=frozenset()) -> list[Trip]:
    """taken: (owner, day) that belong to a trip. least: signs that are needed. Two people share a moment if they took photos close to each other
    within the hour."""
    know, by_day = {o: usual(p, taken, o, names, chores) for o, p in libraries.items()}, defaultdict(dict)
    for o, p in libraries.items():
        ix = defaultdict(list)
        for i in good(p, range(len(p)), chores):
            if (o, int(p.day[i])) not in taken:
                ix[int(p.day[i])].append(i)
        for d, some in ix.items():
            by_day[d][o] = some
    out = []
    for d, them in by_day.items():
        left = sorted(them, key=str) if sum(map(len, them.values())) >= FEW else []
        while left:
            on, more = [left[0]], [left.pop(0)]
            while more:
                a = more.pop()
                for b in [b for b in left if _met(libraries[a], them[a], libraries[b], them[b])]:
                    left.remove(b), on.append(b), more.append(b)
            here = {o: them[o] for o in on}
            if sum(map(len, here.values())) < FEW or weight(found := signs(d, here, libraries, know, names, looks, birthdays, albums)) < least:
                continue
            photos = [(o, int(i)) for o in on for i in np.flatnonzero(libraries[o].day == d) if libraries[o].counts(i)]
            out.append(Trip(d, d, {o: (d, d) for o in on}, sorted(photos, key=lambda k: (libraries[k[0]].when[k[1]], str(k[0]), k[1])), found))
    return out
