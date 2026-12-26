"""Who probably lives with this person. Only a guess to ask about: nothing uses it until the person confirms it."""
from __future__ import annotations

from collections import Counter, defaultdict

import numpy as np

from almanac.moments.timeline import km
from almanac.moments.trips import Photos

YEAR = 365
SPOT = 0.002           # degrees, about 200 m
NEAR_HOME_KM = 0.3
FEWEST_WEEKS, OFTEN = 4, 0.15  # seen at home in this many weeks, and in this share of the weeks with photos there


def houses(p: Photos) -> list[np.ndarray]:
    """The exact spots lived at in the last year: in each home area (about 5 km wide), where photos were taken on most days."""
    if not len(p):
        return []
    recent = (p.day > p.day[-1] - YEAR) & ~np.isnan(p.own_place[:, 0])
    out = []
    for base in max(p.bases().items(), default=(0, []))[1]:
        near = np.flatnonzero(recent & (np.abs(p.own_place - base).max(1) <= 0.025))
        spots = Counter(cell for _, cell in {(int(p.day[i]), tuple(np.round(p.own_place[i] / SPOT).astype(int))) for i in near})
        if spots:
            best = np.array(spots.most_common(1)[0][0])
            same = near[(np.round(p.own_place[near] / SPOT) == best).all(1)]
            out.append(np.median(p.own_place[same], 0))
    return out


def weeks_seen(p: Photos, faces) -> tuple[int, dict]:
    """(weeks of the last year with photos at home, {(person, name): the weeks they were seen there}).
    faces: (photo, person, name)."""
    spots = houses(p)
    if not spots:
        return 0, {}
    ok = np.flatnonzero((p.day > p.day[-1] - YEAR) & ~np.isnan(p.place[:, 0]))
    far = np.min([km(p.place[ok], s) for s in spots], axis=0)
    at = {p.rows["id"][i]: int(p.day[i]) // 7 for i in ok[far <= NEAR_HOME_KM]}
    seen = defaultdict(set)
    for photo, person, name in faces:
        if photo in at:
            seen[person, name].add(at[photo])
    return len(set(at.values())), seen


def ask(p: Photos, faces, partners, own_name: str) -> list[dict]:
    """People to ask about, the surest first: [{"ids", "name", "weeks", "of", "partner"}].

    partners: (user, name) of those who share libraries both ways. Whether somebody else's photos come from the same house
    is not used: the question itself would tell where they live.
    """
    first = lambda name: (name.split() or [""])[0].casefold()
    of, seen = weeks_seen(p, faces)
    found: dict[str, dict] = {}
    for (person, name), weeks in seen.items():  # one person may have been recognised as two, under one name
        x = found.setdefault(name.strip().casefold(), {"ids": [], "name": name.strip(), "weeks": set(), "partner": False})
        x["ids"].append(person)
        x["weeks"] |= weeks
    for user, name in partners:
        same = [x for x in found.values() if first(x["name"]) == first(name)] or [
            found.setdefault(name.strip().casefold(), {"ids": [], "name": name.strip(), "weeks": set(), "partner": False})]
        for x in same:
            x["ids"].append(str(user))
            x["partner"] = True
    out = [{**x, "weeks": len(x["weeks"]), "of": of} for x in found.values() if first(x["name"]) != first(own_name)
           and (x["partner"] or len(x["weeks"]) >= FEWEST_WEEKS and len(x["weeks"]) >= OFTEN * of)]
    return sorted(out, key=lambda x: (not x["partner"], -x["weeks"], x["name"]))[:8]


def first_together(days) -> str | None:
    """The month from which two people are regularly in the same place or photo: that month and two of the three from it
    on have such days. days: days since 1970."""
    count = Counter(str((np.datetime64("1970-01-01") + np.timedelta64(int(d), "D")).astype("datetime64[M]")) for d in set(days))
    for m in sorted(count):
        if sum(count[str(np.datetime64(m) + np.timedelta64(k, "M"))] >= 2 for k in range(3)) >= 2:
            return m
    return None
