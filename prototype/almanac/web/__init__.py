"""The page, for everybody who was let in: library check, setup, quick look before anything is sent, and trips to approve.

The JSON here is what the later web app will speak. This process holds no provider or Immich keys: it only writes
decisions to the almanac schema, and almanac.worker acts on them.
"""
from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import re
import secrets
import subprocess
import threading
import time
from dataclasses import replace
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit
from uuid import UUID

import psycopg

from almanac import captions, choose, compose, costs, credits, graph, guests, instance, known, late, left, lend, linked, live, people, person, profile, readers, tagged, tags, taxonomy, vault, where, work, worth
from almanac.jobs import Queue
from almanac.ledger import Ledger
from almanac.pipeline import Pipeline
from almanac.publish import scores
from almanac.quality import DIMENSIONS, FEELING, KINDS, QUESTIONS, SCALE, ask, score
from almanac.sheets import cut_out
from almanac.source.paths import map_path
from almanac.web.access import DAYS, Access, NoAccess
from almanac.web.admin import Admin
from almanac.web.tiles import Tiles

VERSION = 1
LISTED = 30  # seconds


class Site:
    """What one person may see and do. Every answer is limited to the groups they belong to."""

    def __init__(self, pipe: Pipeline, user: UUID, build: list[str] | None = None, lock=None):
        self.build_command, self.building = build, None
        self.pipe, self.user, self.lock = pipe, user, lock or threading.RLock()
        self.names = {str(k): v for k, v in pipe.db.user_names().items()}
        self._groups, self._read, self._recalled = [], 0.0, 0.0
        self._chose = 0.0
        self._listed: dict[UUID, float] = {}  # photos the tags page has just shown, and when
        self._library: where.Library | None = None
        self._company: tuple[float, dict[UUID, UUID]] = (float("-inf"), {})  # faces from trips of theirs, and when that was looked up
        self._near: tuple[float, person.Near | None] = (float("-inf"), None)
        self.address = lambda: ""  # under which Immich is reached from outside
        self._covers: dict[str, tuple[float, set[UUID]]] = {}  # the same for the pictures of a trip
        self.health_file = pipe.settings.data_dir / f"health-{user}.json"

    @property
    def groups(self):
        """Read again every half minute: sharing in Immich can end while the page is open."""
        if time.monotonic() - self._read > 30 or not self._groups:
            self.pipe.settings = instance.over(self.pipe.settings, self.pipe.conn)
            self._groups, self._read = self.pipe.groups_of(self.user), time.monotonic()
        return self._groups

    def health(self, again=False) -> dict | None:
        if again:
            data = self.pipe.health(self.user)
            data["known"] = [{"person": p, "name": n, "photos": c} for p, n, c, _ in self.pipe.db.people(self.user) if n][:60]
            self.health_file.touch(mode=0o600)
            self.health_file.write_text(json.dumps(data))
        return json.loads(self.health_file.read_text()) if self.health_file.exists() else None

    def may_send(self) -> set[UUID]:
        """People in the same groups who agreed to cloud detection. Their photos are already visible to this person."""
        members = {m for g in self.groups if g.source != "album" for m in g.members}
        if self.pipe.settings.send_shared:  # and whoever gave photos to a shared album of one of their trips
            members |= {o for o, in self.pipe.conn.execute("SELECT DISTINCT m.owner_id FROM almanac.moment m JOIN almanac.trip_moment x ON x.moment_id = m.id JOIN almanac.trip t ON t.id = x.trip_id "
                                                           "WHERE t.source <> 'album' AND %s = ANY(t.members)", (self.user,))}
        return {m for m in members if self.pipe.cloud_allowed(m)}

    def may_judge(self) -> set[UUID]:
        """Whose held-back photos this person has a word on: also their own if these never go to a model, since albums need it too."""
        return self.may_send() | {self.user}

    def sets(self) -> list[dict]:
        rows = self.pipe.conn.execute("""
            SELECT m.id, m.sheet_sha, m.owner_id, m.context, to_char(m.starts_at AT TIME ZONE 'UTC', 'FMDay, FMDD FMMonth YYYY, HH24:MI'), m.upload = 'allowed' AND m.allowed_sha = m.sheet_sha
                     AND m.id IN (SELECT payload->>'moment' FROM almanac.job WHERE kind='detect' AND state IN ('queued','running')), (array_agg(x.trip_id ORDER BY t.kind))[1]
            FROM almanac.moment m JOIN almanac.trip_moment x ON x.moment_id = m.id JOIN almanac.trip t ON t.id = x.trip_id AND """ + self.pipe.THEIRS + """
            WHERE m.sheet_sha IS NOT NULL AND m.upload <> 'refused' AND m.owner_id = ANY(%s)
              AND (m.upload = 'waiting' OR NOT EXISTS (SELECT 1 FROM almanac.answer a WHERE a.moment_id = m.id))
            GROUP BY m.id ORDER BY m.starts_at DESC""", (self.user, list(self.pipe.pool_members(self.user)), sorted(self.may_send()))).fetchall()
        ok_to_see = self.pipe.viewable(self.user, [r[0] for r in rows])
        return [{"id": i, "sha": sha, "owner": str(o), "at": at, "towns": c.get("towns", []),
                 "allowed": ok, "trip": t} for i, sha, o, c, at, ok, t in rows if i in ok_to_see]

    def trips(self) -> list[dict]:
        known = self.pipe.knows(self.user)
        found = [t for g in self.groups for t in self.pipe.trips(g.members, g.source, self.user, known) if self._open(g, t["id"])]
        wider = self.pipe.repeats(found)  # shown inside the larger one: what everybody there can already see
        found = [t for t in found if t["parent"] not in wider]
        covers = {t: c or [] for t, c in self.pipe.conn.execute("SELECT id, cover FROM almanac.trip WHERE id = ANY(%s)", ([t["id"] for t in found],))}
        open_, now = ask.open_photos(self.pipe, self.user, [a for c in covers.values() for a in c]), time.monotonic()
        self._covers = {t: (now, open_ & set(c)) for t, c in covers.items()}
        return sorted(({**t, "beside": wider.get(t["id"]), "cover": [str(a) for a in covers[t["id"]] if a in open_]} for t in found), key=lambda t: t["first"], reverse=True)

    def _cover(self, trip: str, asset: UUID) -> bool:
        """Whether this photo may stand for a trip here. The trip and whether the shot is held back are looked up every half minute; whether
        the photo itself is still shared and not held back, each time."""
        at, open_ = self._covers.get(trip, (-LISTED, set()))
        if asset not in open_ or time.monotonic() - at >= LISTED:
            row = self.pipe.conn.execute("SELECT cover FROM almanac.trip WHERE id=%s", (trip,)).fetchone()
            open_ = ask.open_photos(self.pipe, self.user, row[0]) if row and row[0] and self._tagged(trip)[0] else set()
            self._covers[trip] = (time.monotonic(), open_)
        return asset in open_ and self._still_open(asset)

    def _where(self) -> where.Library:
        """What this person may open. Counted anew every ten minutes; each photo is looked up again before it is shown."""
        if self._library is None or time.monotonic() - self._library.at > where.KEPT:
            self._library = where.Library(self.pipe, self.user)
        return self._library

    def _around(self) -> tuple[person.Near, guests.Crowd]:
        """Whom this person can see, and who they are. The faces are looked up every five minutes, their names each time."""
        if time.monotonic() - self._near[0] > 300:
            self._near = (time.monotonic(), person.Near(self.pipe, self.user))
        return self._near[1], guests.Crowd(self.pipe, self.user, self._near[1].faces)

    def _among(self, body: dict) -> set[UUID] | None:
        """The photos with all these faces, and of this trip, if somebody asks for that."""
        if not body.get("faces") and not body.get("trip"):
            return None
        return person.photos(self.pipe, self._where(), *self._around(), [UUID(str(k)) for k in list(body.get("faces") or ())[:12]], str(body["trip"]) if body.get("trip") else None)

    def _person(self, key: UUID) -> dict:
        got = person.page(self.pipe, self._where(), *self._around(), key)
        rows, own = self._written(), got.pop("own")
        with_ = person.photos(self.pipe, self._where(), *self._around(), [key])
        there = {r[0]: [a for a in r[5] if a in with_] for r in rows if r[3] != "album"}
        said = [c for c in self.captions()["captions"] if there.get(c["id"])]
        said.sort(key=lambda c: (-c["weight"], c["kind"] != "photo"))
        out, days = [], set()
        for c in said:  # of one occasion once
            if len(out) < 12 and (c["trip"], c["at"]) not in days:
                days.add((c["trip"], c["at"]))
                t = next((t for t in c["texts"] if t["better"]), c["texts"][0])
                out.append({"id": c["id"], "trip": c["trip"], "at": c["at"], "title": t["title"], "text": t["text"], "photo": str(there[c["id"]][0])})
        base = self.address() if own and not any(t[5] and str(t[2]) == own for t in self.pipe.db.tags()) else ""  # Immich has no page about whom only Almanac knows
        return {**got, "written": sorted(out, key=lambda c: c["at"] or "", reverse=True), "immich": f"{base}/people/{own}" if base else None, "map": bool(self.pipe.settings.map_url)}

    def journeys(self) -> dict:
        return {**where.journeys(self.pipe, self.user, self.trips(), self.pipe.db.user_names()), "map": bool(self.pipe.settings.map_url), "views": where.chosen(profile.load(self.pipe.conn, self.user).views)}

    def _still_open(self, asset: UUID) -> bool:
        return bool(self.pipe.db.visible_to(self.user, [asset])) and not self.pipe.conn.execute("SELECT 1 FROM almanac.moment_asset WHERE asset_id=%s AND left_out IS NOT NULL", (asset,)).fetchone()

    def _open(self, group, trip: str) -> bool:
        """A trip only a partner took is open to this person while they can see every photo of it."""
        return self.user in group.members or self.pipe.open_to(self.user, trip)

    def _may(self, group, trip: str, action: str) -> bool:
        """On a trip only a partner took, this person can ask for an album and take that back. Its owner's proposal, words and
        refusal stay the owner's."""
        if self.user in group.members:  # the trip has to be one of this very group: a group of one's own says nothing about the trips of others
            return bool(self.pipe.conn.execute("SELECT 1 FROM almanac.trip WHERE id=%s AND source=%s AND members=%s", (trip, group.source, sorted(group.members))).fetchone())
        row = self.pipe.conn.execute("SELECT status, typed_by, COALESCE(asked_by, approved_by), typed FROM almanac.trip WHERE id=%s AND members=%s", (trip, list(group.members))).fetchone()
        if not row or not self._open(group, trip):
            return False
        status, typed_by, approved_by, typed = row
        return action == "approve" and status == "proposed" and (not typed or typed_by == self.user) or action == "reopen" and status == "approved" and approved_by == self.user

    def _written(self, old: bool = False):
        """Captions of this person's trips, while every photo behind them can still be opened. old: instead those whose contact sheets
        were drawn anew since, or are no longer allowed. These are put aside until a run writes them again."""
        ours = {g.members for g in self.groups if g.source != "album"}
        rows = self.pipe.conn.execute("SELECT c.id, c.trip_id, c.part_id, c.kind, c.position, c.photos, c.people, c.card->>'plain', c.sha, c.moments, r.members, "
                                      "r.status <> 'refused', c.sheets FROM almanac.caption c JOIN almanac.trip r ON r.id = c.trip_id WHERE " + self.pipe.THEIRS.replace("t.", "r.") + " "
                                      "ORDER BY r.first_day DESC, c.position, c.kind, c.id", (self.user, list(self.pipe.pool_members(self.user)))).fetchall()
        can = self.pipe.viewable(self.user, sorted({m for r in rows for m in r[12]}))
        holds = captions.standing(self.pipe.conn, [r[12] for r in rows])
        known = self.pipe.knows(self.user) if any(self.user not in r[10] for r in rows) else set()
        told = lambda r: self.user in r[10] or all(n.split()[0].casefold() in known for n in r[6].values() if n.strip())
        return [r for r, ok in zip(rows, holds) if ok != old and told(r) and set(r[9]) <= set(r[12]) and tuple(sorted(r[10])) in ours and r[11] and set(r[12]) <= can]

    def captions(self) -> dict:
        """What was written, in every voice, with what the check would like a person to look at; and why anything was not written."""
        me, rows, texts = profile.load(self.pipe.conn, self.user), self._written(), {}
        known, chosen = profile.voices(me), me.voice or self.pipe.settings.voice
        for cid, voice, answer, bad, verdict, better in self.pipe.conn.execute(
                "SELECT caption_id, voice, answer, problems, verdict, better FROM almanac.caption_text WHERE caption_id = ANY(%s) ORDER BY caption_id, voice <> %s, variant", ([r[0] for r in rows], chosen)):
            texts.setdefault(cid, []).append((voice, answer, bad, verdict, better))
        out, picked, ours = [], {}, {r[0] for r in rows if self.user in r[10]}
        # When it was, and how much it matters: of an occasion its own, of a picture that of the occasion it is from, of an album its best day.
        when = {i: (str(at) if at else None, float(w or 0)) for i, at, w in self.pipe.conn.execute(
            "SELECT c.id, COALESCE((SELECT min(m.starts_at) FROM almanac.moment m WHERE m.id = ANY(c.moments)), t.first_day), COALESCE(c.weight, (SELECT max(o.weight) FROM almanac.caption o "
            "WHERE o.kind='occasion' AND o.trip_id = c.trip_id AND (o.moments && c.moments OR c.kind='album' AND o.part_id = c.part_id))) FROM almanac.caption c JOIN almanac.trip t ON t.id = c.part_id WHERE c.id = ANY(%s)", ([r[0] for r in rows],))}
        for cid, trip, part, kind, _, _, people, plain, sha, *_ in rows:
            mine = texts.get(cid, [])
            for v, *_, better in mine:
                picked[v] = picked.get(v, 0) + bool(better)
            if mine:
                out.append({"mine": cid in ours, "id": cid, "trip": trip, "part": part, "kind": kind, "at": when.get(cid, (None, 0))[0], "weight": when.get(cid, (None, 0))[1], "picture": sha is not None, "texts": [
                    {"voice": known.get(v, {"name": v})["name"], "title": captions.named(a.get("title", ""), people), "text": captions.named(a.get("text") or a.get("caption") or "", people) or plain,
                     "flags": [captions.named(x, people) for x in bad], "verdict": verdict, "better": better} for v, a, bad, verdict, better in mine]})
        stopped = dict(self.pipe.conn.execute("SELECT stopped, count(*) FROM almanac.caption c JOIN almanac.trip t ON t.id = c.trip_id WHERE stopped IS NOT NULL AND " + self.pipe.THEIRS + " GROUP BY 1", (self.user, list(self.pipe.pool_members(self.user)))).fetchall())
        return {"captions": out, "aside": sum(self.user in r[10] for r in self._written(old=True)), "stopped": stopped, "voice": chosen, "picked": {known.get(v, {"name": v})["name"]: n for v, n in picked.items()},
                "voices": {k: {**v, "own": k in me.voices} for k, v in known.items()}, "trips": self._to_write([r for r in rows if self.user in r[10]], known[chosen]["prompt"] if chosen in known else "", chosen)}

    def _to_write(self, rows, prompt: str, voice: str) -> list[dict]:
        """Trips whose facts are laid out, with what is missing in this voice and about what it costs."""
        composer, out = compose.Composer(self.pipe), []
        for tid in dict.fromkeys(r[1] for r in rows):
            left = composer.missing(tid, voice, prompt)
            out.append({"id": tid, "missing": len(left), "usd": self._cost(left)})
        return out

    def _cost(self, left: list) -> float:
        paid = {(t, m): float(x) for t, m, x in self.pipe.conn.execute("SELECT tier, model, avg(cost_usd) FROM almanac.model_call WHERE status='ok' AND cost_usd > 0 GROUP BY 1, 2").fetchall()}
        return round(sum(paid.get((k, self.pipe.settings.models[m].id)) or self.pipe.settings.models[m].cost(2500, 200) for k, _, m in left), 3)

    def writing(self, trip: str, do: str, note=None) -> dict:
        """The words about one trip, when somebody wants them now. do: "price" lays out what is missing, which is free; "go" has it written, within
        their credits; "ask" asks a manager for them; "state" only says how much is on its way."""
        c = self.pipe.conn
        row = c.execute("SELECT members, wrote_at, wrote_open, (SELECT count(*) FROM almanac.job j JOIN almanac.caption k ON k.id = j.payload->>'caption' WHERE j.kind='caption' AND j.state IN ('queued','running') AND k.trip_id = t.id) "
                        "FROM almanac.trip t WHERE id=%s AND parent IS NULL AND source <> 'album' AND status <> 'refused'", (trip,)).fetchone()
        if not row or not self._tagged(trip)[1] or do not in ("state", "price", "go", "ask"):
            raise ValueError("not a trip of yours")
        members, at, early, waits = row
        asked = c.execute("SELECT id, usd::float FROM almanac.request WHERE user_id=%s AND key=%s AND state='open'", (self.user, f"write:{trip}")).fetchone()
        out = {"at": at and at.isoformat(), "early": early, "waits": waits, "asked": asked and {"id": asked[0], "usd": asked[1]}}
        if do == "state":
            return out
        composer, (voice, prompt) = compose.Composer(self.pipe), compose.writer(self.pipe, members)
        composer.compose(trip)
        left = composer.missing(trip, voice, prompt)
        if do in ("go", "ask"):
            if self._pays(f"write:{trip}", self._cost(left), {"trip": trip, "do": "go"}, len(left), "writing", do == "ask", note):
                composer.ask(trip, voice, prompt)
            return self.writing(trip, "state")
        return {**out, "missing": len(left), "usd": self._cost(left), **self._purse(self._cost(left)), "unlabelled": work.unlabelled(self.pipe, [trip], members)}

    def write(self, trip: str, voice: str) -> dict:
        """Ask for a whole trip in one voice. The worker does it, within the budget."""
        known = profile.voices(profile.load(self.pipe.conn, self.user))
        if trip not in {r[1] for r in self._written() if self.user in r[10]} or voice not in known:
            raise ValueError("not a trip or a writer of yours")
        composer = compose.Composer(self.pipe)
        credits.afford(self.pipe.conn, self.user, credits.need(self._cost(composer.missing(trip, voice, known[voice]["prompt"]))))
        return {"queued": composer.ask(trip, voice, known[voice]["prompt"]), **self.captions()}

    def judge(self, cid: str, which: int, verdict=None, better=None) -> dict:
        """which: the place of the text as shown. better: use this one."""
        now = next((c for c in self.captions()["captions"] if c["id"] == cid), None)
        if not now or not now["mine"] or not 0 <= which < len(now["texts"]):
            raise ValueError("not a caption of yours")
        c, me = self.pipe.conn, profile.load(self.pipe.conn, self.user)
        shown = [r[0] for r in c.execute("SELECT variant FROM almanac.caption_text WHERE caption_id=%s ORDER BY voice <> %s, variant", (cid, me.voice or self.pipe.settings.voice))]
        if better:
            c.execute("UPDATE almanac.caption_text SET better = variant = %s WHERE caption_id=%s", (shown[which], cid))
        elif verdict in ("right", "wrong", "dull", None):
            c.execute("UPDATE almanac.caption_text SET verdict=%s WHERE caption_id=%s AND variant=%s", (verdict, cid, shown[which]))
        else:
            raise ValueError("unknown mark")
        return self.captions()

    def progress(self) -> dict:
        self.pipe.recheck(self.user)
        if time.monotonic() - self._recalled > 60:
            self.pipe.recall(self.user, self.may_send())
            self._recalled = time.monotonic()
        s, queue = self.pipe.settings, Queue(self.pipe.conn)
        problem = self.pipe.conn.execute("SELECT last_error FROM almanac.job WHERE state IN ('queued','dead') AND last_error IS NOT NULL "
                                         "ORDER BY id DESC LIMIT 1").fetchone()
        if time.monotonic() - self._chose > 60:  # new scores change what is in the album, a few at a time
            self._chose = time.monotonic()
            if self.building is None or self.building.poll() is not None:
                score.use(self.pipe, self.user)
        run = self.building.poll() if self.building else 0
        return {"build": "running" if run is None else "failed" if run else "", "score": queue.counts("score"), "detect": queue.counts("detect"), "publish": queue.counts("publish"), "caption": queue.counts("caption"), "budget": s.budget_usd,
                "spent": round(Ledger(self.pipe.conn).spent(), 4), "problem": problem[0] if problem else None}

    def state(self) -> dict:
        s, p = self.pipe.settings, profile.load(self.pipe.conn, self.user)
        own = self.pipe.own([self.user])[0]
        route = self.pipe.route(self.user)
        return {"version": VERSION, "ties": p.ties, "user": str(self.user), "names": self.names, "groups": [
                    {"source": g.source, "members": [str(m) for m in g.members]} for g in self.groups],
                "profile": {k: getattr(p, k) for k in ("hobbies", "own", "household", "apart", "relations", "periods", "route", "places", "names", "signs", "judge_names", "graph", "score", "closeness", "share_trips", "join_faces", "done", "consent")}, "admin": self.pipe.db.is_admin(self.user), "adding": sorted(map(str, lend.adding(self.pipe.conn, self.pipe.settings))), "scoring": {"to": score.to(s), "what": ask.WHAT, "usd": score.usd(s) if score.judges(s) else 0, "on": score.standing(s, p), "least": score.least(replace(s, least=None)) if score.judges(s) else 0}, "everyone": instance.shown(s), "graph": graph.summary(self.pipe.conn, self.user),
                "alerts": profile.alerts(p, s, self.pipe.cloud_allowed(self.user)), "consent_default": s.consent_mode.value,
                "activities": taxonomy.activities(own), "facets": taxonomy.facets(own, for_provider=True),
                "routes": {k: {"about": r.about, "models": r.models, "how": r.how, "usd": s.usd_per_set(k)} for k, r in s.routes.items()},
                "providers": self.pipe.recipients(self.may_send()),
                "route": route, "places": p.places or s.places_level, "names_level": p.names or s.names_level, "signs_level": p.signs or s.signs_level, "judge_names": p.judge_names or s.judge_names_level, "health": self.health(), "progress": self.progress()}

    def quality(self) -> dict:
        """Photos to judge, with the questions. Free, and stays on this server."""
        return {"kinds": {k: {"name": v["name"], "good": v["good"], "weigh": v["weigh"]} for k, v in KINDS.items()}, "questions": QUESTIONS, "scale": SCALE, "feeling": FEELING, "worth": worth.RULES,
                "dimensions": {k: {x: v.get(x, {}) for x in ("name", "part", "low", "high", "faults", "strengths")} for k, v in DIMENSIONS.items()}, "tasks": ask.tasks(self.pipe, self.user), "shift": ask.shift(self.pipe.conn, self.user), "critics": ask.critics(self.pipe.settings),
                "names": (names := profile.judges_told([profile.load(self.pipe.conn, self.user)], self.pipe.settings)), "what": ask.NAMED if names else ask.WHAT}

    def stacks(self) -> dict:
        return self.pipe.stacks(self.user)

    def picture(self, name: str) -> bytes | None:
        """A contact sheet of this person's groups, one of its photos, or the face of someone in their own library."""
        kind, _, key = name.removesuffix(".jpg").partition("/")
        if kind in ("cover", "hero") and (of := re.fullmatch(r"([0-9a-f]{16})-([0-9a-f-]{36})", key)):  # small, and large
            asset = UUID(of[2])
            if not self._cover(of[1], asset):
                return None
            path = (self.pipe.db.previews if kind == "hero" else self.pipe.db.thumbnails)([asset])[0]
            path = path and map_path(path, self.pipe.settings.path_map)
            return Path(path).read_bytes() if path and Path(path).is_file() else None
        if kind in ("spot", "spotted") and re.fullmatch(r"[0-9a-f-]{36}", key):  # from the map: small, and large
            if not self._still_open(asset := UUID(key)):
                return None
            path = (self.pipe.db.previews if kind == "spotted" else self.pipe.db.thumbnails)([asset])[0]
            path = path and map_path(path, self.pipe.settings.path_map)
            return Path(path).read_bytes() if path and Path(path).is_file() else None
        if kind in ("face", "mine") and re.fullmatch(r"[0-9a-f-]{36}", key):  # of their own library only
            path = self.pipe.db.face_picture(self.user, UUID(key)) if kind == "face" else self.pipe.db.thumbnails([UUID(key)])[0] if self.pipe.db.owners_of([UUID(key)]) == {self.user} and self.pipe.db.visible_to(self.user, [UUID(key)]) else None
            path = path and map_path(path, self.pipe.settings.path_map)
            return Path(path).read_bytes() if path and Path(path).is_file() else None
        if kind == "cut" and re.fullmatch(r"[0-9a-f-]{36}", key):  # one face on one photo
            face = next(iter(self.pipe.db.single_faces([UUID(key)])), None)
            return self._cut(face) if face and self._still_open(face[1]) else None
        if kind == "seen" and re.fullmatch(r"[0-9a-f-]{36}", key):  # a face from a trip of theirs, also from the library of somebody else on it
            if self._company[0] < time.monotonic() - 300:
                self._company = (time.monotonic(), guests.faces_open(self.pipe, self.user))
            person, owner = UUID(key), self._company[1].get(UUID(key)) or (self.user if self.pipe.db.face_picture(self.user, UUID(key)) is not None else people.asked_face(self.pipe.conn, self.user, UUID(key), self.pipe.settings.join_faces))
            path = owner and self.pipe.db.face_picture(owner, person)
            path = path and map_path(path, self.pipe.settings.path_map)
            if path and Path(path).is_file():
                return Path(path).read_bytes()
            row = owner and self.pipe.conn.execute("SELECT picture FROM almanac.known_face WHERE owner_id=%s AND person=%s", (owner, person)).fetchone()
            return bytes(row[0]) if row and row[0] else owner and self._cut_out(owner, person)
        if kind == "people":
            h = self.health() or {"people": {"name_next": []}}
            path = next((x["picture"] for x in h["people"]["name_next"] if x["person"] == key), None)
            path = path and map_path(path, self.pipe.settings.path_map)
            return Path(path).read_bytes() if path and Path(path).is_file() else None
        if kind == "held" and re.fullmatch(r"[0-9a-f-]{36}", key):
            asset = UUID(key)
            row = self.pipe.conn.execute("SELECT m.owner_id FROM almanac.moment_asset a JOIN almanac.moment m ON m.id = a.moment_id "
                                         "WHERE a.asset_id=%s AND (a.left_out IN ('maybe private','screenshot','document') OR a.left_out = 'kept private' AND m.owner_id=%s)", (asset, self.user)).fetchone()
            if not row or row[0] not in self.may_judge() or not self.pipe.db.visible_to(self.user, [asset]):
                return None
            path = self.pipe.db.thumbnails([asset])[0]
            path = path and map_path(path, self.pipe.settings.path_map)
            return Path(path).read_bytes() if path and Path(path).is_file() else None
        if kind == "quality" and re.fullmatch(r"[0-9a-f-]{36}", key):  # large: a small copy hides whether it is sharp
            asset = UUID(key)
            asked = self.pipe.conn.execute("SELECT 1 FROM almanac.quality_task WHERE user_id=%s AND %s = ANY(photos)", (self.user, asset)).fetchone()
            if not (asset in ask.open_photos(self.pipe, self.user, [asset]) if asked else self._tag_photo(asset, change=False)):
                return None
            path = self.pipe.db.previews([asset])[0]
            path = path and map_path(path, self.pipe.settings.path_map)
            return Path(path).read_bytes() if path and Path(path).is_file() else None
        if kind == "tag" and re.fullmatch(r"[0-9a-f-]{36}", key):
            asset = UUID(key)
            path = self.pipe.db.thumbnails([asset])[0] if self._shown_tag(asset) else None
            path = path and map_path(path, self.pipe.settings.path_map)
            return Path(path).read_bytes() if path and Path(path).is_file() else None
        if kind == "caps":
            row = next((r for r in self._written() if r[0] == key and r[8]), None)
            for file in (self.pipe.sheets / f"cap-{key}.jpg", self.pipe.sheets / f"{row[9][0]}.jpg") if row else ():
                if file.is_file() and hashlib.sha256(data := file.read_bytes()).hexdigest() == row[8]:
                    return data
            return None
        if kind != "sheets" or not re.fullmatch(r"[0-9a-f]{16}", key):
            return None
        c = self.pipe.conn
        row = c.execute("SELECT owner_id, sheet_sha FROM almanac.moment WHERE id=%s", (key,)).fetchone()
        shown = [r[0] for r in c.execute("SELECT asset_id FROM almanac.moment_asset WHERE moment_id=%s AND left_out IS NULL", (key,))]
        ok = bool(row) and row[0] in self.may_send()
        path = self.pipe.sheets / f"{key}.jpg"
        if not ok or not shown or not path.is_file() or not set(shown) <= self.pipe.db.visible_to(self.user, shown):
            return None
        data = path.read_bytes()  # and only the very file that was drawn from those photos
        return data if hashlib.sha256(data).hexdigest() == row[1] else None

    def _tagged(self, trip: str) -> tuple[bool, bool, list[UUID]]:
        """(this person may see the tags of a trip, and correct them, who was on it). Those who share one library do both. In an album
        of several people, and as a guest, one only looks."""
        row = self.pipe.conn.execute("SELECT t.members, t.source FROM almanac.trip t WHERE t.id=%s AND " + self.pipe.THEIRS, (trip, self.user, list(self.pipe.pool_members(self.user)))).fetchone()
        if not row:
            return False, False, []
        if self.user in row[0]:
            ours = any((g.source, g.members) == (row[1], tuple(sorted(row[0]))) for g in self.groups)
            return ours, ours and row[1] != "album", row[0]
        return self.pipe.open_to(self.user, trip), False, row[0]

    def _who(self, body: dict) -> dict:
        """Who is on a photo. {"photo"}: everybody on it. With "with" or "name": somebody more, see almanac.tagged.add. "remove": takes that back."""
        photo, trip, one = body.get("photo") and UUID(str(body["photo"])), body.get("trip") and str(body["trip"]), [UUID(str(x)) for x in body.get("remove") or body.get("rename") or ()]
        if photo and not self._still_open(photo):
            raise ValueError("not a photo you can open")
        more = {}
        if body.get("remove"):
            tagged.remove(self.pipe, self.user, photo, (one[0], one[1]))
        elif body.get("rename"):
            tagged.rename(self.pipe, self.user, (one[0], one[1]), str(body.get("name") or ""))
        elif body.get("name") or body.get("with"):
            seen = self._around()[1].who.keys() | guests.faces_on(self.pipe, self.user, trip)
            if body.get("with") and (UUID(str(body["with"][0])), UUID(str(body["with"][1]))) not in seen:  # perhaps named only just now
                self._near = (float("-inf"), None)
                seen = self._around()[1].who.keys()
            tagged.add(self.pipe, self.user, body, seen)
            if trip and body.get("faces"):
                more = {"alike": tagged.alike(self.pipe, [UUID(str(f)) for f in body["faces"]], guests.open_on(self.pipe, self.user, trip))}
        if len(body) > 1 and not (body.keys() <= {"photo", "trip"}):
            known.plan(self.pipe)
            self._company, self._near = (float("-inf"), {}), (float("-inf"), None)
        if not photo:
            return more
        # On a trip of theirs they may see everybody. Asked anew each time, so that who was named a minute ago has a name.
        theirs = self.pipe.conn.execute("SELECT 1 FROM almanac.moment_asset a JOIN almanac.trip_moment x USING (moment_id) JOIN almanac.trip t ON t.id = x.trip_id "
                                        "WHERE a.asset_id=%s AND a.left_out IS NULL AND %s = ANY(t.members) AND t.status <> 'refused' LIMIT 1", (photo, self.user)).fetchone()
        return {**tagged.on(self.pipe, self.user, photo, None if theirs else self._around()[1].who.keys()), **more}

    def _cut_out(self, owner: UUID, person: UUID) -> bytes | None:
        """A face for which Immich made no picture, cut out of the photo where it is largest and that this person can open."""
        by_hand = [t for t in self.pipe.db.tags() if t[1:3] == (owner, person)]
        faces = sorted(self.pipe.db.single_faces([t[3] for t in by_hand if t[3]]), key=lambda r: r[5] - r[7])
        for face in faces:
            if self._still_open(face[1]) and (picture := self._cut(face)):
                return picture
        for photo, *_ in by_hand if not faces else ():  # no face of theirs was found: the photo they are on
            path = self.pipe.db.thumbnails([photo])[0] if self._still_open(photo) else None
            path = path and map_path(path, self.pipe.settings.path_map)
            if path and Path(path).is_file():
                return Path(path).read_bytes()
        for asset, x1, y1, x2, y2 in self.pipe.db.largest_faces(owner, person):
            path = self.pipe.db.previews([asset])[0] if self.pipe.db.visible_to(self.user, [asset]) else None
            path = path and map_path(path, self.pipe.settings.path_map)
            if path and Path(path).is_file():
                return cut_out(path, (x1, y1, x2, y2))
        return None

    def _cut(self, face: tuple) -> bytes | None:
        path = self.pipe.db.previews([face[1]])[0]
        path = path and map_path(path, self.pipe.settings.path_map)
        return cut_out(path, face[4:8], 400) if path and Path(path).is_file() else None

    def _readers(self, trip: str, body: dict) -> dict:
        if body.get("user"):
            readers.choose(self.pipe, self.user, trip, UUID(str(body["user"])), body.get("yes") is True)
        elif body.get("late") == "tell":
            late.tell(self.pipe, trip)
        elif body.get("late") == "mine":
            late.mine(self.pipe, self.user, trip)
        return guests.shown(self.pipe, self.user, trip)

    def _guests(self, trip: str, body: dict) -> dict:
        if i := body.get("end"):
            if not self.pipe.conn.execute("SELECT 1 FROM almanac.guest_link WHERE id=%s AND trip_id=%s", (UUID(str(i)), trip)).fetchone():
                raise ValueError("not a link of this trip")
            guests.end(self.pipe, UUID(str(i)))
        elif body.get("contacts") or body.get("tell"):
            guests.invite(self.pipe, self.user, trip, [UUID(str(x)) for x in body.get("contacts", [])[:50]], body.get("upload") is True, body.get("letter"), [UUID(str(x)) for x in body.get("tell", [])[:50]])
        return guests.shown(self.pipe, self.user, trip)

    def _tag_set(self, moment: str, change: bool = True) -> UUID | None:
        """Whose set it is, if this person can open all of it and it is in a trip whose tags they may correct (or see). Correcting is
        only for those who share a library with its owner."""
        rows = self.pipe.conn.execute("SELECT m.owner_id, x.trip_id FROM almanac.moment m JOIN almanac.trip_moment x ON x.moment_id = m.id WHERE m.id=%s", (moment,)).fetchall()
        fine = any((may and owner in members) if change else see for owner, t in rows for see, may, members in [self._tagged(t)])
        return rows[0][0] if fine and moment in self.pipe.viewable(self.user, [moment]) else None

    def _shown_tag(self, asset: UUID) -> bool:
        """Whether a picture of the tags page may be sent. The trip was checked when the page was made, half a minute ago at most; whether
        the photo is still shared and not held back is always asked again."""
        if time.monotonic() - self._listed.get(asset, -LISTED) < LISTED:
            return bool(self.pipe.db.visible_to(self.user, [asset])) and self.pipe.conn.execute("SELECT 1 FROM almanac.moment_asset WHERE asset_id=%s AND left_out IS NULL", (asset,)).fetchone() is not None
        if self._tag_photo(asset, change=False):
            self._listed[asset] = time.monotonic()
            return True
        return False

    def _tag_photo(self, asset: UUID, change: bool = True) -> UUID | None:
        row = self.pipe.conn.execute("SELECT moment_id FROM almanac.moment_asset WHERE asset_id=%s AND left_out IS NULL", (asset,)).fetchone()
        owner = self._tag_set(row[0], change) if row else None
        if owner is None and not change:  # from a set that was shared only in part: this photo was, and it is on a trip they may see
            trips = [t for t, in self.pipe.conn.execute("SELECT trip_id FROM almanac.trip_asset WHERE asset_id=%s", (asset,))]
            owner = next(iter(self.pipe.db.owners_of([asset])), None) if any(self._tagged(t)[0] for t in trips) else None
        return owner if owner and asset in ask.open_photos(self.pipe, self.user, [asset]) else None

    def _of_others(self, asset: UUID) -> UUID | None:
        """Whose photo it is, if it came into a trip this person may change through a shared album, from somebody who is not on the trip."""
        conn = self.pipe.conn
        if conn.execute("SELECT 1 FROM almanac.moment_asset WHERE asset_id=%s AND left_out IS NOT NULL", (asset,)).fetchone() or asset not in ask.open_photos(self.pipe, self.user, [asset]):
            return None
        trips = [t for t, in conn.execute("SELECT trip_id FROM almanac.trip_asset WHERE asset_id=%s", (asset,))]
        return next(iter(self.pipe.db.owners_of([asset])), None) if any(self._tagged(t)[1] for t in trips) else None

    def post(self, path: str, body: dict) -> dict:
        """What this person does on their page. Whatever costs money because of it is theirs to pay."""
        self.pipe.payer = self.user
        try:
            return self._post(path, body)
        finally:
            self.pipe.payer = self.pipe.work = None

    def _pays(self, key: str, usd: float, body: dict, n: int, path: str, ask_: bool, note=None) -> bool:
        """Whether it may begin now. ask_: a manager is asked instead, and does it with a yes."""
        want = credits.need(usd)
        if ask_:
            credits.ask(self.pipe.conn, self.user, key, want, {"path": path, "body": body, "n": n}, note)
            return False
        credits.afford(self.pipe.conn, self.user, want)
        return True

    def _purse(self, usd: float) -> dict:
        """What is left for this person, and whether that is enough for something with this price."""
        c = self.pipe.conn
        mine, all_ = credits.left(c, self.user), max(0.0, self.pipe.settings.budget_usd - Ledger(c).spent())
        return {"left": round(all_ if mine is None else min(all_, mine), 2), "short": mine is not None and mine < credits.need(usd), "need": credits.need(usd)}

    def _post(self, path: str, body: dict) -> dict:
        if path == "tags":
            see, change, members = self._tagged(str(body["trip"]))
            if not see:
                raise ValueError("not a trip of yours")
            only = self.pipe.conn.execute("SELECT moment_id FROM almanac.moment_asset WHERE asset_id=%s", (UUID(str(body["photo"])),)).fetchone() if body.get("photo") else None
            if body.get("photo") and not only:
                raise ValueError("not a photo of this trip")
            said, now = tags.page(self.pipe, self.user, str(body["trip"]), max(0, int(body.get("skip") or 0)), body.get("unsure") is True,
                                        members, not change, str(body.get("order") or "time"), only[0] if only else None), time.monotonic()
            self._listed = {a: t for a, t in self._listed.items() if now - t < LISTED} | {UUID(a): now for s in said["sets"] for x in s["photos"] for a in x["frames"]}
            return {**said, "change": change}
        if path == "picks":
            see, change, _ = self._tagged(str(body["trip"]))
            if not see:
                raise ValueError("not a trip of yours")
            said, now = choose.page(self.pipe, self.user, str(body["trip"])), time.monotonic()
            self._listed = {a: t for a, t in self._listed.items() if now - t < LISTED} | {UUID(a): now for x in said["photos"] for a in (x["id"], *x.get("frames", ()))}
            open_ = self.pipe.conn.execute("SELECT status <> 'refused' FROM almanac.trip WHERE id=%s", (str(body["trip"]),)).fetchone()[0]
            wait = self.pipe.conn.execute("SELECT count(*) FROM almanac.photo_score s JOIN almanac.trip_asset a USING (asset_id) WHERE a.trip_id=%s AND s.draft IS NULL AND s.stopped_by IS NULL AND %s IN (s.user_id, s.owner_id)", (str(body["trip"]), self.user)).fetchone()[0]
            paused = self.pipe.conn.execute("SELECT count(*) FROM almanac.photo_score s JOIN almanac.trip_asset a USING (asset_id) WHERE a.trip_id=%s AND s.draft IS NULL AND s.owner_id=%s AND s.stopped_by <> s.owner_id", (str(body["trip"]), self.user)).fetchone()[0]
            return {**said, "paused": paused, "change": change and open_, "unscored": len(score.waiting(self.pipe, self.user, [str(body["trip"])])) if change and open_ else 0, "scoring": wait}
        if path == "score":
            trip = str(body["trip"])
            if not self._tagged(trip)[1]:
                raise ValueError("not a trip of yours")
            if body.get("stop") is True:
                return {"stopped": score.stop(self.pipe, self.user, trip), **self.progress()}
            if body.get("what") != ask.WHAT:
                raise ValueError("what is sent has changed: please load the page again")
            photos, to_ = score.waiting(self.pipe, self.user, [trip]), [str(x) for x in body.get("to") or ()]
            if not self._pays(f"score:{trip}", len(photos) * score.usd(self.pipe.settings), {"trip": trip, "to": to_, "what": body["what"]}, len(photos), "score", body.get("ask") is True, body.get("note")):
                return {"asked": True, **self.progress()}
            return {"queued": score.lay_out(self.pipe, self.user, photos, to_, body["what"]), **self.progress()}
        if path == "pick":
            asset = UUID(str(body["photo"]))
            if not (owner := self._tag_photo(asset) or self._of_others(asset)):
                raise ValueError("not a photo of yours")
            choose.pick(self.pipe, self.user, owner, asset, body.get("chosen", ""), **{k: body[k] for k in ("score", "feeling", "kind", "reasons") if k in body})
            if "weight" in body:
                choose.matters(self.pipe, self.user, asset, body["weight"], lambda m: self._tag_set(m) is not None)
            scores.queue(self.pipe.conn, self.pipe.settings.write_back, [owner])
            return {"ok": True}
        if path == "swap":
            photo, instead = UUID(str(body["photo"])), UUID(str(body["instead"]))
            whose, owner = (self._tag_photo(x) or self._of_others(x) for x in (photo, instead))
            if not whose or not owner or not self._tagged(str(body["trip"]))[1]:
                raise ValueError("not a photo of yours")
            left.swap(self.pipe, self.user, str(body["trip"]), photo, instead, owner, whose)
            scores.queue(self.pipe.conn, self.pipe.settings.write_back, [*{owner, whose}])
            return {"ok": True}
        if path == "why":
            see, change, _ = self._tagged(str(body["trip"]))
            if not see:
                raise ValueError("not a trip of yours")
            return choose.detail(self.pipe, self.user, str(body["trip"]), UUID(str(body["photo"])), looks=not change and not self.pipe.settings.open_words)
        if path in ("readers", "guests"):
            tid = str(body["trip"])
            if not self._tagged(tid)[1]:
                raise ValueError("not a trip of yours")
            return self._readers(tid, body) if path == "readers" else self._guests(tid, body)
        if path == "contact":
            if body.get("forget"):
                guests.forget(self.pipe, UUID(str(body["forget"])))
            else:
                guests.keep(self.pipe, self.user, body)
            return {"contacts": guests.contacts(self.pipe)}
        if path == "company":
            if body.get("back") is True:
                people.write_back(self.pipe, self.user, self.pipe.db.is_admin(self.user))
            if any(body.get(k) for k in ("face", "faces", "maybe", "pairs")):
                self._company = (float("-inf"), {})
                return guests.link(self.pipe, self.user, body)
            return guests.company(self.pipe, self.user, trip=str(body["trip"]) if body.get("trip") else None, seen=lambda: self._around()[1].who.keys())
        if path == "person":
            return self._person(UUID(str(body["id"])))
        if path == "spots":
            return {**where.spots(self._where(), body, self._among(body)), "names": {str(u): n for u, n in self.pipe.db.user_names().items()}, "map": bool(self.pipe.settings.map_url)}
        if path == "photos":
            got = where.photos(self.pipe, self.user, self._where(), body, self._among(body))
            if body.get("look") and body.get("faces"):  # and where on each photo the first of them is
                crowd = self._around()[1]
                at = self.pipe.db.face_ids([UUID(p["id"]) for p in got["photos"]], crowd.faces_of(UUID(str(body["faces"][0]))))
                got["photos"] = [{**p, "face": str(at[UUID(p["id"])]) if UUID(p["id"]) in at else None} for p in got["photos"]]
            return got
        if path == "who":
            return self._who(body)
        if path == "testmail":
            guests.test(self.pipe, self.user)
            return {"ok": True}
        if path == "lend":
            if body.get("back"):
                lend.back(self.pipe, self.user, UUID(str(body["back"])))
                return {"ok": True}
            if not self._tagged(str(body["trip"]))[1]:
                raise ValueError("not a trip of yours")
            if body.get("owner"):
                lend.lend(self.pipe, self.user, str(body["trip"]), UUID(str(body["owner"])))
            return lend.shown(self.pipe, self.user, str(body["trip"]))
        if path == "tag":
            if not self._tag_set(str(body["set"])):
                raise ValueError("not a set of yours")
            tags.correct(self.pipe, str(body["set"]), body["labels"])
            return {"ok": True}
        if path == "mark":
            asset = UUID(str(body["photo"]))
            if not (owner := self._tag_photo(asset)):
                raise ValueError("not a photo of yours")
            tags.mark(self.pipe, self.user, owner, asset, body["said"])
            return {"ok": True}
        if path == "views":
            me = profile.load(self.pipe.conn, self.user)
            if "ties" in body:
                if body["ties"] not in where.TIES:
                    raise ValueError("unknown view")
                me.ties = body["ties"]
            else:
                me.views = where.pick(body.get("views"))
            profile.save(self.pipe.conn, self.user, me)
            return {"views": where.chosen(me.views), "ties": me.ties}
        if path == "profile":
            now = profile.load(self.pipe.conn, self.user)
            p = profile.clean({"apart": now.apart, "relations": now.relations, "periods": now.periods, "names": now.names, "signs": now.signs, "judge_names": now.judge_names, "graph": now.graph, "score": now.score, "closeness": now.closeness, "share_trips": now.share_trips, "join_faces": now.join_faces} | body | {"voice": now.voice, "voices": now.voices}, self.pipe.settings)
            p.stacks, p.bursts, p.views, p.ties = now.stacks, now.bursts, now.views, now.ties
            profile.save(self.pipe.conn, self.user, p)
            if self.user not in lend.adding(self.pipe.conn, self.pipe.settings):
                lend.withdraw(self.pipe, self.user, no=p.share_trips is False)
            if p.join_faces != now.join_faces:
                people.refresh(self.pipe)
            if p.graph and not now.graph:  # from now on with every run
                graph.update(self.pipe, self.user)
            return self.state()
        if path == "keys":
            trip, n = str(body["trip"]), body.get("n")
            if not self._tagged(trip)[1] or not self.pipe.conn.execute("SELECT 1 FROM almanac.trip WHERE id=%s AND parent IS NULL AND source <> 'album' AND status <> 'refused'", (trip,)).fetchone():
                raise ValueError("not a trip of yours")
            compose.wish(self.pipe.conn, trip, n)
            compose.Composer(self.pipe).compose(trip)  # free: lays out what there is to write
            return {"trip": self.pipe.trip(trip, viewer=self.user)}
        if path == "immich":  # the key never comes back out of here
            if body.get("forget") is True:
                vault.forget(self.pipe.conn, self.user)
            elif body.get("key"):
                vault.put(self.pipe.conn, self.pipe.settings, self.user, str(body["key"]), vault.check(self.pipe.settings.immich_url, str(body["key"]), self.user))
            return vault.state(self.pipe.conn, self.user)
        if path == "size":
            trip = str(body["trip"])
            if not self._tagged(trip)[1] or not self.pipe.conn.execute("SELECT 1 FROM almanac.trip WHERE id=%s AND status <> 'refused'", (trip,)).fetchone():
                raise ValueError("not a trip of yours")
            choose.resize(self.pipe, trip, body.get("n"))
            return {"trip": self.pipe.trip(trip, viewer=self.user)}
        if path == "faces":
            if body.get("person"):
                person = UUID(str(body["person"]))
                if body.get("photos"):
                    return {"photos": [str(a) for a in self.pipe.db.photos_of(self.user, person, 24)]}
                if body.get("not"):
                    people.not_same(self.pipe, self.user, person, UUID(str(body["not"])))
                else:
                    people.name(self.pipe, self.user, person, body.get("name") or "")
            return people.shown(self.pipe, self.user)
        if path == "adding":
            who = UUID(str(body["user"]))
            if not self.pipe.db.is_admin(self.user) or who not in self.pipe.db.user_names():
                raise ValueError("only an admin of Immich chooses for others")
            instance.put(self.pipe.conn, self.user, auto_add=sorted(set(self.pipe.settings.auto_add) - {str(who)} | ({str(who)} if body.get("on") is True else set())))
            self.pipe.settings = instance.over(self.pipe.settings, self.pipe.conn)
            if who not in lend.adding(self.pipe.conn, self.pipe.settings):
                lend.withdraw(self.pipe, who, no=False)
            return self.state()
        if path == "day":
            tid = str(body["trip"])
            if not any(self.user in g.members and self._may(g, tid, "save") for g in self.groups) or not (row := self.pipe.conn.execute("SELECT first_day, last_day FROM almanac.trip WHERE id=%s", (tid,)).fetchone()) or row[0] != row[1]:
                raise ValueError("a day of a trip you were on")
            if "name" in body:
                compose.say_day(self.pipe.conn, self.user, row[0], str(body["name"] or ""))
            return compose.day(self.pipe, tid)
        if path == "everyone":
            if body.get("album_owner", "most") not in (*instance.RULES, *map(str, self.pipe.db.user_names())):
                raise ValueError("choose somebody who has an account in Immich")
            now = instance.shown(self.pipe.settings)
            if any(body.get(k, now[k]) != now[k] for k in ("every_hours", "least", "longest", "keys", "write_every")) and not credits.manages(self.pipe.conn, self.user):
                raise ValueError("only a manager changes what costs money")
            if any(body.get(k, now[k]) != now[k] for k in instance.OPENS) and not self.pipe.db.is_admin(self.user):
                raise ValueError("only an admin of Immich changes who sees and sends what")
            instance.save(self.pipe.conn, self.pipe.settings, self.user, body, lambda to, what: to == score.to(self.pipe.settings) and what == ask.WHAT)
            self.pipe.settings = instance.over(self.pipe.settings, self.pipe.conn)
            if (now["same_people"], now["join_faces"]) != (self.pipe.settings.same_people, self.pipe.settings.join_faces):
                people.refresh(self.pipe)
            scores.queue(self.pipe.conn, self.pipe.settings.write_back)
            return self.state()
        if path == "costs":
            return costs.table(self.pipe)
        if path == "graph":
            if body != {"forget": True}:
                raise ValueError("unknown request")
            me = profile.load(self.pipe.conn, self.user)
            me.graph = False
            profile.save(self.pipe.conn, self.user, me)
            graph.forget(self.pipe.conn, self.user)
            return self.state()
        if path == "look":
            allow, refuse = dict(body["allow"]), list(body["refuse"])
            if not all(isinstance(x, str) for x in [*allow, *allow.values(), *refuse]):
                raise ValueError("ids are text")
            told = [str(x) for x in body.get("to") or ()]  # the providers the page named
            if allow and not set(self.pipe.recipients(self.may_send())) <= set(told):
                raise ValueError("who gets the pictures has changed: please load the page again")
            can = self.pipe.viewable(self.user, list(allow))  # what could not be looked at cannot be allowed
            allow = {m: sha for m, sha in allow.items() if m in can}
            self.pipe.work = work.looks(self.pipe.conn, self.user)  # a run that waits for this look takes them along
            if allow and self.pipe.work is None:
                s = self.pipe.settings
                credits.afford(self.pipe.conn, self.user, credits.need(len(allow) * s.usd_per_set(self.pipe.route(self.user) or s.default_route)) if s.default_route else 0)
            return {"queued": self.pipe.look(self.may_send(), allow, refuse, by=self.user, told=told), **self.progress()}
        if path == "held" and (tid := body.get("trip")):
            if not any(self.user in g.members and self._may(g, str(tid), "save") for g in self.groups):
                raise ValueError("not a trip of yours")
            return self.pipe.held(self.user, self.may_judge(), None, 0, order="time", trip=str(tid))
        if path == "held":
            return self.pipe.held(self.user, self.may_judge(), body.get("pile"), max(0, int(body.get("skip") or 0)), order=str(body.get("order") or "likely"))
        if path == "review":
            fine, keep = ([UUID(x) for x in body[k]] for k in ("fine", "keep"))
            seen = self.pipe.db.visible_to(self.user, [*fine, *keep])
            fine, keep = ([str(x) for x in v if x in seen] for v in (fine, keep))
            return {"done": self.pipe.review(self.may_judge(), fine, keep, self.user)}
        if path == "build":
            some = []
            if tid := body.get("trip"):
                if not any(self.user in g.members and self._may(g, str(tid), "save") for g in self.groups):
                    raise ValueError("not a trip of yours")
                if self.building is not None and self.building.poll() is None:
                    raise ValueError("photos are being sorted already: please try again in a minute")
                some = ["--trip", str(tid)]
            if self.build_command and (self.building is None or self.building.poll() is not None):
                self.pipe._libraries.clear()
                self.building = subprocess.Popen([*self.build_command, *some], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return self.progress()
        if path == "trip":
            for g in self.groups:
                if self._may(g, str(body["id"]), body["action"]) and self.pipe.decide(str(body["id"]), g.members, body["action"], body.get("title"), body.get("description"), by=self.user, live=body.get("live") is True):
                    return {"trip": self.pipe.trip(str(body["id"]), viewer=self.user)}
            raise ValueError("not an open proposal of yours")
        if path in ("words", "albums"):
            tid = str(body["trip"])
            if not any(self._may(g, tid, "save") for g in self.groups):
                raise ValueError("not a trip of yours")
            if path == "albums":
                if body.get("album"):
                    linked.say(self.pipe, tid, self.user, UUID(str(body["album"])), body.get("linked") is True)
                return {"albums": linked.shown(self.pipe, tid, self.user)}
            return {"words": [{"title": t, "description": d, "by": by and str(by), "until": at.isoformat()} for t, d, by, at in
                              self.pipe.conn.execute("SELECT title, description, said_by, until FROM almanac.trip_words WHERE trip_id=%s ORDER BY id DESC LIMIT 20", (tid,))]}
        if path == "voice":
            p = profile.load(self.pipe.conn, self.user)
            profile.choose_voice(p, str(body.get("voice") or ""), body.get("name"), body.get("prompt"))
            profile.save(self.pipe.conn, self.user, p)
            return self.captions()
        if path == "writing":
            return self.writing(str(body["trip"]), str(body.get("do") or "state"), body.get("note"))
        if path == "live":
            tid = str(body["trip"])
            if not any(self._may(g, tid, "save") for g in self.groups if self.user in g.members):
                raise ValueError("not a trip of yours")
            live.say(self.pipe, tid, body.get("on") is True)
            return {"trip": self.pipe.trip(tid, viewer=self.user)}
        if path == "write":
            return self.write(str(body["trip"]), str(body["voice"]))
        if path == "caption":
            return self.judge(str(body["id"]), int(body["which"]), body.get("verdict"), body.get("better"))
        if path == "stacks":  # of their own photos only
            if type(body.get("on")) is not bool or type(body.get("bursts", False)) is not bool:
                raise ValueError("yes or no")
            self.pipe.stack(self.user, body["on"], body.get("bursts", False))
            return self.stacks()
        if path == "drafts":
            ids, told = ([str(x) for x in body.get(k) or ()] for k in ("tasks", "to"))
            return {"allowed": ask.allow(self.pipe, self.user, ids, told, str(body.get("what")))}
        if path == "quality":
            ask.answer(self.pipe, self.user, str(body["id"]), body.get("answer"), body.get("shown"), body.get("moved"))
            return {"shift": ask.shift(self.pipe.conn, self.user)}
        if path == "health":
            return self.health(again=True)
        raise KeyError(path)


class People:
    """The pages of everybody who may come in: the same for all, each with the eyes of one person."""

    def __init__(self, pipe: Pipeline, access: Access, build: list[str] | None = None, office: Pipeline | None = None, recent=None):
        """office: for the pages about the whole server, on a connection of its own."""
        self.pipe, self.access, self.build, self.office, self.recent = pipe, access, build, office or pipe, recent
        self.tiles = Tiles(pipe.settings.map_url, pipe.settings.data_dir / "map")
        self.lock, self.office_lock, self._made = threading.RLock(), threading.RLock(), {}
        if office is None:
            self.office_lock = self.lock

    def site(self, user: UUID) -> Site:
        with self.lock:
            if user not in self._made:
                site = Site(self.pipe, user, self.build and [*self.build, "--user", str(user)], self.lock)
                site.address = self.access.address
                if site.health() is None:
                    site.health(again=True)
                self._made[user] = site
            return self._made[user]

    def admin(self, user: UUID) -> Admin:
        with self.office_lock:
            return self._made.setdefault(("office", user), Admin(self.office, user, self.recent, self.access, self.office_lock, self.carry))

    def carry(self, user: UUID, path: str, body: dict) -> None:
        """What somebody asked for and a manager approved, done as that person: with their eyes and their credits."""
        if not self.access.may(user):
            raise ValueError("they may not use this page any more")
        with self.lock:
            self.site(user).post(path, body)


SHOWN = ("journeys", "state", "progress", "trips", "sets", "captions", "quality", "stacks")
SAID = ("who", "swap", "views", "company", "person", "readers", "guests", "contact", "testmail", "spots", "photos", "profile", "look", "trip", "health", "held", "review", "build", "caption", "voice", "write", "writing", "live", "quality", "drafts", "stacks", "graph", "tags", "tag", "mark", "picks", "pick", "why", "lend", "faces", "words", "albums", "adding", "day", "score",
        "everyone", "costs", "keys", "size", "immich")
COOKIE, MARK = "almanac", "almanac_away"
WEB = Path(os.environ.get("ALMANAC_WEB") or Path(__file__).parents[3] / "web" / "out")  # the built pages: cd web && npm ci && npm run build
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".txt": "text/plain; charset=utf-8", ".svg": "image/svg+xml",
         ".woff2": "font/woff2", ".ico": "image/x-icon", ".png": "image/png", ".mjs": "text/javascript; charset=utf-8", ".json": "application/json"}
# Nothing is loaded from elsewhere, and nothing can be sent elsewhere. The built pages start with scripts of their own inside.
RULES = ("default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; worker-src 'self' blob:; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")


def place(peer: str, told: list[str], proxy: str | None) -> str:
    """The address somebody comes from. If it is our proxy that asks, then what the proxy added at the very end; what stands before could be made up."""
    def read(text: str):
        text = text.strip()
        if text.startswith("["):  # [address]:port
            text = text[1:].partition("]")[0]
        elif text.count(":") == 1:
            text = text.partition(":")[0]
        ip = ipaddress.ip_address(text.partition("%")[0])
        return getattr(ip, "ipv4_mapped", None) or ip
    try:
        ip = read(peer)
        if proxy and told and (net := ipaddress.ip_network(proxy, strict=False)).version == ip.version and ip in net:
            ip = read(",".join(told).rsplit(",", 1)[-1])
        return str(ipaddress.ip_network((ip, 64), strict=False)) if ip.version == 6 else str(ip)  # one household has a whole /64
    except ValueError:
        return "unknown"


def server(people: People, host: str = "127.0.0.1", port: int = 8766, token: str | None = None, web: Path | None = None, proxy: str | None = None) -> ThreadingHTTPServer:
    """token: a secret address that signs the first person in. Only for a page that listens on this machine alone.

    /api/... answers in JSON, everything else are the built pages."""
    access, root = people.access, (web or WEB).resolve()

    class Handler(BaseHTTPRequestHandler):
        def reply(self, code, kind="text/plain; charset=utf-8", data=b"", keep=False, **more):
            self.send_response(code)
            for k, v in (("Content-Type", kind), ("Content-Length", str(len(data))), ("Cache-Control", "public, max-age=31536000, immutable" if keep else "no-store"),
                         ("Referrer-Policy", "no-referrer"), ("X-Content-Type-Options", "nosniff"), ("X-Frame-Options", "DENY"), *((k.replace("_", "-"), v) for k, v in more.items())):
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(data)

        def cookie(self, name: str = COOKIE) -> str | None:
            try:
                got = SimpleCookie(self.headers.get("Cookie") or "").get(name)
            except CookieError:
                return None
            return got.value if got else None

        def place(self) -> str:
            return place(self.client_address[0], self.headers.get_all("X-Forwarded-For") or [], proxy)

        def safe(self) -> str:
            return "; Secure" if self.headers.get("X-Forwarded-Proto") == "https" or (self.headers.get("Origin") or "").startswith("https:") else ""

        def session(self, fresh: str) -> str:
            return f"{COOKIE}={fresh}; Path=/; HttpOnly; SameSite=Strict; Max-Age={DAYS * 86400}{self.safe()}"

        def onward(self, to: str, *cookies: str):
            """By a page, not a redirect: a strict cookie does not go along on a redirect that began at another site."""
            data = f'<!doctype html><meta http-equiv="refresh" content="0;url={to}"><title>Almanac</title>'.encode()
            self.send_response(200)
            for k, v in (("Content-Type", TYPES[".html"]), ("Content-Length", str(len(data))), ("Cache-Control", "no-store"), ("Referrer-Policy", "no-referrer"), *(("Set-Cookie", c) for c in cookies)):
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(data)

        def built(self, path: str):
            """A file of the built pages. They hold no data of anybody, so scripts and pictures of the page need no login."""
            path = path.rstrip("/")
            for name in (path, f"{path}.html", f"{path}/index.html") if path else ("index.html",):
                file = (root / name).resolve()
                if file.is_relative_to(root) and file.is_file() and file.suffix in TYPES:
                    more = {"Content_Security_Policy": RULES} if file.suffix == ".html" else {}
                    return self.reply(200, TYPES[file.suffix], file.read_bytes(), keep=path.startswith("_next/static/"), **more)
            self.reply(404, data=b"Not here. If the pages were never built: cd web, npm ci, npm run build.")

        def ours(self) -> bool:
            """Did our own page send this? Another site, also one on the same machine, cannot use somebody's login."""
            return urlsplit(self.headers.get("Origin") or "").netloc.casefold() == (self.headers.get("Host") or "").casefold() != ""

        def answer(self, make, lock):
            try:
                with lock:
                    self.reply(200, "application/json", json.dumps(make()).encode())
            except NoAccess as e:
                self.reply(403, data=str(e).encode())
            except (ValueError, KeyError, TypeError, AttributeError) as e:
                self.reply(400, data=str(e).encode())
            except psycopg.Error as e:  # which one says our log, without what was asked for
                print(f"database: {type(e).__name__} {e.sqlstate or ''} at {self.path.split('?')[0].rsplit('/', 1)[-1][:40]}", flush=True)
                self.reply(503, data=b"The database did not answer. Please try again.")

        def do_GET(self):
            path, _, query = self.path.removeprefix("/").partition("?")
            first, _, rest = path.partition("/")
            try:
                if token and "/" in path and secrets.compare_digest(first.encode(), token.encode()):
                    return self.onward("/", self.session(access.open(access.first)))
                if path == "signin/back":
                    try:
                        fresh = access.back(self.cookie(MARK), query)
                    except NoAccess as e:
                        return self.onward("/signin?why=" + quote(str(e)))
                    return self.onward("/", self.session(fresh), f"{MARK}=; Path=/signin; Max-Age=0")
                if path == "api/ways":
                    # a link from another site comes without the strict cookie, so the sign-in page asks from here whether one is signed in already
                    return self.reply(200, "application/json", json.dumps({**access.ways(), "signed_in": access.who(self.cookie()) is not None}).encode())
                user = access.who(self.cookie())
            except NoAccess as e:
                return self.reply(403, data=str(e).encode())
            except psycopg.Error:
                return self.reply(503, data=b"The database did not answer. Please try again.")
            if first != "api":
                if user is None and "." not in path:
                    path = "signin"
                return self.built(path)
            if user is None:
                return self.reply(401, data=b"Please sign in.")
            if rest.startswith("map/"):  # needs nobody's data, so nobody waits for it
                got = people.tiles.get(unquote(rest[4:]))
                return self.reply(200, got[0], got[1]) if got else self.reply(404)
            if rest in SHOWN:
                self.answer(lambda: getattr(people.site(user), rest)(), people.lock)
            elif rest in ("home", "people", "counted", "reach", "usage", "queue", "money"):
                self.answer(lambda: getattr(people.admin(user), rest)(), people.office_lock)
            elif rest.endswith(".jpg"):
                with people.lock:
                    data = people.site(user).picture(rest)
                self.reply(200, "image/webp" if data[8:12] == b"WEBP" else "image/jpeg", data) if data else self.reply(404)
            else:
                self.reply(404)

        def do_HEAD(self):
            """The pages ask this way whether a next page is there, before somebody goes to it. Only for the pages themselves: it opens no session."""
            path = self.path.partition("?")[0].strip("/")
            self.reply(404) if path == "signin/back" or path.partition("/")[0] == "api" else self.built(path)

        def do_POST(self):
            size = self.headers.get("Content-Length") or ""
            if not size.isdecimal() or not 0 < int(size) < 400_000 or not self.ours():
                self.close_connection = True
                return self.reply(403 if size.isdecimal() else 400, data=b"This did not come from the page itself.")
            body = self.rfile.read(int(size))
            first, _, path = self.path.removeprefix("/").partition("/")
            if first != "api":
                return self.reply(404)
            try:
                if path == "signin":
                    said = json.loads(body)
                    return self.reply(200, "application/json", b"{}", Set_Cookie=self.session(access.sign_in(str(said["email"]), str(said["password"]), self.place())))
                if path == "signin/away":
                    url, mark = access.leave(self.headers["Origin"] + "/signin/back", self.place())
                    return self.reply(200, "application/json", json.dumps({"url": url}).encode(), Set_Cookie=f"{MARK}={mark}; Path=/signin; HttpOnly; SameSite=Lax; Max-Age=600{self.safe()}")
                user = access.who(self.cookie())
                if user is None:
                    return self.reply(401, data=b"Please sign in.")
                if path == "signout":
                    access.sign_out(self.cookie())
                    return self.reply(200, "application/json", b"{}", Set_Cookie=f"{COOKIE}=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0")
            except NoAccess as e:
                return self.reply(403, data=str(e).encode())
            except (ValueError, KeyError, TypeError):
                return self.reply(400, data=b"This could not be read.")
            except psycopg.Error:
                return self.reply(503, data=b"The database did not answer. Please try again.")
            if path in ("run", "price", "spending", "start", "access", "again", "credits"):
                self.answer(lambda: people.admin(user).post(path, json.loads(body)), people.office_lock)
            elif path in SAID:
                self.answer(lambda: people.site(user).post(path, json.loads(body)), people.lock)
            else:
                self.reply(404)

        def log_message(self, *args):
            pass

    return ThreadingHTTPServer((host, port), Handler)


def serve(people: People, host: str = "127.0.0.1", port: int = 8766, ready=print, proxy: str | None = None) -> None:
    here = host in ("127.0.0.1", "::1", "localhost")
    token = (os.environ.get("ALMANAC_PAGE_SECRET") or secrets.token_urlsafe(16)) if here else None
    page = server(people, host, port, token, proxy=proxy)
    ready(f"http://{host}:{port}/{token + '/' if token else ''}", flush=True)
    page.serve_forever()
