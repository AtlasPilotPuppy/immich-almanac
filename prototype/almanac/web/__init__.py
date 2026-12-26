"""A local page for one person: library check, setup, quick look before anything is sent, and trips to approve.

The JSON here is what the later web app will speak. This process holds no provider or Immich keys: it only writes
decisions to the almanac schema, and almanac.worker acts on them.
"""
from __future__ import annotations

import hashlib
import json
import re
import secrets
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from uuid import UUID

import psycopg

from almanac import captions, profile, taxonomy
from almanac.jobs import Queue
from almanac.ledger import Ledger
from almanac.pipeline import Pipeline
from almanac.source.paths import map_path

PAGE = Path(__file__).with_name("page.html")
VERSION = 1


class Site:
    """What one person may see and do. Every answer is limited to the groups they belong to."""

    def __init__(self, pipe: Pipeline, user: UUID, build: list[str] | None = None):
        self.build_command, self.building = build, None
        self.pipe, self.user, self.lock = pipe, user, threading.RLock()
        self.names = {str(k): v for k, v in pipe.db.user_names().items()}
        self._groups, self._read, self._recalled = [], 0.0, 0.0
        self.health_file = pipe.settings.data_dir / f"health-{user}.json"

    @property
    def groups(self):
        """Read again every half minute: sharing in Immich can end while the page is open."""
        if time.monotonic() - self._read > 30 or not self._groups:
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
        return {m for m in members if self.pipe.cloud_allowed(m)}

    def sets(self) -> list[dict]:
        rows = self.pipe.conn.execute("""
            SELECT m.id, m.sheet_sha, m.owner_id, m.context, m.upload = 'allowed' AND m.allowed_sha = m.sheet_sha
                     AND m.id IN (SELECT payload->>'moment' FROM almanac.job WHERE kind='detect' AND state IN ('queued','running')), (array_agg(x.trip_id ORDER BY t.kind))[1]
            FROM almanac.moment m JOIN almanac.trip_moment x ON x.moment_id = m.id JOIN almanac.trip t ON t.id = x.trip_id AND %s = ANY(t.members)
            WHERE m.sheet_sha IS NOT NULL AND m.upload <> 'refused' AND m.owner_id = ANY(%s)
              AND NOT EXISTS (SELECT 1 FROM almanac.answer a WHERE a.moment_id = m.id)
            GROUP BY m.id ORDER BY m.starts_at DESC""", (self.user, sorted(self.may_send()))).fetchall()
        ok_to_see = self.pipe.viewable(self.user, [r[0] for r in rows])
        return [{"id": i, "sha": sha, "owner": str(o), "about": c.get("taken", ""), "towns": c.get("towns", []),
                 "allowed": ok, "trip": t} for i, sha, o, c, ok, t in rows if i in ok_to_see]

    def trips(self) -> list[dict]:
        return sorted((t for g in self.groups for t in self.pipe.trips(g.members, g.source)), key=lambda t: t["first"], reverse=True)

    def _written(self):
        """Captions of this person's trips, while every photo behind them can still be opened."""
        ours = {g.members for g in self.groups if g.source != "album"}
        rows = self.pipe.conn.execute("SELECT c.id, c.trip_id, c.part_id, c.kind, c.position, c.photos, c.people, c.card->>'plain', c.sha, c.moments, r.members, "
                                      "r.status <> 'refused', c.sheets FROM almanac.caption c JOIN almanac.trip r ON r.id = c.trip_id WHERE %s = ANY(r.members) "
                                      "ORDER BY r.first_day DESC, c.position, c.kind, c.id", (self.user,)).fetchall()
        can = self.pipe.viewable(self.user, sorted({m for r in rows for m in r[12]}))
        holds = captions.standing(self.pipe.conn, [r[12] for r in rows])
        return [r for r, ok in zip(rows, holds) if ok and set(r[9]) <= set(r[12]) and tuple(sorted(r[10])) in ours and r[11] and set(r[12]) <= can]

    def captions(self) -> dict:
        """What was written, to be judged without being told who wrote it. The outcome is told once every pair is judged."""
        rows, texts = self._written(), {}
        for cid, variant, answer, bad, verdict, better in self.pipe.conn.execute(
                "SELECT caption_id, variant, answer, problems, verdict, better FROM almanac.caption_text WHERE caption_id = ANY(%s) ORDER BY 1, 2", ([r[0] for r in rows],)):
            texts.setdefault(cid, []).append((variant, answer, bad, verdict, better))
        out, score, open_pairs = [], {}, 0
        for cid, trip, part, kind, _, _, people, plain, sha, *_ in rows:
            mine = sorted(texts.get(cid, []), key=lambda x: hashlib.sha256((cid + x[0]).encode()).hexdigest())
            if not mine:
                continue
            open_pairs += len(mine) > 1 and not any(x[4] for x in mine) and not all(x[4] is False for x in mine)
            for v, _, bad, verdict, better in mine:
                s = score.setdefault(f"{kind}: {v}", {"right": 0, "wrong": 0, "dull": 0, "better": 0, "pairs": 0, "refused": 0})
                s["refused"] += bool(bad)
                s["pairs"] += len(mine) > 1 and better is not None
                s["better"] += bool(better)
                if verdict:
                    s[verdict] += 1
            out.append({"id": cid, "trip": trip, "part": part, "kind": kind, "picture": sha is not None, "texts": [
                {"title": captions.named(a.get("title", ""), people), "text": captions.named(a.get("text") or a.get("caption") or "", people) if len(mine) > 1 or not bad else plain,
                 "plain": bool(bad) and len(mine) == 1, "verdict": verdict, "better": better} for _, a, bad, verdict, better in mine]})
        return {"captions": out, "open_pairs": open_pairs, "score": None if open_pairs else score}

    def judge(self, cid: str, which: int, verdict=None, better=None) -> dict:
        """which: the place of the text as shown. better: this one, or with -1 neither."""
        if cid not in {r[0] for r in self._written()}:
            raise ValueError("not a caption of yours")
        c = self.pipe.conn
        shown = sorted((r[0] for r in c.execute("SELECT variant FROM almanac.caption_text WHERE caption_id=%s", (cid,))), key=lambda v: hashlib.sha256((cid + v).encode()).hexdigest())
        if better:
            c.execute("UPDATE almanac.caption_text SET better = variant = %s WHERE caption_id=%s", (shown[which] if 0 <= which < len(shown) else "", cid))
        elif verdict in ("right", "wrong", "dull", None) and 0 <= which < len(shown):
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
        run = self.building.poll() if self.building else 0
        return {"build": "running" if run is None else "failed" if run else "", "detect": queue.counts("detect"), "publish": queue.counts("publish"), "caption": queue.counts("caption"), "budget": s.budget_usd,
                "spent": round(Ledger(self.pipe.conn).spent(), 4), "problem": problem[0] if problem else None}

    def state(self) -> dict:
        s, p = self.pipe.settings, profile.load(self.pipe.conn, self.user)
        own = self.pipe.own([self.user])[0]
        route = self.pipe.route(self.user)
        return {"version": VERSION, "user": str(self.user), "names": self.names, "groups": [
                    {"source": g.source, "members": [str(m) for m in g.members]} for g in self.groups],
                "profile": {k: getattr(p, k) for k in ("hobbies", "own", "household", "apart", "relations", "periods", "route", "places", "done", "consent")},
                "alerts": profile.alerts(p, s, self.pipe.cloud_allowed(self.user)), "consent_default": s.consent_mode.value,
                "activities": taxonomy.activities(own), "facets": taxonomy.facets(own, for_provider=True),
                "routes": {k: {"about": r.about, "models": r.models, "how": r.how, "usd": s.usd_per_set(k)} for k, r in s.routes.items()},
                "providers": self.pipe.recipients(self.may_send()),
                "route": route, "places": p.places or s.places_level, "health": self.health(), "sets": self.sets(),
                "trips": self.trips(), "progress": self.progress()}

    def picture(self, name: str) -> bytes | None:
        """A contact sheet of this person's groups, or the face of someone in their own library."""
        kind, _, key = name.removesuffix(".jpg").partition("/")
        if kind == "people":
            h = self.health() or {"people": {"name_next": []}}
            path = next((x["picture"] for x in h["people"]["name_next"] if x["person"] == key), None)
            path = path and map_path(path, self.pipe.settings.path_map)
            return Path(path).read_bytes() if path and Path(path).is_file() else None
        if kind == "held" and re.fullmatch(r"[0-9a-f-]{36}", key):
            asset = UUID(key)
            row = self.pipe.conn.execute("SELECT m.owner_id FROM almanac.moment_asset a JOIN almanac.moment m ON m.id = a.moment_id "
                                         "WHERE a.asset_id=%s AND a.left_out IN ('maybe private','screenshot','document')", (asset,)).fetchone()
            if not row or row[0] not in self.may_send() or not self.pipe.db.visible_to(self.user, [asset]):
                return None
            path = self.pipe.db.thumbnails([asset])[0]
            path = path and map_path(path, self.pipe.settings.path_map)
            return Path(path).read_bytes() if path and Path(path).is_file() else None
        if kind == "caps":
            row = next((r for r in self._written() if r[0] == key and r[8]), None)
            for file in (self.pipe.sheets / f"cap-{key}.jpg", self.pipe.sheets / f"{row[9][0]}.jpg") if row else ():
                if file.is_file() and hashlib.sha256(data := file.read_bytes()).hexdigest() == row[8]:
                    return data
            return None
        if kind != "sheets" or not re.fullmatch(r"(trip-)?[0-9a-f]{16}", key):
            return None
        c = self.pipe.conn
        if key.startswith("trip-"):
            row = c.execute("SELECT members, cover_sha, cover FROM almanac.trip WHERE id=%s", (key[5:],)).fetchone()
            ok = bool(row) and any(g.members == tuple(sorted(row[0])) for g in self.groups)
            shown = row[2] if row else None
        else:
            row = c.execute("SELECT owner_id, sheet_sha FROM almanac.moment WHERE id=%s", (key,)).fetchone()
            shown = [r[0] for r in c.execute("SELECT asset_id FROM almanac.moment_asset WHERE moment_id=%s AND left_out IS NULL", (key,))]
            ok = bool(row) and row[0] in self.may_send()
        path = self.pipe.sheets / f"{key}.jpg"
        if not ok or not shown or not path.is_file() or not set(shown) <= self.pipe.db.visible_to(self.user, shown):
            return None
        data = path.read_bytes()  # and only the very file that was drawn from those photos
        return data if hashlib.sha256(data).hexdigest() == row[1] else None

    def post(self, path: str, body: dict) -> dict:
        if path == "profile":
            now = profile.load(self.pipe.conn, self.user)
            p = profile.clean({"apart": now.apart, "relations": now.relations, "periods": now.periods} | body, self.pipe.settings)
            profile.save(self.pipe.conn, self.user, p)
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
            return {"queued": self.pipe.look(self.may_send(), allow, refuse, by=self.user, told=told), **self.progress()}
        if path == "held":
            return self.pipe.held(self.user, self.may_send(), body.get("pile"), max(0, int(body.get("skip") or 0)))
        if path == "review":
            fine, keep = ([UUID(x) for x in body[k]] for k in ("fine", "keep"))
            seen = self.pipe.db.visible_to(self.user, [*fine, *keep])
            fine, keep = ([str(x) for x in v if x in seen] for v in (fine, keep))
            return {"done": self.pipe.review(self.may_send(), fine, keep)}
        if path == "build":
            if self.build_command and (self.building is None or self.building.poll() is not None):
                self.pipe._libraries.clear()
                self.building = subprocess.Popen(self.build_command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return self.progress()
        if path == "trip":
            for g in self.groups:
                if self.pipe.decide(str(body["id"]), g.members, body["action"], body.get("title"), body.get("description")):
                    return {"trip": self.pipe.trip(str(body["id"]))}
            raise ValueError("not an open proposal of yours")
        if path == "caption":
            return self.judge(str(body["id"]), int(body["which"]), body.get("verdict"), body.get("better"))
        if path == "health":
            return self.health(again=True)
        raise KeyError(path)


def serve(pipe: Pipeline, user: UUID, port: int = 8766, ready=print, build: list[str] | None = None) -> None:
    site, token = Site(pipe, user, build), secrets.token_urlsafe(16)
    if site.health() is None:
        site.health(again=True)

    class Handler(BaseHTTPRequestHandler):
        def reply(self, code, kind="text/plain", data=b""):
            self.send_response(code)
            for k, v in (("Content-Type", kind), ("Content-Length", str(len(data))), ("Cache-Control", "no-store"),
                         ("Referrer-Policy", "no-referrer"), ("X-Content-Type-Options", "nosniff"), ("X-Frame-Options", "DENY")):
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(data)

        def inside(self):
            got = self.path.split("?")[0].removeprefix("/").split("/", 1)
            ok = len(got) == 2 and secrets.compare_digest(got[0].encode(), token.encode())
            return got[1] if ok else None

        def answer(self, make):
            try:
                with site.lock:
                    self.reply(200, "application/json", json.dumps(make()).encode())
            except (ValueError, KeyError, TypeError, AttributeError) as e:
                self.reply(400, data=str(e).encode())
            except psycopg.Error:
                self.reply(503, data=b"The database did not answer. Please try again.")

        def do_GET(self):
            path = self.inside()
            if path == "":
                self.reply(200, "text/html; charset=utf-8", PAGE.read_bytes())
            elif path in ("state", "progress", "trips", "captions"):
                self.answer(getattr(site, path))
            elif path and path.endswith(".jpg"):
                with site.lock:
                    data = site.picture(path)
                self.reply(200, "image/webp" if data[8:12] == b"WEBP" else "image/jpeg", data) if data else self.reply(404)
            else:
                self.reply(404)

        def do_POST(self):
            size, path = int(self.headers.get("Content-Length") or 0), self.inside()
            if path not in ("profile", "look", "trip", "health", "held", "review", "build", "caption") or not 0 < size < 400_000:
                return self.reply(404)
            body = self.rfile.read(size)
            self.answer(lambda: site.post(path, json.loads(body)))

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    ready(f"http://127.0.0.1:{port}/{token}/", flush=True)
    server.serve_forever()
