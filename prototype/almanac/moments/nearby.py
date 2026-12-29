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
ALIKE = 0.85      # likeness of the photos of two days in a row, on average, for them to be one occasion
APART = 45        # days without a photo after which an album goes on to something else
OWN = 0.6         # of an album is of these days, for it to say that they belong together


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


def gathered(libraries: dict, taken: set, used: set, albums=(), chores=frozenset()) -> list[Trip]:
    """What belongs together among photos that say nothing about where they were taken. Two things tell: an album that somebody made of them, and for days in a
    row that the photos look alike. Old photographs that were scanned (Photos.scans) come first: many share one date that somebody guessed, so that date is
    no day, and the album is what they have. taken: (owner, day) that belong to a trip. used: photos of one."""
    out = []
    for o, p in libraries.items():
        nowhere, day = np.isnan(p.own_place[:, 0]), defaultdict(list)
        ids, scans, gone = p.rows["id"], p.scans, set(used)
        fit = good(p, range(len(p)), chores)
        shown = {ids[i] for i in fit}
        free = [i for i in fit if ids[i] not in used and (ids[i] in scans or nowhere[i] and (o, int(p.day[i])) not in taken)]
        sets = [(ix, len(all_ & shown)) for _, all_ in albums if len(ix := [i for i in free if ids[i] in all_]) >= EACH]
        for ix, size in sorted(sets, key=lambda x: -len(x[0])):
            ix, cuts = sorted(ix, key=lambda i: p.when[i]), [0]
            cuts += [n for n in range(1, len(ix)) if p.day[ix[n]] - p.day[ix[n - 1]] > APART]
            for a, b in zip(cuts, [*cuts[1:], len(ix)]):
                part = [i for i in ix[a:b] if ids[i] not in gone]
                old = sum(ids[i] in scans for i in part) * 2 > len(part)
                if len(part) >= (EACH if old else FEW) and len(part) * 2 >= b - a and b - a >= OWN * size and p.day[part[-1]] - p.day[part[0]] <= APART:
                    gone.update(ids[i] for i in part)
                    out.append(_of(p, o, part, {"album": True, **({"scans": len(part)} if old else {"days": int(p.day[part[-1]] - p.day[part[0]]) + 1})}))
        placed = {int(d) for d in p.day[~nowhere | ~np.isnan(p.place[:, 0])]}
        for i in free:
            if ids[i] not in gone and ids[i] not in scans and int(p.day[i]) not in placed:
                day[int(p.day[i])].append(i)
        busy = {d: ix for d, ix in day.items() if len(ix) >= FEW}
        look, run = {d: m / np.linalg.norm(m) for d, ix in busy.items() if p.vecs is not None and np.linalg.norm(m := p.vecs[ix].mean(0)) > 0}, []
        for d in [*sorted(look), None]:
            if run and (d is None or d != run[-1] + 1 or float(look[d] @ look[run[-1]]) < ALIKE):
                if len(run) > 1:
                    out.append(_of(p, o, [i for i in np.flatnonzero((p.day >= run[0]) & (p.day <= run[-1])) if p.counts(i) and ids[i] not in gone and ids[i] not in scans], {"days": len(run)}))
                run = []
            if d is not None:
                run.append(d)
    return out


def _of(p, owner, some, found) -> Trip:
    a, b = int(p.day[some[0]]), int(p.day[some[-1]])
    return Trip(a, b, {owner: (a, b)}, [(owner, int(i)) for i in some], found)


def find(libraries: dict, taken: set, least: int, names: dict, looks: dict, birthdays: dict, albums=(), chores=frozenset(), used=frozenset()) -> list[Trip]:
    """taken: (owner, day) that belong to a trip. used: photos that belong to something already. least: signs that are needed. Two people share a moment if they took photos close to each other
    within the hour."""
    know, by_day = {o: usual(p, taken, o, names, chores) for o, p in libraries.items()}, defaultdict(dict)
    for o, p in libraries.items():
        ix = defaultdict(list)
        for i in good(p, range(len(p)), chores):
            if (o, int(p.day[i])) not in taken and p.rows["id"][i] not in used:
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
            photos = [(o, int(i)) for o in on for i in np.flatnonzero(libraries[o].day == d) if libraries[o].counts(i) and libraries[o].rows["id"][i] not in used]
            out.append(Trip(d, d, {o: (d, d) for o in on}, sorted(photos, key=lambda k: (libraries[k[0]].when[k[1]], str(k[0]), k[1])), found))
    return out
