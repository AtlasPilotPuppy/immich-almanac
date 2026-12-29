"""Trips of a group: each person's own trips, joined when they were in the same place on the same day."""
from __future__ import annotations

import hashlib
from collections import Counter, defaultdict
from dataclasses import dataclass, field

import numpy as np

from almanac.moments.segment import even
from almanac.moments.timeline import AWAY_KM, DAY, NIGHT, fill, from_home, homes, km, outings, trips
from almanac.similarity import raw
from almanac.source.db import LIBRARY

AT_HOME_KM = 5     # nearer to a home than this is at home; and two people this close within an hour were together
SAME_DAY_KM = 200  # people on one trip may be this far apart for part of a day
ALIKE, BURST = 0.95, 10  # near-identical shots within ten seconds: one is enough for an album
AGAIN = 300       # so are nearly identical ones when somebody tries the same picture again within five minutes
QUIET = 3         # days without a new photo after which a trip is over, whoever is home
PRINTS = 3        # photos of old printed photographs that an album takes from one day


@dataclass
class Photos:
    """One person's photos in time order, as parallel lists."""
    rows: dict[str, list]
    when: np.ndarray
    own_place: np.ndarray   # NaN without GPS
    place: np.ndarray       # borrowed from a neighbour where missing
    day: np.ndarray
    vecs: np.ndarray | None = None
    left_out: dict[str, str] = field(default_factory=dict)  # photo id -> why
    guest: np.ndarray | None = None  # why a received picture is in no trip, or None; see almanac.moments.origin
    home: dict | None = None  # known already, when these are only some of the person's photos
    every_place: np.ndarray | None = None  # as stored in the files, received pictures too: only for deciding what to hide
    sure: np.ndarray | None = None   # from their own camera; None: all are
    held: set = field(default_factory=set)  # photos of shots held back in any version, see almanac.similarity.raw
    prints: set = field(default_factory=set)  # photos taken of old printed photographs: true of the day, but they show another time
    scans: set = field(default_factory=set)  # old photographs that were scanned and carry a date somebody gave them: it may be a guess
    behind: dict[str, str] = field(default_factory=dict)  # frame -> the better frame of the same picture, see almanac.similarity.frames
    marks: dict[str, dict] = field(default_factory=dict)  # photo -> what a person said of it, see almanac.tags
    guests: np.ndarray | None = None  # taken by somebody without an account, who added it through a link; see almanac.late
    kinds: dict | None = None  # photo -> kind of photo, worked out when it is first needed
    _bases: tuple | None = None
    _shots: list | None = None
    _finished: dict | None = None

    @classmethod
    def of(cls, rows, vectors=()):
        cols = dict(zip(LIBRARY, map(list, zip(*rows)))) if rows else {c: [] for c in LIBRARY}
        when = np.array(cols["when"], float)
        raw = np.array([(np.nan, np.nan) if a is None or b is None else (a, b) for a, b in zip(cols["lat"], cols["lon"])], float).reshape(-1, 2)
        vecs, at = None, {i: n for n, i in enumerate(cols["id"])}
        for i, v in vectors:
            if vecs is None:
                vecs = np.zeros((len(when), len(v)), np.float32)
            if i in at:
                vecs[at[i]] = v
        return cls(cols, when, raw, fill(when, raw) if len(when) else raw, ((when - NIGHT) // DAY).astype(int), vecs)

    def rank(self) -> list[int]:
        """How much a person wants each photo: more than 0 if they marked it, here or in Immich, and less if it is to be left out."""
        def one(said, liked):
            return 1000 if said.get("top") else -1 if said.get("keep") == "out" else liked + 500 * (said.get("keep") == "best") + 10 * max(0, said.get("score", 0) - 5)
        if not self.marks:
            return self.rows["liked"]
        out = list(self.rows["liked"])
        for n, a in enumerate(self.rows["id"]):  # asked for each trip, and few photos are marked
            if a in self.marks:
                out[n] = one(self.marks[a], out[n])
        return out

    def shots(self) -> list[list[str]]:
        """Photos saved both as RAW and as a finished picture; see almanac.similarity.raw."""
        if self._shots is None:
            self._shots = raw.shots(self.rows["id"], self.rows["file"], self.when, self.rank())
        return self._shots

    def finished(self) -> dict[str, list[str]]:
        """{RAW file: finished pictures of the same shot, best first}"""
        if self._finished is None:
            is_raw = {i for i, f in zip(self.rows["id"], self.rows["file"]) if raw.is_raw(f)}
            self._finished = {r: [i for i in s if i not in is_raw] for s in self.shots() for r in s if r in is_raw}
        return self._finished

    def bases(self):
        if self.home is not None or not len(self):
            return self.home or {}
        if self._bases is None or self._bases[0] is not self.place:  # places are replaced once, by origin.sort_out
            self._bases = self.place, homes(self.day, self.place)
        return self._bases[1]

    def within(self, ids: set) -> Photos:
        """Only these photos, with no place borrowed from the others."""
        keep = np.array([i in ids for i in self.rows["id"]], bool)
        rows = {c: [x for x, k in zip(v, keep) if k] for c, v in self.rows.items()}
        own = self.own_place[keep]
        return Photos(rows, self.when[keep], own, fill(self.when[keep], own) if keep.any() else own, self.day[keep],
                      None if self.vecs is None else self.vecs[keep], self.left_out,
                      None if self.guest is None else self.guest[keep], self.bases(), held=self.held, prints=self.prints, scans=self.scans, behind=self.behind, marks=self.marks)

    def counts(self, i) -> bool:
        """Whether this photo says anything about where this person was and with whom."""
        return self.guest is None or self.guest[i] is None

    def __len__(self):
        return len(self.when)


@dataclass
class Trip:
    first: int
    last: int
    travellers: dict   # owner -> (first day, last day)
    photos: list       # (owner, index), in time order
    signs: dict = field(default_factory=dict)  # why a day at home or near it counts, see almanac.moments.nearby


def own_trips(p: Photos):
    """[(first day, last day)] and the homes they are away from."""
    if not len(p):
        return [], {}
    home = p.bases()
    return [(a, b) for a, b, _ in trips(p.when, p.place, home)], home


def set_out(p: Photos, first: int) -> str | None:
    """The state somebody left from: where their home is, when they were there in the two days before."""
    ix = np.flatnonzero((p.day >= first - 2) & (p.day < first) & ~np.isnan(p.own_place[:, 0]))
    return p.rows["state"][ix[-1]] if len(ix) and at_home(p, p.own_place[ix[-1]][None], first - 1)[0] else None


def home_regions(p: Photos) -> set[str]:
    """States someone has a home in, so a trip is not named after them when it went anywhere else."""
    seen = Counter()
    for half, bases in p.bases().items():
        ix = np.flatnonzero((p.day // 182 == half) & ~np.isnan(p.own_place[:, 0]))
        seen.update(s for i in ix[from_home(p.own_place[ix], bases[:1]) <= AWAY_KM] if (s := p.rows["state"][i]))
    return {s for s, n in seen.items() if n >= 0.2 * sum(seen.values())}


def beside(p, q, first, last):
    """Whether two people were within reach of each other on at least half of these days. Compares their closest
    photos, because the middle of a day on the road says little."""
    near = 0
    for d in range(first, last + 1):
        a, b = (x.place[(x.day == d) & ~np.isnan(x.place[:, 0])] for x in (p, q))
        near += len(a) > 0 and len(b) > 0 and bool((km(a[:, None], b[None]) <= AWAY_KM).any())
    return near * 2 >= last - first + 1


def day_trips(libraries: dict, taken: set, seen=frozenset(), others: Photos | None = None) -> list[Trip]:
    """Days out without a night away: a flight, a day in the desert. One that led far from every home, for those who were on it together, which
    means photos close in time and place, or one in the other's photo. taken: (owner, day) that belong to a longer trip.
    seen: {(frozenset of two owners, day)}: one took a photo of the other, away from a home of both."""
    out, by_day = [], defaultdict(dict)
    for o, p in libraries.items():
        known = ~np.isnan(p.place[:, 0]) if len(p) else ()
        for d in np.unique(p.day):
            base = p.bases().get(int(d // 182))
            if (o, int(d)) in taken or base is None:
                continue
            ix = [i for i in np.flatnonzero((p.day == d) & known) if p.counts(i)]
            far = from_home(p.place[ix], base) if ix else np.zeros(0)
            if (far > AT_HOME_KM).any():
                by_day[int(d)][o] = [i for i, k in zip(ix, far) if k > AT_HOME_KM], bool((far > AWAY_KM).any())
    for d, them in by_day.items():
        left = set(them)
        while start := next((o for o in sorted(left, key=str) if them[o][1]), None):
            on, more = {start}, [start]
            left.discard(start)
            while more:
                a = more.pop()
                for b in sorted(left, key=str):
                    if (frozenset((a, b)), d) in seen or _met(libraries[a], them[a][0], libraries[b], them[b][0]):
                        on.add(b), more.append(b), left.discard(b)
            photos = {}
            for o in on:
                p, away = libraries[o], them[o][0]
                inside = (p.when >= p.when[away[0]]) & (p.when <= p.when[away[-1]]) & np.isnan(p.place[:, 0])
                photos |= {(o, int(i)): p.when[i] for i in [*away, *(i for i in np.flatnonzero(inside) if p.counts(i))]}
            for i in np.flatnonzero((others.day == d) & ~np.isnan(others.place[:, 0])) if others is not None and len(others) else ():
                if any(_met(others, [i], libraries[o], them[o][0]) for o in on):
                    photos["", int(i)] = others.when[i]
            out.append(Trip(d, d, {o: (d, d) for o in on}, sorted(photos, key=lambda k: (photos[k], str(k[0]), k[1]))))
    return out


def _met(p, some, q, others) -> bool:
    """Whether two people took photos close to each other, within the hour."""
    near = km(p.place[some][:, None], q.place[others][None]) <= AT_HOME_KM
    return bool((near & (np.abs(p.when[some][:, None] - q.when[others][None]) <= 3600)).any())


def where(p: Photos, first, last):
    """{day: middle of that day's places}"""
    out = {}
    for d in range(first, last + 1):
        spot = p.place[(p.day == d) & ~np.isnan(p.place[:, 0])]
        if len(spot):
            out[d] = np.median(spot, 0)
    return out


def together(libraries: dict, others: Photos | None = None) -> list[Trip]:
    """libraries: owner -> Photos. others: photos of more people that everyone here can see."""
    single, home = [], {}
    for owner, p in libraries.items():
        found, bases = own_trips(p)
        home[owner] = np.zeros(len(p), bool)  # which photos were taken at a home; for all at once, since for one alone it takes nearly as long
        for half, base in bases.items():
            ix = np.flatnonzero((p.day // 182 == half) & ~np.isnan(p.place[:, 0]))
            home[owner][ix] = from_home(p.place[ix], base) <= AWAY_KM
        single += [(owner, a, b, where(p, a, b)) for a, b in found]
    parent = list(range(len(single)))

    def root(i):
        while parent[i] != i:
            i = parent[i]
        return i
    for i, (o1, a1, b1, w1) in enumerate(single):
        for j in range(i):
            o2, a2, b2, w2 = single[j]
            if o1 != o2 and a1 <= b2 and a2 <= b1 and (
                    any(km(w1[d], w2[d]) <= AWAY_KM for d in w1.keys() & w2.keys())
                    or beside(libraries[o1], libraries[o2], *min((a1, b1), (a2, b2), key=lambda x: x[1] - x[0]))):
                parent[root(i)] = root(j)
    joined = defaultdict(list)
    for i, s in enumerate(single):
        joined[root(i)].append(s)
    out = []
    for parts in joined.values():
        first, last = min(p[1] for p in parts), max(p[2] for p in parts)
        path = defaultdict(list)
        for _, _, _, w in parts:
            for d, spot in w.items():
                path[d].append(spot)
        chosen = {}
        for owner, a, b, _ in parts:
            p = libraries[owner]
            for i in np.flatnonzero((p.day >= a) & (p.day <= b)):
                if not home[owner][i]:  # else packing at home
                    chosen[owner, int(i)] = p.when[i]
        travellers = {}
        for owner, a, b, _ in parts:
            x = travellers.get(owner, (a, b))
            travellers[owner] = (min(a, x[0]), max(b, x[1]))
        guests = [(o, p) for o, p in libraries.items() if o not in travellers] + ([("", others)] if others is not None else [])
        for owner, p in guests:  # took photos beside the travellers, without a trip of their own
            for i in np.flatnonzero((p.day >= first) & (p.day <= last) & ~np.isnan(p.place[:, 0])):
                if any(km(p.place[i], spot) <= AWAY_KM for spot in path.get(int(p.day[i]), [])):
                    chosen[owner, int(i)] = p.when[i]
        photos = [k for k, _ in sorted(chosen.items(), key=lambda x: (x[1], str(x[0][0]), x[0][1]))]
        if photos:
            out.append(Trip(first, last, travellers, photos))
    return sorted(out, key=lambda t: -t.first)


def there(found: list[Trip], libraries: dict, seen=frozenset(), others: Photos | None = None) -> list[Trip]:
    """Each trip only for the people who were on it, day by day. Sharing a library does not put two people in one place.

    Together: photos within reach of each other on that day, except at a home of both, or one is in the other's photo.
    Days without evidence follow the nearest day that has some. Days apart become a trip of each person alone.
    seen: {(frozenset of two owners, day)}: one took a photo of the other, away from a home of both.
    """
    out = []
    for t in found:
        people = sorted({o for o, _ in t.photos if o in libraries}, key=str)
        if len(people) < 2:
            out.append(t)
            continue
        spots = {o: spots_by_day(libraries[o], t.first, t.last) for o in people}
        state: dict = {o: {} for o in people}
        for d in range(t.first, t.last + 1):
            for n, a in enumerate(people):
                for b in people[n + 1:]:
                    now = True if (frozenset((a, b)), d) in seen else None
                    x, y = (spots[o].get(d) for o in (a, b))
                    x = around(spots[a], d) if x is None and y is not None else x
                    y = around(spots[b], d) if y is None and x is not None else y
                    if x is not None and y is not None:
                        close = (km(x[:, None], y[None]) <= AWAY_KM).any(1)
                        homely = at_home(libraries[a], x, d) & at_home(libraries[b], x, d)
                        if (close & ~homely).any():
                            now = True
                        elif not close.any() and km(x[:, None], y[None]).min() > (SAME_DAY_KM if now else AWAY_KM):
                            now = False  # too far apart: the face is on a screen or a mistake
                    if now is not None:
                        state[a][d] = state[a].get(d, False) or now
                        state[b][d] = state[b].get(d, False) or now
        joined = [o for o in people if any(state[o].values())]
        full = {}
        for o in people:
            known = sorted(state[o])
            full[o] = {d: o in joined and state[o][min(known, key=lambda k: (abs(k - d), k))] for d in range(t.first, t.last + 1)}
            for a, b in runs([d for d, x in full[o].items() if not x]):
                if o in joined and a == b:
                    full[o][a] = True  # one day on different paths is still one trip
        day = lambda o, i: int((libraries[o] if o in libraries else others).day[i])
        for a, b in runs([d for d in range(t.first, t.last + 1) if sum(full[o][d] for o in people) > 1]):
            proof = max(sum(state[o].get(d, False) for d in range(a, b + 1)) for o in people)
            on = [o for o in people if any(full[o][d] for d in range(a, b + 1))]
            if a == b or proof < 2 and b - a > 1:  # one meeting does not make days together
                for o in people:
                    full[o].update({d: False for d in range(a, b + 1)})
                continue
            photos = [(o, i) for o, i in t.photos if a <= day(o, i) <= b and (o not in libraries or full[o][day(o, i)])]
            out.append(Trip(a, b, {o: (a, b) for o in on}, photos))
        sent = {(o, i) for o, i in t.photos if o in libraries and libraries[o].sure is not None and not libraries[o].sure[i] and any(
            near(libraries[o].own_place[i], spots[x].get(day(o, i))) for x in people if x != o)}  # theirs, passed on
        for o in people:
            if o in t.travellers:
                a0, b0 = t.travellers[o]
                for a, b in runs([d for d, x in full[o].items() if not x and a0 <= d <= b0]):
                    photos = [(x, i) for x, i in t.photos if a <= day(x, i) <= b and (x, i) not in sent and (
                        x == o or x not in libraries and near(others.place[i], spots[o].get(day(x, i))))]
                    if b > a and any(x == o for x, _ in photos):
                        out.append(Trip(a, b, {o: (a, b)}, photos))
    return sorted(out, key=lambda t: -t.first)


def near(place, spots) -> bool:
    return spots is not None and not np.isnan(place[0]) and bool((km(place, spots) <= AWAY_KM).any())


def around(spots: dict, d: int):
    """Where somebody was on a day without a photo: the same place the day before and the day after."""
    x, y = spots.get(d - 1), spots.get(d + 1)
    return x if x is not None and y is not None and km(x[-1], y[0]) <= AWAY_KM else None


def spots_by_day(p: Photos, first, last) -> dict:
    """Where this person's own camera was. A picture from another camera may have been sent by the very person asked about."""
    ix = np.flatnonzero((p.day >= first) & (p.day <= last) & ~np.isnan(p.own_place[:, 0]) & (True if p.sure is None else p.sure))
    return {int(d): p.own_place[ix[p.day[ix] == d]] for d in np.unique(p.day[ix])}


def at_home(p: Photos, places, d) -> np.ndarray:
    base = p.bases().get(int(d // 182))
    return np.zeros(len(places), bool) if base is None else from_home(places, base) <= AWAY_KM


def runs(days: list[int]) -> list[tuple[int, int]]:
    """[(first, last)] of consecutive days."""
    out: list[list[int]] = []
    for d in days:
        if out and d == out[-1][1] + 1:
            out[-1][1] = d
        else:
            out.append([d, d])
    return [(a, b) for a, b in out]


def for_album(photos, lib):
    """Photos worth showing: no strays, no private ones, no RAW file beside its finished picture, one of each burst, stack or
    shared copy."""
    kept, checksums = [], {}
    rank = {o: lib(o).rank() for o in {o for o, _ in photos}}
    shows = lambda p, i: not (p.marks.get(p.rows["id"][i], {}).get("keep") == "out" or p.rows["id"][i] in p.left_out or p.rows["id"][i] in p.held or not p.counts(i) or p.rows["spare"][i] or not p.rows["preview"][i])
    there = {lib(o).rows["id"][i] for o, i in photos if shows(lib(o), i)}
    for o, i in photos:
        p = lib(o)
        r = p.rows
        if not shows(p, i) or r["checksum"][i] in checksums or not there.isdisjoint(p.finished().get(r["id"][i], ())) or p.behind.get(r["id"][i]) in there:
            continue
        checksums[r["checksum"][i]] = True
        twin = next((k for k in range(len(kept) - 1, max(-1, len(kept) - 12), -1) if kept[k][0] == o
                     and p.when[i] - p.when[kept[k][1]] <= AGAIN and p.vecs is not None
                     and float(p.vecs[i] @ p.vecs[kept[k][1]]) >= ALIKE), None)
        if twin is None:
            kept.append((o, i))
        elif rank[o][i] > rank[o][kept[twin][1]]:
            kept[twin] = (o, i)
    days = defaultdict(list)
    for o, i in kept:
        if is_print(lib, o, i):
            days[int(lib(o).day[i])].append((o, i))
    drop = set()
    for v in days.values():  # those somebody marked, then some from the whole day
        ranked = sorted(v, key=lambda x: -rank[x[0]][x[1]])
        marked = [x for x in ranked if rank[x[0]][x[1]] > 0][:PRINTS]
        rest = [x for x in v if x not in marked]
        room = PRINTS - len(marked)
        drop |= set(v) - set(marked) - set(even(rest, room) if room > 1 else rest[:room])
    return [x for x in kept if x not in drop]


def is_print(lib, o, i) -> bool:
    return lib(o).rows["id"][i] in lib(o).prints


def stops(photos, lib, index):
    """[(day, photos, city, state, country, [nearby places], middle)], one per outing with a location."""
    if not photos:
        return []
    when = np.array([lib(o).when[i] for o, i in photos])
    place = np.array([lib(o).place[i] for o, i in photos])
    cuts, out = np.r_[outings(when, place), len(photos)], []
    for a, b in zip(cuts, cuts[1:]):
        spot = place[a:b][~np.isnan(place[a:b, 0])]
        if len(spot):
            text = Counter(tuple(lib(o).rows[c][i] for c in ("city", "state", "country")) for o, i in photos[a:b]
                           if lib(o).rows["country"][i]).most_common(1)
            near = index.near(*np.median(spot, 0)) if index else []
            out.append((int((when[a] - NIGHT) // DAY), int(b - a), *(text[0][0] if text else (None,) * 3), near,
                        [round(float(x), 3) for x in np.median(spot, 0)]))
    return out


def away_until(t: Trip, libraries: dict, today: int) -> int | None:
    """The day until which a trip counts as under way, or None if it is over: everybody on it took a photo at home since, or there was nothing new
    for QUIET days. Who took none since may still be on the way."""
    if t.signs or t.last + QUIET < today:
        return None
    for o in t.travellers:
        p = libraries[o]
        ix = np.flatnonzero((p.day >= t.first) & ~np.isnan(p.own_place[:, 0]) & (True if p.sure is None else p.sure))
        home = at_home(p, p.own_place[ix], t.last) if len(ix) else np.zeros(0, bool)
        away = p.when[ix[~home & (p.day[ix] <= t.last)]]
        if not (p.when[ix[home]] > away.max(initial=-np.inf)).any():
            return t.last + QUIET
    return None


def same(decided: dict, found: list, grown=frozenset()) -> dict:
    """{index of a trip just found: id of the trip a person decided on}, each used once, best match first. They are the
    same trip when they share at least half of the larger one, so a refused day does not hide the long trip around it.
    grown: those that were under way, which may be much longer by now. They are the same if nearly all of them is in it."""
    alike = lambda k, v, mine: max(len(v & mine) / max(len(v), len(mine)), 0.5 if k in grown and len(v & mine) >= 0.8 * len(v) else 0)
    pairs = sorted(((alike(k, v, mine), k, n) for k, v in decided.items()
                    for n, mine in enumerate(found) if v & mine), reverse=True)
    out = {}
    for share, k, n in pairs:
        if share >= 0.5 and n not in out and k not in out.values():
            out[n] = k
    return out


def trip_id(members, first_photo):
    """Stable while the first photo stays: a person's title and decision survive a rebuild."""
    return hashlib.sha256("|".join([*sorted(map(str, members)), first_photo]).encode()).hexdigest()[:16]
