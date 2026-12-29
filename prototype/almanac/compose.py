"""Lays out what is to be written about one trip or journey: its occasions, key pictures and album texts, each with a card of
facts. Everything here is local and free. See docs/pipeline/captions.md; almanac.worker does the writing.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter, defaultdict
from datetime import timedelta, timezone
from pathlib import Path
from uuid import UUID

import numpy as np
from psycopg.types.json import Jsonb

from almanac import captions, context, detect, graph, linked, places, profile, region, taxonomy
from almanac.jobs import Queue
from almanac.moments import describe
from almanac.moments.timeline import km
from almanac.sheets import jpeg, keep
from almanac.source.paths import map_path
from almanac.weather import Area

TILES = 12
SAME_KM, SAME_TIME = 1.0, timedelta(minutes=20)
IN_ALL = 30                       # key pictures of a whole trip, unless a person wants more
FEWEST, MOST, PER_DAY = 3, 6, 3   # key pictures of a chapter or trip, and of a big day
TOWN_KM = 5   # further from its centre than this, a spot goes by the name of its village
FACETS = ("scene", "subject", "light")
FEAST = ("celebration/", "holiday/")   # activities that make an occasion one worth the day
ONE_FEAST = timedelta(hours=3)         # celebrations no further apart than this, near each other, are parts of one
ALL = ("occasion", "photo", "album")  # in this order: what others build on comes first


def occasions(sets: list[dict]) -> list[list[dict]]:
    """Two people at the same event make two sets of it. Sets of different people that overlap or follow within 20 minutes,
    within a kilometre, are one occasion. sets: {owner, start, end, spot or None}, any order."""
    out: list[list[dict]] = []
    def same(x, s):
        if x["owner"] == s["owner"]:
            return False
        if x["spot"] is None or s["spot"] is None:
            return s["start"] <= x["end"]
        return s["start"] <= x["end"] + SAME_TIME and float(km(np.array(x["spot"]), np.array([s["spot"]]))[0]) <= SAME_KM
    for s in sorted(sets, key=lambda s: s["start"]):
        for o in reversed(out[-3:]):
            if any(same(x, s) for x in o):
                o.append(s)
                break
        else:
            out.append([s])
    return out


def events(groups: list[list[dict]], albums: list[tuple[str, set, list[dict]]]) -> list[dict]:
    """Which occasions belong together, and what the family calls them: [{names, parts: [numbers of the occasions]}].
    albums: (name, its photos, when and where they were taken: {start, end, spot}) of their own albums from these days. An occasion belongs to an album when a photo of it is in there, or when
    it was going on at the same time and place as one that is. Celebrations of one day are parts of one when
    they are close in time and place, or in the same album."""
    near = lambda a, b: any(x["spot"] is None or y["spot"] is None or float(km(np.array(x["spot"]), np.array([y["spot"]]))[0]) <= SAME_KM for x in a for y in b)
    start, end = [min(s["start"] for s in g) for g in groups], [max(s["end"] for s in g) for g in groups]
    fest = [any(k.startswith(FEAST) for s in g for k in s["labels"].get("activity", {}).get("yes", [])) for g in groups]
    inside = [{name for name, ids, taken in albums if any(a in ids for s in g for a in s["photos"])
               or any(start[i] <= t["end"] + SAME_TIME and t["start"] <= end[i] + SAME_TIME and near(g, [t]) for t in taken)} for i, g in enumerate(groups)]
    out, home = [], {}
    for i, g in enumerate(groups):
        if not fest[i]:
            continue
        j = next((j for j in reversed(range(i)) if fest[j] and (start[i] - end[j] <= ONE_FEAST and near(g, groups[j]) or inside[i] & inside[j] and start[i] - end[j] < timedelta(hours=8))), None)
        if j is None:
            home[i] = len(out)
            out.append({"names": set(), "parts": []})
        else:
            home[i] = home[j]
        out[home[i]]["parts"].append(i)
        out[home[i]]["names"] |= inside[i]
    # What is no celebration keeps the album's name, but is no part of the feast: the drive there, a walk the next morning.
    return out + [{"names": inside[i], "parts": [i]} for i in range(len(groups)) if not fest[i] and inside[i]]


def say_day(conn, user: UUID, day, name: str) -> None:
    """What this day was, in a person's words; empty: nothing said."""
    if name := taxonomy.tidy(name):
        conn.execute("INSERT INTO almanac.day_name (said_by, day, name) VALUES (%s,%s,%s) ON CONFLICT (said_by, day) DO UPDATE SET name=excluded.name, at=now()", (user, day, name))
    else:
        conn.execute("DELETE FROM almanac.day_name WHERE said_by=%s AND day=%s", (user, day))


def named_days(conn, members, days) -> dict:
    """{day: (what those who were there say it was, who said it)}, the last word of each day."""
    return {d: (n, by) for d, n, by in conn.execute("SELECT day, name, said_by FROM almanac.day_name WHERE said_by = ANY(%s) AND day = ANY(%s) ORDER BY at", (list(members), list(days)))}


def day(pipe, trip: str) -> dict:
    """What is said of the day of this trip, and what it may have been: the festivals around it."""
    members, on, stops = pipe.conn.execute("SELECT members, first_day, facts->'stops' FROM almanac.trip WHERE id=%s", (trip,)).fetchone()
    towns = [t for t, in pipe.conn.execute("SELECT DISTINCT jsonb_array_elements_text(m.context->'towns') FROM almanac.moment m JOIN almanac.trip_moment x ON x.moment_id = m.id WHERE x.trip_id=%s AND jsonb_typeof(m.context->'towns')='array'", (trip,))]
    code = next((c for t in towns if (c := pipe.region.code(t.split(", ")[-1]))), None) if pipe.region else None
    ideas = list(dict.fromkeys([*(region._on(code, on) if code else ()), *(n for n, _, _ in region.around(code, on))]))
    return {"day": on.isoformat(), "name": named_days(pipe.conn, members, [on]).get(on, (None,))[0], "ideas": ideas[:4]}


def _day_was(day, name: str, who, composer) -> str:
    return f'somebody who was there says what {day.day} {day:%B} was: "{composer._said(name, who)}". That is right, whatever a small model called it, and the heart of the day'


def special(conn, trip: str) -> dict:
    return specials(conn, [trip])[trip]


def specials(conn, trips: list[str]) -> dict[str, dict]:
    """{trip: what makes it special, counted}: free, and known before anything is written about it."""
    rows = conn.execute("""SELECT t.id, t.last_day - t.first_day + 1, (SELECT count(*) FROM almanac.trip d WHERE d.parent = t.id AND d.kind = 'day'),
          count(DISTINCT x.moment_id) FILTER (WHERE a.chosen IS NOT NULL AND a.why && '{birthday,day,celebration}'), count(DISTINCT x.moment_id) FILTER (WHERE a.value >= 7.5),
          count(DISTINCT x.moment_id) FILTER (WHERE a.chosen IS NOT NULL AND a.why && '{family,friends,together}'), count(DISTINCT a.asset_id) FILTER (WHERE a.chosen IS NOT NULL OR a.value IS NULL), t.keys
        FROM almanac.trip t LEFT JOIN almanac.trip_asset a ON a.trip_id = t.id LEFT JOIN almanac.moment_asset x ON x.asset_id = a.asset_id WHERE t.id = ANY(%s) GROUP BY t.id""", (list(trips),)).fetchall()
    return {t: dict(zip(("days", "big", "feasts", "standout", "people", "chosen", "wish"), row)) for t, *row in rows}


def rank(s: dict) -> float:
    """One number for how special. A big day or a celebration counts far more than another ordinary day."""
    return s["days"] ** 0.5 + 2 * s["big"] + 2 * s["feasts"] + min(6, s["standout"] ** 0.5) + min(3, s["people"] ** 0.5 / 2)


def keys(s: dict, settings) -> tuple[int, int, bool]:
    """(key pictures for the whole trip, how many it would be without a person's wish, whether the dearest writers work on this trip)"""
    auto = max(1, min(IN_ALL, round(rank(s) * settings.keys), s["chosen"] // 4)) if s["chosen"] else 0
    return auto if s["wish"] is None else s["wish"], auto, bool(s["wish"]) or rank(s) >= settings.special


def wish(conn, trip: str, n: int | None) -> None:
    if n is not None and (type(n) is not int or not 0 <= n <= 60):
        raise ValueError("a number from 0 to 60")
    conn.execute("UPDATE almanac.trip SET keys=%s WHERE id=%s AND parent IS NULL", (n, trip))


def key_pictures(choices, most: int) -> list:
    """choices: [(photo, votes, occasion, day)]. The most chosen first, spread over occasions and days."""
    out, seen_o, seen_d = [], Counter(), Counter()
    left = list(choices)
    while left and len(out) < most:
        best = max(left, key=lambda c: (c[1] - 1.5 * seen_o[c[2]] - 0.5 * seen_d[c[3]], c[1], -left.index(c)))
        if best[1] < 1 or seen_o[best[2]] >= 2:
            left.remove(best)
            continue
        left.remove(best)
        out.append(best[0])
        seen_o[best[2]] += 1
        seen_d[best[3]] += 1
    return out


def _clock(a, b) -> str:
    same = (b - a) < timedelta(minutes=10)
    return f"{a:%A}, {a:%H:%M}" + ("" if same else f" to {b:%H:%M}")


def _about(day) -> str:
    return f"old photographs that somebody scanned, from about {day.year}: neither the month nor the day or the hour is known"


def _nowhere(saved) -> str | None:
    """What a big moment is when no photo of it says where it was: neither a trip nor a day at home may be claimed."""
    near = (saved or {}).get("near")
    if not near or saved.get("stops"):
        return "an album of old photographs" if near and near.get("scans") else None
    return "an album of old photographs" if near.get("scans") else "days in a row that belong together; no photo says where they were, so whether it was a trip is not known" if near.get("days", 0) > 1 \
        else "a day of which no photo says where it was"


def _part_of_day(h: int) -> str:
    return "night" if h < 5 else "morning" if h < 12 else "afternoon" if h < 17 else "evening" if h < 22 else "night"


def _facts(card: dict) -> dict:
    """A card without the order of its labels: the same ones in another order are no new facts, and no reason to write again."""
    return {k: sorted(sorted(re.split(r", |: ", x)) for x in v) if k in ("matched", "hints") else v for k, v in json.loads(json.dumps(card)).items() if k != "true"}


def writer(pipe, members) -> tuple[str, str]:
    """(who writes about a trip of these people, and how)"""
    them = [profile.load(pipe.conn, m) for m in members]
    me = next((p for p in them if p.voice), them[0])
    voice = me.voice or pipe.settings.voice
    return voice, profile.voices(me)[voice]["prompt"]


class Composer:
    def __init__(self, pipe, area: Area | None = None):
        self.pipe, self.conn, self.db, self.settings = pipe, pipe.conn, pipe.db, pipe.settings
        folder = self.settings.places_dir
        self.villages = places.Villages(folder) if folder and (folder / "villages.npy").exists() else None
        self.area = area or (Area(self.settings.weather_dir, own=self.settings.data_dir / "weather") if self.settings.weather_dir else None)

    def compose(self, root: str) -> dict:
        """Write the captions table for this journey or trip. What did not change keeps its texts."""
        c, pipe = self.conn, self.pipe
        row = c.execute("SELECT members, source, facts FROM almanac.trip WHERE id=%s AND parent IS NULL", (root,)).fetchone()
        if not row or row[1] == "album":
            raise ValueError("captions are written for whole trips of a person or of partners")
        members, source, facts = row
        self.members = list(members)
        private = source == "own"  # whoever they share with now or later may read these texts
        parts = c.execute("SELECT id, kind, first_day, last_day, facts, title, typed FROM almanac.trip WHERE id=%s OR parent=%s ORDER BY first_day, last_day DESC", (root, root)).fetchall()
        in_part = defaultdict(set)
        for tid, m in c.execute("SELECT trip_id, moment_id FROM almanac.trip_moment WHERE trip_id = ANY(%s)", ([p[0] for p in parts],)):
            in_part[tid].add(m)
        kept = self.kept = {r[0] for r in c.execute("SELECT asset_id FROM almanac.trip_asset WHERE trip_id=%s", (root,))}
        _, hobbies, people = pipe.own(members)
        agreed = [m for m in members if pipe.cloud_allowed(m)]
        own = pipe.own(agreed)[0]  # what somebody typed is sent only with their yes
        level = min((p.places or self.settings.places_level for p in people), key=places.LEVELS.index)
        self.names, self.signs = profile.told(people, self.settings)
        sets = self._sets(in_part[root], hobbies, level)
        if not sets:
            return {}
        self._told(sets, agreed)
        ids = [a for s in sets for a in s["photos"]]
        self.prints = {a for a, in c.execute("SELECT asset_id FROM almanac.moment_asset WHERE print AND asset_id = ANY(%s)", (ids,))}
        # Who is on an old print was not there that day.
        shots, texts = self.db.shots(ids), self.db.signs(ids)
        faces = [(a, None if a in self.prints else n, x) for a, n, x in self.db.face_boxes(ids)]
        users = self.db.user_names()
        owners = {o: users[o] for o in sorted({s["owner"] for s in sets}) if users.get(o, "").strip()}
        shown = {}
        for _, name, _ in faces:
            if name:
                shown.setdefault(context.first(name), name.split()[0])
        shown |= {context.first(n): n.split()[0] for n in owners.values()}
        who = context.cast([n for _, n, _ in faces if n] + list(owners.values()))
        names = {p: shown[n] for n, p in who.items()}
        everybody = [*users.values(), *(n for o in owners for _, n, *_ in self.db.people(o) if n), *(n for _, n, _ in faces if n)]
        self.known = context.name_words(everybody)
        birthdays = {(context.first(n), d.month, d.day) for n, d in self.db.birthdays({s["owner"] for s in sets})}
        on = defaultdict(list)
        for a, n, x in faces:
            on[a].append((n, x))
        # Words of their own album names, except the names of people. Only one that the map confirms is ever used.
        words = {w.casefold() for p in parts for t in p[4].get("titled", []) for w in re.findall(r"[^\W\d_]{3,}", places.spelled(t))} - self.known - set(who)
        self._measure(sets, shots, level, words)
        self.seen_on = defaultdict(list)  # everything models saw, by day
        for s in sets:
            self.seen_on[s["start"].date()] += s["seen"]
        # What somebody who was there says a day was.
        days_said = named_days(self.conn, agreed, {s["start"].date() for s in sets})
        groups = occasions(sets)
        albums, givers = self._albums(root, who)
        feasts = events(groups, albums)
        chapters = [p for p in parts if p[1] == "chapter"] or [p for p in parts if p[0] == root]
        chapter_of = lambda ms: next((p for p in chapters if in_part[p[0]] & ms), next(p for p in parts if p[0] == root))
        rows, cards, choices = [], {}, []
        scans = bool(((next(p for p in parts if p[0] == root)[4] or {}).get("near") or {}).get("scans"))
        # From their own knowledge graphs, for those who keep one: towns they had been to before this trip.
        back = graph.visits(pipe, owners, members, min(s["start"] for s in sets), {t for s in sets for t in s["context"].get("towns", [])})
        for n, o in enumerate(groups):
            ms = {s["id"] for s in o}
            part = chapter_of(ms)
            photos, tiles = [a for s in o for a in s["photos"]], self._tiles(o)
            card = self._card(o, photos, tiles, on, texts, shots, who, owners, level, own, names, birthdays, scans)
            near = [] if scans else [(label, groups[k]) for label, k in (("before", n - 1), ("after", n + 1)) if 0 <= k < len(groups)]
            card["measured"].append(self._where_in(parts, part, root, o, groups, facts))
            again = {t: v for t, v in back.items() if level in ("name", "coordinates") and any(t in s["context"].get("towns", []) for s in o)}
            card["matched"] += [f"{t.split(', ')[0]}: photos show {n} earlier visit{'s' if n > 1 else ''}, the last in {last}" for t, (n, last, *_) in again.items()]
            card["hints"] += [f"the occasion {label} this one: {g[0]['day']}, {self._gist(g, own)}" for label, g in near]
            mine = next((e for e in feasts if n in e["parts"]), {"names": (), "parts": []})
            named = sorted({s["start"].date() for s in o} & days_said.keys())
            card["confirmed"] += [self._called(x) for x in sorted(mine["names"])] + [_day_was(d, days_said[d][0], who, self) for d in named]
            rest = [groups[k] for k in mine["parts"] if k != n and not scans]
            if rest:
                card["matched"].append("one celebration with: " + "; ".join(f"{_clock(min(s['start'] for s in g), max(s['end'] for s in g))}, {self._gist(g, own, bool(mine['names']))}" for g in rest))
            told = self._nearest_place(o, groups) if not scans and not any(s["towns"] for g in (o, *(g for _, g in near)) for s in g) else []
            card["hints"] += [f"where this was is not known; the nearest place that is, {g[0]['day']}: {next(t for s in g for t in s['towns'])}" for g in told]
            card["true"] = sorted({s["state"] for g in (o, *(g for _, g in near), *told) for s in g if s["state"] and s["towns"]})  # not told, so not sent
            cid = self._id(root, "occasion", sorted(ms))
            sha = o[0]["sha"] if len(o) == 1 else self._draw(cid, tiles)
            basis = ms | {s["id"] for g in [*(g for _, g in near), *told, *rest] for s in g} | {m for _, _, old, _ in again.values() for m in old}
            rows.append({"basis": basis, "id": cid, "part": part[0], "kind": "occasion", "position": n, "moments": sorted(ms), "photos": tiles,
                         "owners": sorted({s["owner"] for s in sets if s["id"] in basis}.union(*(whose for *_, whose in again.values()), *(s["givers"] for s in sets if s["id"] in basis), {days_said[d][1] for d in named}, givers if mine["names"] else ())), "on": [], "card": card, "sha": sha, "names": names})
            cards[cid] = card
            day = o[0]["start"].date()
            for s in o:
                lib = self.pipe.library(s["owner"], vectors=False) if s["best"].keys() - kept else None
                votes = Counter()
                seen = set(s["tiles"])
                for a, v in s["best"].items():
                    # A vote for a RAW file is one for the finished picture of the same shot. One for another frame counts for the frame in
                    # the album only if that was on the sheet too: a key picture is sent, so somebody must have looked at it.
                    same = [*lib.finished().get(str(a), ()), *(x for x in (lib.behind.get(str(a)),) if x and UUID(x) in seen)] if lib and a not in kept else ()
                    votes[next((UUID(x) for x in same if x and UUID(x) in kept), a)] += v
                choices += [(a, v, cid, day) for a, v in votes.items() if a in kept and a not in self.prints]
        by_cid = {r["id"]: r for r in rows}
        # Immich can know a photo of which the file is gone: another one is chosen then.
        files = {x: q and map_path(q, self.settings.path_map) for ids in [list({x[0] for x in choices})] if ids for x, q in zip(ids, self.db.previews(ids))}
        choices = [x for x in choices if files.get(x[0]) and Path(files[x[0]]).is_file()]
        # Key pictures: a few for each chapter, and a few for each big day, which are often the same.
        picked: dict = {}
        for tid, kind, *_ in parts:
            if tid == root and len(chapters) > 0 and chapters[0][0] != root:
                continue
            mine = [x for x in choices if set(by_cid[x[2]]["moments"]) & in_part[tid]]
            most = PER_DAY if kind == "day" else min(MOST, max(FEWEST, len({x[2] for x in mine}) // 3))
            for a in key_pictures(mine, most):
                picked.setdefault(a, next(x[2] for x in mine if x[0] == a))
        # Every one is written by the dearest model, so there is a limit for the whole trip. What is written already stays.
        had = {a for a, in c.execute("SELECT c.photos[1] FROM almanac.caption c WHERE c.trip_id=%s AND c.kind='photo' AND EXISTS (SELECT 1 FROM almanac.caption_text t WHERE t.caption_id = c.id)", (root,))}
        all_ = {a: next(x[1:] for x in choices if x[0] == a) for a in picked}
        s = special(c, root)
        n = keys(s, self.settings)[0]
        best = key_pictures([(a, *x) for a, x in all_.items()], n)
        if s["wish"] and len(best) < n:  # a person wants more than the parts would have
            best = key_pictures(choices, n)
            picked = {a: next(x[2] for x in choices if x[0] == a) for a in best} | picked
        final = {*(a for a in picked if a in had and s["wish"] is None), *best}
        for a in picked:
            if a not in final:
                continue
            cid = picked[a]
            base = by_cid[cid]
            pid = self._id(root, "photo", [str(a)])
            card = self._photo_card(base["card"], a, on, texts, shots, who, level)
            rows.append({**base, "id": pid, "kind": "photo", "photos": [a], "on": [cid], "card": card, "sha": self._draw(pid, [a], one=True)})  # it rests on all its occasion does
        occ = [r for r in rows if r["kind"] == "occasion"]
        for k, (tid, kind, first, last, saved, title, typed) in enumerate(parts):
            inside = [r for r in occ if set(r["moments"]) & in_part[tid]]
            if not inside:
                continue
            # What somebody typed about a trip of their own stays theirs. Any of the others may have written a title, or a part of it: typed_by
            # only knows who saved it last. So it is sent with everybody's yes.
            tell = typed and not private and set(members) <= set(agreed)
            card = self._album_card(kind, first, last, saved, inside, who, title if tell else None, sets, in_part[tid], own, tid == root and len(parts) > 1)
            here = [(e, [groups[k] for k in e["parts"] if {s["id"] for s in groups[k]} & in_part[tid]]) for e in feasts]
            called = sorted({x for e, g in here if g for x in e["names"]})
            card["confirmed"] += [f"the family's own albums from these days are called: {'; '.join(called)}. Where such a name says what it was about, that is the heart of it"] if called else []
            card["confirmed"] += [_day_was(d, t, who, self) for d, (t, _) in sorted(days_said.items()) if first <= d <= last]
            if kind == "day" and (heart := self._heart(here, own)):
                card["matched"].append(heart)
            rows.append({"basis": {m for r in inside for m in r["basis"]}, "id": self._id(root, "album", [tid]), "part": tid, "kind": "album", "position": k, "photos": [], "card": card, "sha": None, "names": names,
                         "moments": sorted({m for r in inside for m in r["moments"]}), "owners": sorted({o for r in inside for o in r["owners"]} | (set(members) if tell else set()) | {by for d, (_, by) in days_said.items() if first <= d <= last} | (givers if called else set())), "on": [r["id"] for r in inside]})
        self._save(root, rows, {m: sha for _, _, old, _ in back.values() for m, sha in old.items()} | {s["id"]: s["sha"] for s in sets}, level)
        return dict(Counter(r["kind"] for r in rows))

    def _albums(self, root, who) -> tuple[list[tuple[str, set, list]], set]:
        """([(name, photos, when and where)], who made them) of the albums that name something of this trip: those all of them can see, and those one of them linked to it. The best source there is for
        what an occasion was: somebody who was there wrote it. Only from people who agreed, and never one that Almanac made."""
        # Counted over everything of this trip, also what no model has looked at yet.
        day, words = linked.days(self.conn, root), linked.said(self.conn, root)
        out, givers = [], set()
        for album, name, ids in self.pipe.named_albums(self.members, {a for a, yes in words.items() if yes}):
            by = self.db.album_owner(album)
            if words.get(album) is False or not by or not self.pipe.cloud_allowed(by) or not name.strip():
                continue
            ids = {UUID(x) for x in ids}
            if mine := ids & day.keys() if words.get(album) else linked.about(day, ids):
                taken = [{"start": a.astimezone(timezone.utc), "end": b.astimezone(timezone.utc), "spot": spot and tuple(spot)} for a, b, spot in self.conn.execute(
                    "SELECT m.starts_at, m.ends_at, m.context->'spot' FROM almanac.moment m WHERE EXISTS (SELECT 1 FROM almanac.moment_asset a WHERE a.moment_id = m.id AND a.asset_id = ANY(%s))", (list(mine),))]
                out.append((self._said(" ".join(name.split())[:80], who), mine, taken))
                givers.add(by)
        return out, givers

    @staticmethod
    def _called(name: str) -> str:
        return f'the family\'s own album with pictures of this is called "{name}". Where that says what the occasion was, it is right, whatever a small model called it'

    def _heart(self, here, own) -> str | None:
        """What a big day was about: the celebration, before anything else that also happened."""
        named, feast = max(((bool(e["names"]), g) for e, g in here if g and any(k.startswith(FEAST) for s in g[0] for k in s["labels"].get("activity", {}).get("yes", []))), key=lambda x: sum(len(s["photos"]) for o in x[1] for s in o), default=(False, None))
        if not feast:
            return None
        return "the heart of this day: " + "; ".join(f"{_clock(min(s['start'] for s in o), max(s['end'] for s in o))}, {self._gist(o, own, named)}" for o in feast) + ". The very first sentence is about it, and so is most of the text. What came before it that day is left out, or gets half a sentence near the end; here that goes above the order of time"

    def _told(self, sets, agreed) -> None:
        """Keep only the tags that may go on each set and be sent, and note who added them: a text with their word needs their yes too."""
        base, theirs = taxonomy.vocabulary(), {m: taxonomy.vocabulary(self.pipe.own([m])[0]) for m in agreed}
        may = {o: taxonomy.vocabulary(self.pipe.words(o)) for o in {s["owner"] for s in sets}}
        for s in sets:
            s["givers"] = set()
            for f, grades in s["labels"].items():
                for grade, keys in grades.items():
                    grades[grade] = [k for k in keys if k in base.get(f, ()) or k in may[s["owner"]].get(f, ()) and any(k in v.get(f, ()) for v in theirs.values())]
                    s["givers"] |= {m for k in grades[grade] if k not in base.get(f, ()) for m, v in theirs.items() if k in v.get(f, ())}

    def _said(self, text, who) -> str:
        """What somebody typed or a model read, with names as they stand only when names and signs are both approved.
        Else the people here are P1, P2, which become first names where those are approved, and any other known name is a dash."""
        return text if self.names and self.signs else context.coded(text, who, self.known)

    # --- the parts of a card ----------------------------------------------------------------------------------

    def _sets(self, moments, hobbies, level) -> list[dict]:
        """Sets a person allowed, with labels. One that was not allowed is not described from anything at all."""
        out, untold = [], detect.untold(self.conn, moments)
        said = detect.current_all(self.conn, moments)
        for mid, owner, start, end, ctx, sha, tiles, photos in self.conn.execute(
                "SELECT m.id, m.owner_id, m.starts_at, m.ends_at, m.context, m.sheet_sha, m.tiles, array_agg(a.asset_id ORDER BY a.position) FROM almanac.moment m "
                "JOIN almanac.moment_asset a ON a.moment_id = m.id AND a.left_out IS NULL WHERE m.id = ANY(%s) AND m.upload='allowed' AND m.allowed_sha = m.sheet_sha "
                "GROUP BY m.id ORDER BY m.starts_at", (sorted(moments),)).fetchall():
            if mid in untold:
                continue
            answers = said.get(mid, {})
            if owner not in self.members:  # from a shared album: only what was shared, and only if nothing else is on the sheet
                photos = [a for a in photos if a in self.kept]
                if not photos or not set(tiles or photos) <= self.kept:
                    continue
            tiles = tiles or _even(photos)  # as on the sheet that was looked at
            saw = dict(self.conn.execute("SELECT source, tiles FROM almanac.answer WHERE moment_id=%s", (mid,)).fetchall())
            best = Counter()
            for who, a in answers.items():  # tile numbers count on the sheet that model saw
                sheet = saw.get(who) or _even(photos)
                best.update(sheet[t] for t in detect.best({who: a}) if 0 <= t < len(sheet))
            for a, in self.conn.execute("SELECT asset_id FROM almanac.photo_mark WHERE said->>'keep' = 'best' AND asset_id = ANY(%s) AND said_by = ANY(%s) GROUP BY 1", (tiles, [owner, *self.members])).fetchall():
                best[a] += 4  # more than all models together: a person called it one of the best
            start, end = start.astimezone(timezone.utc), end.astimezone(timezone.utc)  # local time at the place, stored as if it were UTC
            out.append({"id": mid, "owner": owner, "start": start, "end": end,
                        "day": f"{start:%A} {_part_of_day(start.hour)}",
                        "context": ctx, "towns": _towns(ctx, level), "sha": sha, "photos": photos, "tiles": tiles, "best": dict(best),
                        "labels": detect.labels(answers, hobbies), "typed": "person" in answers, "seen": detect.seen(answers)})
        return out

    def _measure(self, sets, shots, level, words=frozenset()) -> None:
        """Place, time in UTC and height of each set; a place is borrowed from the set nearest in time, within half a day."""
        paths = {a: map_path(s["path"], self.settings.path_map) for a, s in shots.items() if s["lat"] is not None}
        high = context.heights([p for p in paths.values() if p])
        known = [((shots[a]["lat"], shots[a]["lon"]), high[p]) for a, p in paths.items() if p in high]
        for s in sets:
            mine = [shots[a] for a in s["photos"] if a in shots]
            at = [(x["lat"], x["lon"]) for x in mine if x["lat"] is not None]
            s["spot"] = tuple(np.median(np.array(at, float), axis=0)) if at else None
            s["state"] = next((x for x, _ in Counter(x["state"] for x in mine if x["state"]).most_common(1)), None)
            utc = sorted(x["utc"] for x in mine)
            s["utc"] = (utc[0], utc[-1]) if utc else None
        placed = [s for s in sets if s["spot"]]
        for s in sets:
            near = min(placed, key=lambda p: abs(p["start"] - s["start"]), default=None)
            s["area"] = s["spot"] or (near["spot"] if near and abs(near["start"] - s["start"]) < timedelta(hours=12) else None)
            # Never for a spot somebody is at often, such as a home: those have no spot in their context.
            s["near"] = self.villages.near(*s["spot"]) if self.villages and s["spot"] and s["context"].get("spot") and level in ("name", "coordinates") else []
            s["village"] = None
            if port := _airport(s, level):
                s["village"] = ", ".join([port, *(s["towns"][0].split(", ")[1:] if s["towns"] else [])])
            elif s["state"] in describe.CITIES and s["towns"] and level in ("name", "coordinates"):  # a quarter of a large city
                s["village"] = f"{s['state']}, {s['towns'][0].split(', ')[-1]}"
            elif s["near"] and s["towns"]:
                town, _, land = s["towns"][0].partition(", ")
                away = self.villages.distance(town, *s["spot"]) or 0
                if word := self.villages.called(words, *s["spot"]):
                    s["village"] = f"{word}, {land}"
                elif away > TOWN_KM:
                    s["village"] = f"countryside about {away:.0f} km from {town}, {land}"
            s["height"] = context.height_near(s["area"], known) if s["area"] else None
        if self.area:
            self.area.fetch([(*s["utc"], *s["area"]) for s in sets if s["area"] and s["utc"]])

    def _tiles(self, o) -> list:
        """The pictures on the sheet, all from sheets a person has seen."""
        if len(o) == 1:
            return o[0]["tiles"]
        share, order = TILES // len(o), {a: k for k, a in enumerate(a for s in o for a in s["photos"])}
        chosen = []
        for s in o:
            top = sorted(s["tiles"], key=lambda a: -s["best"].get(a, 0))[:3]
            chosen += top + _even([a for a in s["tiles"] if a not in top], max(0, share - len(top)))
        return sorted(dict.fromkeys(chosen), key=order.get)

    def _card(self, o, photos, tiles, on, texts, shots, who, owners, level, own, names, birthdays, scans=False) -> dict:
        """scans: old photographs under a date that somebody guessed. What follows from a day or an hour is not known then."""
        s, first, last = o[0], min(x["start"] for x in o), max(x["end"] for x in o)
        measured, confirmed, matched, hints = [_about(first) if scans else _clock(first, last)], [], [], []
        utc = [] if scans else [t for x in o if x["utc"] for t in x["utc"]]
        placed = next((x for x in o if x["area"]), None)
        if placed and utc and level != "off":
            measured.append(context.daylight(min(utc), max(utc), *placed["area"]))
        mine = [] if scans else sorted((shots[a] for a in photos if a in shots), key=lambda x: x["utc"])
        if light := context.light([(x["iso"], x["f"], context.seconds(x["shutter"])) for x in mine]):
            measured.append(light)
        when = np.array([x["utc"].timestamp() for x in mine])
        spots = np.array([(np.nan, np.nan) if x["lat"] is None else (x["lat"], x["lon"]) for x in mine], float).reshape(-1, 2)
        if level != "off" and (moved := context.movement(when, spots)):
            measured.append(moved)
        if placed and placed["height"] is not None and placed["height"] >= 500 and level in ("name", "coordinates"):
            measured.append(f"about {round(placed['height'], -1):.0f} m above the sea")
        by = Counter(who[context.first(owners[x["owner"]])] for x in o if x["owner"] in owners for _ in x["photos"])
        measured.append(f"{len(photos)} photos" + (f", taken by {' and '.join(by)}" if by else ""))
        if old := sum(a in self.prints for a in photos):
            measured.append(f"{old} of them are photos of old printed photographs, copied that day: what is on the prints happened long before, somewhere else")
        if whose := [n for u, n in owners.items() if u in self.members]:
            measured.append("the album belongs to " + " and ".join(who[context.first(n)] for n in whose))
        towns = list(dict.fromkeys(t for x in o for t in x["towns"]))
        near = placed["near"] if placed else []
        if placed and placed["village"]:
            if towns and towns[0].split(",")[0] not in placed["village"] and not _airport(placed, level) and "countryside" not in placed["village"]:
                hints.append(f"the nearest town or quarter on the map: {towns[0].split(',')[0]}")
            towns = [placed["village"]]
        if towns:
            matched.append("place: " + "; ".join(towns))
        if near:
            hints.append("nearest quarter or hamlet on the map: " + "; ".join(n for n, _ in near))
        for x in o[:1]:
            matched += [t for t in places.text(x["context"], "name" if level == "coordinates" else level).split("\n") if t.strip()]
        if placed and utc and level != "off" and self.area and (sky := self.area.line(min(utc), max(utc), *placed["area"], placed["height"])):
            matched.append(f"weather in the wider area, may differ on the spot: {sky}")
        seen = Counter(context.first(n) for a in photos for n in sorted({n for n, _ in on[a] if n}))
        if seen:
            matched.append("people recognised: " + ", ".join(f"{who[n]} in {k}" for n, k in seen.most_common()) + f" of {len(photos)} pictures")
            said = [f"tile {k + 1}: {where}" for k, a in enumerate(tiles) if (where := context.positions(on[a], who)) and any(n for n, _ in on[a])]
            matched.append("where they are, " + "; ".join(said)) if said else None
        elif any(on[a] for a in photos):
            matched.append("there are people, none of them recognised")
        for x in o:
            (confirmed if x["typed"] else matched).extend(self._labels(x["labels"], own, "yes"))
            hints += self._labels(x["labels"], own, "maybe", ("activity",))
            if both := detect.agreed(x["seen"]):
                matched.append(f"at least two of {len(x['seen'])} small models saw: {self._said(', '.join(both), who)}")
            hints += [f"one small model's words, details may be wrong: {self._said(t, who)}" for t in x["seen"]]
        if words := context.signs([t for a in tiles for t in context.unsecret(texts.get(a, ()))], self.known, self.signs and self.names):
            matched.append("readable in the pictures: " + "; ".join(words))
        country = next((t.split(", ")[-1] for x in o for t in x["context"].get("towns", [])), None) if level != "off" else None
        if self.pipe.region and country:
            said = [t for x in o for t in x["seen"]] + [str(t) for t in confirmed]
            matched += [f"what {name} is, in general: {what}" for _, name, what in self.pipe.region.named(country, said)]
            matched += [] if scans else self._kept_near(country, first.date())
            hints += [] if scans else [f"in the calendar of {country}: {t}; whether it was celebrated is not known" for t in self.pipe.region.festivals(country, first.date())]
        hints += [f"it is the birthday of {who[n]}" for n, month, day in sorted(birthdays) if not scans and n in seen and (month, day) == (first.month, first.day)]
        if level != "off" and not scans:
            matched += [f"the day is {n}, and the local tagger, which knows no dates, sees it in the photos" for n in dict.fromkeys(d["name"] for x in o for d in x["context"].get("days", []) if d["likely"])]
        if not country and not scans and (first.month, first.day) in HOLIDAYS:
            hints.append(HOLIDAYS[first.month, first.day])
        town = towns[0].split(",")[0] if towns else ""
        return {"measured": measured, "confirmed": list(dict.fromkeys(confirmed)), "matched": list(dict.fromkeys(matched)), "hints": list(dict.fromkeys(hints)),
                "plain": ", ".join(x for x in ((town, f"about {first.year}") if scans else (town, f"{first.day} {first:%B}", _part_of_day(first.hour))) if x)}

    def _kept_near(self, country, day) -> list[str]:
        """A festival a day or two away, when the photos of this day show at least two of its signs: families keep it when they are together."""
        for name, ago, known in region.around(self.pipe.region.code(country), day):
            if len(found := region.signs(known, self.seen_on.get(day, ()))) >= 2:
                return [f"{name} was {abs(ago)} day{'s' if abs(ago) > 1 else ''} {'before' if ago > 0 else 'after'}, and the photos of this day show {' and '.join(found[:3])}: most likely this is the day they kept {name}"]
        return []

    def _labels(self, labels, own, grade, facets=("activity", *FACETS)) -> list[str]:
        # a tag nobody here added, or that is no longer there, is left out: its key alone could tell something
        out, every, told = [], taxonomy.facets(own, for_provider=True), taxonomy.names(own)
        for f in facets:
            keys = [k for k in labels.get(f, {}).get(grade, []) if k not in ("other/other", "other", "none") and k in (told if f == "activity" else every.get(f, {"options": {}})["options"])]
            text = [describe.short(k, own) if f == "activity" else every[f]["options"][k].split(" | ")[0] for k in keys]
            if text:
                out.append(f"{f}{'' if grade == 'yes' else ', seen by one model only'}: {', '.join(text)}")
        return out

    @staticmethod
    def _nearest_place(o, groups) -> list:
        """The occasion nearest in time of which the place is known, within two days: the most there is to go by for one without."""
        away = lambda g: abs(g[0]["start"] - o[0]["start"])
        known = [g for g in groups if any(s["towns"] for s in g) and away(g) <= timedelta(days=2)]
        return [min(known, key=away)] if known else []

    def _gist(self, o, own, named=False) -> str:
        """named: their own album says what was celebrated, so what a small model took it for is not repeated."""
        towns = [t.split(",")[0] for s in o for t in s["towns"]][:1]
        told = taxonomy.names(own)
        acts = [describe.short(k, own) for s in o for k in s["labels"].get("activity", {}).get("yes", []) if k != "other/other" and k in told and not (named and k.startswith("celebration/"))][:2]
        return ", ".join(dict.fromkeys(acts + towns)) or "nothing known"

    def _where_in(self, parts, part, root, o, groups, facts) -> str:
        day, first, last = o[0]["start"].date(), part[2], part[3]
        same = [g for g in groups if g[0]["start"].date() == day]
        n = (last - first).days + 1
        whole = next((p[4] for p in parts if p[0] == root), None) if parts else None
        if unknown := _nowhere(whole):
            return f"of {unknown}" + (f"; day {(day - first).days + 1} of {n}" if n > 1 and not whole["near"].get("scans") else "")
        said = f"day {(day - first).days + 1} of {n} of " + ("the trip" if part[0] == root else "this part of a longer journey") if n > 1 else "a day at home or near it, not a trip" if parts and next((p[4] for p in parts if p[0] == root), {}).get("near") else "a trip of one day"
        return said + (f", occasion {same.index(o) + 1} of {len(same)} that day" if len(same) > 1 else "")

    def _photo_card(self, base, a, on, texts, shots, who, level) -> dict:
        """The facts of the occasion, but only the people and words in this picture."""
        x = shots.get(a)
        keep = lambda t: not t.startswith(("people recognised", "where they are", "readable in", "there are people", "at least two of"))
        matched, measured = [t for t in base["matched"] if keep(t)], [t for t in base["measured"] if not t.startswith("measured light") and " photos" not in t]  # who took it stays out: it is one picture
        here = context.positions(on[a], who)
        matched.append(f"in this picture: {here}" if here else "no face was found in this picture")
        if words := context.signs(context.unsecret(texts.get(a, ())), self.known, self.signs and self.names):
            matched.append("readable in the picture: " + "; ".join(words))
        if x and not any(t.startswith("old photographs") for t in measured) and (light := context.light([(x["iso"], x["f"], context.seconds(x["shutter"]))])):
            measured.append(light)
        return {**base, "measured": measured, "matched": matched, "hints": []}

    def _album_card(self, kind, first, last, saved, inside, who, title, sets, moments, own, whole) -> dict:
        days = (last - first).days + 1
        said = {"journey": "a journey in several parts", "chapter": "one part of a longer journey", "day": "one big day of a longer journey"}.get(kind, "a day at home or near it, not a trip" if saved.get("near") else "a trip")
        said = _nowhere(saved) or said
        measured = [f"{said}, from about {first.year}"] if (saved.get("near") or {}).get("scans") else [f"{said}, {days} day{'s' if days > 1 else ''}, in {first:%B}" + (f" and {last:%B}" if last.month != first.month else "")]
        mine = [s for s in sets if s["id"] in moments]
        if any(a in self.prints for s in mine for a in s["photos"]):
            measured.append("somebody also copied old printed photographs: worth a sentence at most, never the title")
        weight = Counter()
        call = lambda s: s["village"] or (s["towns"][0] if s["towns"] else None)
        for s in mine:
            if call(s):
                weight[call(s)] += len(s["photos"])
        stay = [t for t, _ in weight.most_common(10)]
        order = list(dict.fromkeys(call(s) for s in mine if call(s) in stay))
        matched = ["places in order: " + "; ".join(order)] if order else []
        lands = Counter(t.split(", ")[-1] for s in mine for t in s["towns"][:1])
        if lands:
            matched.insert(0, "country: " + ", ".join(f"{x} ({n} of {len(mine)} occasions)" for x, n in lands.most_common(3)))
        people = [who[context.first(n)] for n in saved.get("people", []) if context.first(n) in who]
        users = sorted({p for r in inside for x in r["card"]["measured"] if ", taken by " in x for p in x.split(", taken by ")[1].split(" and ")})
        if users:
            measured.append(f"the album belongs to {' and '.join(users)}, who took the photos")
        if people:
            matched.append("with them on several days: " + ", ".join(people))
        acts = Counter(describe.short(k, own) for s in mine if sum(a in self.prints for a in s["photos"]) * 2 < len(s["photos"]) for k in s["labels"].get("activity", {}).get("yes", []) if k != "other/other")
        if acts:
            matched.append("seen most often: " + ", ".join(f"{a} ({n})" for a, n in acts.most_common(8)))
        if title:  # names in it stay here, like all others
            title = self._said(title, who)
        confirmed = [f"they call it: {title}"] if title else []
        return {"measured": measured, "confirmed": confirmed, "matched": matched, "hints": [], "true": sorted({s["state"] for s in mine if s["state"] and s["towns"]}), "whole": whole, "plain": ""}

    # --- pictures and storage -----------------------------------------------------------------------------------

    def _id(self, *parts) -> str:
        return hashlib.sha256(repr(parts).encode()).hexdigest()[:16]

    def _draw(self, cid, photos, one=False) -> str | None:
        """The very picture a writer gets."""
        if not one:
            return self.pipe._draw([(f"cap-{cid}", self.db.thumbnails(photos), 4)]).get(f"cap-{cid}")
        path = map_path(self.db.previews(photos)[0] or "", self.settings.path_map)
        if not path:
            return None
        try:
            data = jpeg(path, 512)
        except OSError:  # gone or broken: no picture, so no caption
            return None
        return keep(self.pipe.sheets, f"cap-{cid}", data)

    def _save(self, root, rows, sheets, level) -> None:
        with self.conn.transaction():
            was = {r[0]: r[1:] for r in self.conn.execute("SELECT id, card, sha, sheets FROM almanac.caption WHERE trip_id=%s ORDER BY id FOR UPDATE", (root,))}  # no text is added meanwhile
            rows = [r for r in rows if r["kind"] == "album" or r["sha"]]  # without a picture there is no caption, nor an old text of it
            kept, dropped = {r["id"] for r in rows}, set()
            gone = [i for i in was if i not in kept]
            self.conn.execute("DELETE FROM almanac.caption WHERE id = ANY(%s)", (gone,))
            new = []
            for r in sorted(rows, key=lambda r: bool(r["on"])):  # what others build on comes first
                on = [i for i in r["on"] if i in kept]
                card, basis = r["card"], {m: sheets[m] for m in sorted(r["basis"])}
                # A text stays only while its card, its picture, every set it was written from and the texts it builds on are the same.
                old_card, old_sha, old_sheets = was.get(r["id"], (card, r["sha"], {}))
                if _facts(old_card) != _facts(card) or old_sha != r["sha"] or any(basis.get(m) != sha for m, sha in old_sheets.items()) or not dropped.isdisjoint(r["on"]) or len(on) < len(r["on"]):
                    if self.conn.execute("DELETE FROM almanac.caption_text WHERE caption_id=%s", (r["id"],)).rowcount:
                        dropped.add(r["id"])
                new.append((r["id"], root, r["part"], r["kind"], r["position"], r["moments"], r["photos"], r["owners"], on, Jsonb(card), Jsonb(r["names"]), r["sha"], Jsonb(basis), level, self.names, self.signs))
            says = "part_id position moments photos owners builds_on card people sha sheets level names signs".split()
            with self.conn.cursor() as cur:  # only what is different is written
                cur.executemany("INSERT INTO almanac.caption AS c (id, trip_id, part_id, kind, position, moments, photos, owners, builds_on, card, people, sha, sheets, level, names, signs) "
                                "VALUES (%s,%s,%s,%s,%s,%s,%s::uuid[],%s::uuid[],%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (id) DO UPDATE SET "
                                + ", ".join(f"{x}=excluded.{x}" for x in says) + ", stopped=NULL WHERE c.stopped IS NOT NULL OR "
                                f"({', '.join('c.' + x for x in says)}) IS DISTINCT FROM ({', '.join('excluded.' + x for x in says)})", new)

    def ask(self, root: str, voice: str, prompt: str, sample: dict[str, int] | None = None, kinds=ALL) -> int:
        """Queue the writing in one voice, and note when. sample: how many of each kind, spread over the trip; then albums are built on what is written already."""
        queue, sent = Queue(self.conn, self.pipe.work, self.pipe.payer), 0
        for kind, i, model in self.missing(root, voice, prompt, sample, kinds):
            sent += queue.enqueue("caption", f"{i}:{model}:{voice}", {"caption": i, "model": model, "voice": voice, "prompt": prompt, "sample": bool(sample)}, again=True)
        if sent and not sample and self.settings.judge:
            queue.enqueue("weigh", root, {"trip": root, "voice": voice}, again=True)
        if not sample:
            self.conn.execute("UPDATE almanac.trip SET wrote_at=now(), wrote_open=COALESCE(open_until >= current_date, false) WHERE id=%s", (root,))
        return sent

    def check(self, root: str, voice: str, prompt: str) -> int:
        """Queue a look by the judge at what is written in this voice and was never looked at."""
        queue, sent = Queue(self.conn, None, self.pipe.payer), 0
        for i, variant, kind, version in self.conn.execute("SELECT c.id, t.variant, c.kind, t.prompt FROM almanac.caption c JOIN almanac.caption_text t ON t.caption_id = c.id "
                                                           "WHERE c.trip_id=%s AND t.voice=%s AND t.judged IS NULL ORDER BY c.kind <> 'occasion', c.position", (root, voice)).fetchall() if self.settings.judge else ():
            if version == captions.version(kind, prompt):
                sent += queue.enqueue("caption", f"check:{i}:{variant}", {"caption": i, "model": variant.split(":")[0], "voice": voice, "prompt": prompt, "sample": False, "check": True}, again=True)
        if self.settings.judge:
            queue.enqueue("weigh", root, {"trip": root, "voice": voice}, again=True)
        return sent

    def missing(self, root: str, voice: str, prompt: str, sample: dict[str, int] | None = None, kinds=ALL) -> list[tuple[str, str, str]]:
        return self.all_missing([root], voice, prompt, sample, kinds)[root]

    def all_missing(self, roots: list[str], voice: str, prompt: str, sample: dict[str, int] | None = None, kinds=ALL) -> dict[str, list[tuple[str, str, str]]]:
        """{trip: [(kind, caption, model)]} still to be written in this voice, with these very words. The dear writers are for special trips only."""
        special_, there = specials(self.conn, roots), defaultdict(list)
        for root, kind, i in self.conn.execute("SELECT trip_id, kind, id FROM almanac.caption WHERE trip_id = ANY(%s) ORDER BY position, id", (list(roots),)):
            there[root, kind].append(i)
        have = {tuple(r) for r in self.conn.execute("SELECT t.caption_id, t.variant, t.prompt FROM almanac.caption_text t JOIN almanac.caption c ON c.id = t.caption_id "
                                                    "WHERE c.trip_id = ANY(%s) AND right(t.variant, length(%s) + 1) = ':' || %s AND t.names <= c.names AND t.signs <= c.signs", (list(roots), voice, voice))}
        return {root: self._missing(there, root, keys(special_[root], self.settings)[2], have, voice, prompt, sample, kinds) for root in roots}

    def _missing(self, there, root, big: bool, have, voice, prompt, sample, kinds) -> list[tuple[str, str, str]]:
        out = []
        for kind in kinds:
            if not self.settings.writers.get(kind):
                continue
            model = self.settings.writers[kind if big else "occasion"][0] if self.settings.writers.get("occasion") else self.settings.writers[kind][0]
            ids = there[root, kind]
            if sample is not None:
                ids = _even(ids, sample.get(kind, 0)) if sample.get(kind) else []
            wanted = f"{model}:{voice}", captions.version(kind, prompt)
            out += [(kind, i, model) for i in ids if (i, *wanted) not in have]
        return out


HOLIDAYS = {(12, 24): "Christmas Eve", (12, 25): "Christmas Day", (12, 31): "New Year's Eve", (1, 1): "New Year's Day"}  # for photos of which the country is not known


def _towns(ctx, level) -> list[str]:
    """Towns, only countries, or nothing: as much as these people let a model know. Every place name on a card comes from here
    or from places.text."""
    towns = [places.spelled(t) for t in ctx["towns"]]
    return [] if level == "off" else towns if level in ("name", "coordinates") else sorted({t.split(", ")[-1] for t in towns})


def _airport(s, level) -> str | None:
    """At an airport the airport is the place, not the village beside it. Only when a model saw a terminal: many towns have one nearby."""
    seen = {k for f in ("scene", "activity") for grade in ("yes", "maybe") for k in s.get("labels", {}).get(f, {}).get(grade, [])}
    if level not in ("name", "coordinates") or not any(k == "transit" or k.endswith("/flight") for k in seen):
        return None
    return next((p["name"] for p in s["context"].get("places", []) if p["kind"] in ("airport", "large airport") and p["name"]), None)


def _even(items, n=TILES):
    from almanac.moments.segment import even
    return even(items, n) if n > 1 else list(items[:n])


def shown(pipe, trips: list[str], members, profiles, known: set[str] | None = None) -> dict[str, dict]:
    """{trip: {title, description, flags}} written for these albums, with names, and what the check would like a person to look at. Only while the go-ahead
    for its sets holds and every member can still open every photo behind it. A text somebody picked comes first, then their chosen voice."""
    # known: the first names a reader may see, when they were not on the trip.
    voice = next((p.voice for p in profiles if p.voice), pipe.settings.voice)
    rows = pipe.conn.execute(
        "SELECT DISTINCT ON (c.part_id) c.part_id, t.answer, t.problems, c.people, c.sheets, c.moments FROM almanac.caption c JOIN almanac.caption_text t ON t.caption_id = c.id WHERE c.part_id = ANY(%s) AND c.kind='album' "
        "AND NOT 'empty' = ANY(t.problems) AND t.verdict IS DISTINCT FROM 'wrong' ORDER BY c.part_id, t.better DESC NULLS LAST, (t.voice = %s) DESC, t.created_at", (list(trips), voice)).fetchall()
    every = sorted({m for r in rows for m in r[4]})
    can = set(every)
    for m in set(members) if every else ():
        can &= pipe.viewable(m, every)
    return {tid: {"title": captions.named(answer["title"], people), "description": captions.named(answer["text"], people), "flags": bad}
            for (tid, answer, bad, people, sheets, moments), stands in zip(rows, captions.standing(pipe.conn, [r[4] for r in rows]))
            if stands and set(moments) <= set(sheets) <= can and (known is None or all(n.split()[0].casefold() in known for n in people.values() if n.strip()))}
