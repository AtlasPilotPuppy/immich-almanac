"""One person, as whoever looks knows them: the photos of them this one can open, the trips they share, who else was there, and what was written
about it. Worked out when asked for; nothing of it is kept or sent. A face opens this page only for those who can see it: from their own library,
or from a trip they were on."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date
from uuid import UUID

import numpy as np

from almanac import guests

OTHERS, TOGETHER = 40, 2  # people told about at most; on one photo alone somebody may just have passed by
BEST, PLACES = 12, 10


class Near:
    """The faces this person can see: on their trips, and in their own library."""

    def __init__(self, pipe, user: UUID):
        self.trips, self.on = guests._seen(pipe, user)
        self.faces = {(o, p) for _, o, p in self.on} | {(user, UUID(p)) for p, *_ in pipe.db.people(user, own=True)}


def find(crowd, key: UUID) -> UUID | None:
    """Who that is, by their account or by any of their faces."""
    return key if key in crowd.who.values() else next((w for (_, p), w in crowd.who.items() if p == key), None)


def photos(pipe, lib, near, crowd, keys: list[UUID], trip: str | None = None) -> set[UUID]:
    """The photos this person can open with all of these people on them."""
    found = None
    for k in keys:
        if (w := find(crowd, k)) is None:
            raise ValueError("nobody you can see")
        those = {a for a, *_ in pipe.db.photos_with([f for f, x in crowd.who.items() if x == w])}
        found = those if found is None else found & those
    if trip is not None:
        some = near.trips[trip][2] if trip in near.trips else guests._seen(pipe, crowd.user, trip)[0].get(trip, (0, 0, set()))[2]
        found = set(some) if found is None else found & some
    return {a for a in found or () if (n := lib.n.get(a)) is not None and not lib.out[n]}


def key_of_hand(pipe, faces: set, user: UUID) -> list[str] | None:
    """[library, person] of somebody only Almanac knows and whom this person named first, so that they may give them another name."""
    return next(([str(o), str(p)] for o, p in pipe.conn.execute("SELECT owner_id, person FROM almanac.somebody WHERE owner_id=%s", (user,)) if (o, p) in faces), None)


def page(pipe, lib, near, crowd, key: UUID) -> dict:
    user, me = crowd.user, find(crowd, crowd.user)
    if (who := find(crowd, key)) is None:
        raise ValueError("Nobody you can see: a face opens here if it is in your own photos, or on a trip you were on.")
    c, faces = pipe.conn, {f for f, w in crowd.who.items() if w == who}
    every = photos(pipe, lib, near, crowd, [who])
    mine, on, by_trip = Counter(), defaultdict(set), defaultdict(lambda: defaultdict(set))
    for a, o, p in pipe.db.faces_on(list(every)):
        if (o, p) in faces:
            mine[o, p] += 1
        if (o, p) in crowd.who:
            on[crowd.who[o, p]].add(a)
    where_ = defaultdict(set)
    for t, (_, _, some) in near.trips.items():
        for a in some:
            where_[a].add(t)
    for a, o, p in near.on:
        for t in where_[a]:
            by_trip[t][crowd.who[o, p]].add(a)
    held = {t: (set(m), last, status, title) for t, m, last, status, title in c.execute("SELECT id, members, last_day, status, title FROM almanac.trip WHERE id = ANY(%s)", (list(near.trips),))}
    score = {a: (s or 0) + (f or 0) for a, s, f in c.execute("SELECT asset_id, (draft->>'score')::float, (draft->>'feeling')::float FROM almanac.photo_score WHERE draft IS NOT NULL AND asset_id = ANY(%s)", (list(every),))}
    good = lambda some: sorted(some, key=lambda a: (-score.get(a, 0), lib.n[a]))
    trips = []
    for t, (title, first, some) in near.trips.items():
        seen, took = some & every, who in held[t][0]  # recognised there, or their own photos are in it
        if len(seen) >= TOGETHER or took:
            trips.append({"id": t, "title": title, "first": first.isoformat(), "last": held[t][1].isoformat(), "photos": len(seen), "took": took, "picture": str(good(seen)[0]) if seen else None,
                          "people": [str(w) for w, x in by_trip[t].items() if w != who and crowd.name.get(w) and len(x) >= TOGETHER]})
    trips.sort(key=lambda t: t["first"], reverse=True)
    shared = Counter(w for t in trips for w in t["people"])
    others = [{**crowd.row(w, {f: 1 for f, x in crowd.who.items() if x == w}), "id": str(w), "also": [], "user": str(w) if w in crowd.users else None, "photos": len(x), "trips": shared[str(w)]}
              for w, x in on.items() if w != who and crowd.name.get(w) and (len(x) >= TOGETHER or shared[str(w)])]
    others.sort(key=lambda x: (-x["photos"], -x["trips"]))
    at = np.array(sorted(lib.n[a] for a in every), int)
    day = lambda n: date.fromordinal(date(1970, 1, 1).toordinal() + int(lib.day[n])).isoformat()
    towns, days = Counter(), defaultdict(set)
    for _, when, _, _, city, country in pipe.db.whereabouts(list(every)):
        if country:
            towns[city or "", country] += 1
            days[city or "", country].add(when.date())
    best, had = [], Counter()
    for a in good(score.keys() & every):  # not a whole afternoon of one birthday
        if had[lib.day[lib.n[a]]] < 2 and len(best) < BEST:
            had[lib.day[lib.n[a]]] += 1
            best.append({"id": str(a), "owner": str(lib.owners[lib.who[lib.n[a]]]), "day": day(lib.n[a])})
    row = crowd.row(who, dict(mine) or {f: 0 for f in faces})
    kept = guests.contacts(pipe)
    contact = guests.address_of(kept, who, row) if row["name"] and who not in crowd.users else None
    known = {x["id"] for x in others[:OTHERS]}
    together = {UUID(k): on[UUID(k)] for k in known}
    for t in trips:  # in how many photos of the trip both are
        t["with"] = {str(w): n for w, x in together.items() if (n := len(x & near.trips[t["id"]][2]))}
    return {**row, "id": str(who), "user": str(who) if who in crowd.users else None, "you": who == me, "contact": contact and contact["id"], "contacts": kept, "hand": key_of_hand(pipe, faces, user), "count": len(every),
            "together": len(on.get(me, ())) if me and me != who else None, "first": day(at[0]) if len(at) else None, "last": day(at[-1]) if len(at) else None,
            "years": {str(y): int(n) for y, n in zip(*np.unique(lib.year[at], return_counts=True))}, "trips": [{**t, "people": [w for w in t["people"] if w in known]} for t in trips],
            "people": others[:OTHERS], "places": [{"name": n, "country": k, "photos": x, "days": len(days[n, k])} for (n, k), x in towns.most_common(PLACES)], "best": best,
            "own": next((str(p) for o, p in sorted(faces, key=lambda f: -mine[f]) if o == user), None)}
