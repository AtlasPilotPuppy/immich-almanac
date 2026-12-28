"""What an admin sees and does for the whole server: runs, money, the processes behind the page, and how far each library is. Counts only,
never a picture: photos of others stay with them. It has a database connection of its own, so that it answers while a long question of the
other pages is being worked on."""
from __future__ import annotations

import threading
import time
from collections import Counter
from dataclasses import replace
from datetime import date
from uuid import UUID

from almanac import instance, profile, waiting, where, work
from almanac.ledger import Ledger
from almanac.moments import origin
from almanac.quality import score

LATE = {"runner": 1800, "worker": 45}  # seconds without a sign of life; the runner may be busy with one large library


class Admin:
    def __init__(self, pipe, user: UUID, recent=None, access=None, lock=None):
        """recent: where the older photos end and the new ones begin, as in the settings file; a run may have gone further back since."""
        self.file = replace(pipe.settings, date_floor=recent or pipe.settings.date_floor)
        self.pipe, self.user, self.access, self.lock = pipe, user, access, lock or threading.RLock()
        self._people, self._counted, self._facts, self._reach = [], 0.0, None, None

    def _now(self) -> None:
        self.pipe.settings = instance.over(self.pipe.settings, self.pipe.conn)

    def home(self) -> dict:
        self._now()
        c, s = self.pipe.conn, self.pipe.settings
        seen = {n: (about, age) for n, about, age in c.execute("SELECT name, about, extract(epoch FROM now() - at)::float FROM almanac.alive")}
        services = {n: {"ok": n in seen and seen[n][1] < late, "ago": round(seen[n][1]) if n in seen else None, **(seen[n][0] if n in seen else {})} for n, late in LATE.items()}
        month = float(c.execute("SELECT COALESCE(sum(cost_usd),0) FROM almanac.model_call WHERE created_at > now() - interval '30 days'").fetchone()[0])
        return {"user": str(self.user), "name": self.pipe.db.user_names().get(self.user, ""), "access": self.access and {"first": str(self.access.first), "allowed": self.access.allowed()}, "recent": instance.recent(self.file, c).isoformat(), "runs": work.shown(self.pipe), "services": services, "spent": Ledger(c).spent(), "month": month, "budget": s.budget_usd, "auto": s.auto,
                "look_first": s.look_first, "names": s.names_level == "names", "scoring": bool(s.score_all), "cloud": s.consent_mode.value == "opt_out", "to": self._to(), "needed": sorted({s.models[m].provider for m in self._models()})}

    def _models(self) -> set[str]:
        s = self.pipe.settings
        return {*score.judges(s), *(s.routes[s.default_route].models if s.default_route else ()), *(m for v in s.writers.values() for m in v[:1]), *([s.judge] if s.judge else [])}

    def _to(self) -> list[str]:
        return work.to(self.pipe, {"steps": list(work.STEPS), "people": list(self.pipe.db.user_names())})

    def people(self) -> list[dict]:
        """How far each library is. Counted again every minute at most."""
        self._now()
        if self._people and time.monotonic() - self._counted < 60:
            return self._people
        c, s, out = self.pipe.conn, self.pipe.settings, []
        rows = lambda q: dict((r[0], r[1:]) for r in c.execute(q).fetchall())
        kept = rows("SELECT m.owner_id, count(*) FILTER (WHERE a.left_out IS NULL AND a.behind IS NULL) FROM almanac.moment m JOIN almanac.moment_asset a ON a.moment_id = m.id GROUP BY 1")
        trips = rows("SELECT u, count(*) FROM almanac.trip, unnest(members) u WHERE parent IS NULL AND source <> 'album' AND status <> 'refused' GROUP BY 1")
        scored = rows("SELECT owner_id, count(*) FROM almanac.photo_score WHERE draft IS NOT NULL GROUP BY 1")
        labelled = rows("SELECT owner_id, count(DISTINCT m.id) FROM almanac.moment m JOIN almanac.answer a ON a.moment_id = m.id GROUP BY 1")
        sorted_ = rows("SELECT user_id, at, since FROM almanac.watched")
        all_ = self.pipe.db.years()
        # Whole phones were copied in one go, and Immich dates those photos by the copy. Counted in the year they are from, as far as a name tells.
        taken, copied, unknown = {u: Counter(y) for u, y in all_.items()}, Counter(), Counter()
        for u, had, file, folder in self.pipe.db.file_dates([a for a, in c.execute("SELECT asset_id FROM almanac.moment_asset WHERE left_out=%s", (origin.MISDATED,))]):
            copied[u] += 1
            taken[u][had] -= 1
            if (year := origin.real_year(file, folder)):
                taken[u][year] += 1
            else:
                unknown[u] += 1
        for u, name in self.pipe.db.user_names().items():
            years = all_.get(u, {})
            me = profile.load(c, u)
            out.append({"id": str(u), "name": name, "years": years, "taken": {y: n for y, n in sorted(taken.get(u, {}).items()) if n > 0}, "copied": copied[u], "undated": unknown[u], "images": sum(years.values()), "kept": kept.get(u, (0,))[0], "trips": trips.get(u, (0,))[0], "scored": scored.get(u, (0,))[0],
                        "labelled": labelled.get(u, (0,))[0], "sorted": sorted_[u][0].isoformat() if u in sorted_ else None, "since": sorted_[u][1].isoformat() if u in sorted_ and sorted_[u][1] else None,
                        "cloud": self.pipe.cloud_allowed(u), "said": me.consent is not None, "partners": [str(x) for x in self.pipe.pool_members(u) if x != u]})
        self._people, self._counted = sorted(out, key=lambda p: -p["images"]), time.monotonic()
        return self._people

    def counted(self) -> dict:
        """Photos of each person and year by what is known of them. Counted again every ten minutes at most."""
        self._now()
        if self._facts is None or time.monotonic() - self._facts[0] > where.KEPT:
            self._facts = time.monotonic(), where.counted(self.pipe)
        return self._facts[1]

    def reach(self) -> dict:
        """What became of every photo of this server, each counted once, and what there is still to send and to pay. Most of them never go anywhere, so
        the price of all is not the price of those that went times all."""
        self._now()
        if self._reach and time.monotonic() - self._reach[0] < where.KEPT:
            return self._reach[1]
        c, s, who = self.pipe.conn, self.pipe.settings, list(self.pipe.db.user_names())
        n = Counter(dict(c.execute(
            "SELECT CASE WHEN EXISTS (SELECT 1 FROM almanac.photo_score p WHERE p.asset_id = a.asset_id AND p.draft IS NOT NULL) THEN 'sent' WHEN a.left_out IN ('maybe private','kept private') THEN 'private' "
            "WHEN a.left_out = %s THEN 'misdated' WHEN a.left_out IS NOT NULL THEN 'no_memory' WHEN a.behind IS NOT NULL THEN 'repeat' "
            "WHEN EXISTS (SELECT 1 FROM almanac.trip_asset x JOIN almanac.trip t ON t.id = x.trip_id WHERE x.asset_id = a.asset_id AND t.status <> 'refused') THEN 'weak' ELSE 'ordinary' END, count(*) "
            "FROM almanac.moment_asset a GROUP BY 1", (origin.MISDATED,)).fetchall()))
        images, done, floor = sum(sum(y.values()) for y in self.pipe.db.years().values()), sum(n.values()), s.date_floor
        run = {"since": floor, "until": None, "people": who, "steps": list(work.STEPS)}
        left, first = work.price(self.pipe, run), date(1800, 1, 1)
        old = work.price(self.pipe, {**run, "since": first, "until": floor})
        score_ = lambda p: next((r["n"] for r in p["rows"] if r["key"] == "score"), 0)
        n["to_send"] = min(n["weak"], score_(left))
        n["weak"] -= n["to_send"]
        n["older"] = min(images - done, old["images"])
        n["rest"] = images - done - n["older"]
        out = {"images": images, "sorted": done, "since": floor.isoformat(), "n": {k: v for k, v in n.items() if v}, "usd": left["usd"], "older": {"send": score_(old), "usd": old["usd"]}}
        self._reach = time.monotonic(), out
        return out

    def queue(self) -> dict:
        return waiting.shown(self.pipe, self.pipe.db.is_admin(self.user))

    def usage(self) -> dict:
        """What was spent, by day, step and model, and by run."""
        self._now()
        c, s = self.pipe.conn, self.pipe.settings
        known = {m.id: (k, m.provider) for k, m in s.models.items()}
        step = {"score": "score", "critic": "score", "detect": "label"}
        rows = c.execute("SELECT date(created_at), tier, model, count(*), sum(cost_usd), sum(input_tokens), sum(cached_tokens), sum(output_tokens), count(*) FILTER (WHERE status = 'failed') "
                         "FROM almanac.model_call WHERE created_at > now() - interval '400 days' GROUP BY 1, 2, 3 ORDER BY 1, 2, 3").fetchall()
        scores = {str(n): k for n, k in c.execute("SELECT round((draft->>'score')::numeric)::int, count(*) FROM almanac.photo_score WHERE draft ? 'score' GROUP BY 1")}
        return {"budget": s.budget_usd, "spent": Ledger(c).spent(), "scores": scores, "rows": [
            {"day": d.isoformat(), "step": step.get(t, "write"), "tier": t, "model": known.get(m, (m.rsplit("/", 1)[-1], ""))[0], "provider": known.get(m, ("", "other"))[1], "calls": n, "usd": float(u or 0),
             "read": int(i or 0), "cached": int(k or 0), "wrote": int(o or 0), "failed": f} for d, t, m, n, u, i, k, o, f in rows]}

    def post(self, path: str, body: dict) -> dict:
        self._now()
        c = self.pipe.conn
        if path == "price":
            return work.price(self.pipe, work.scope(self.pipe, body))
        if path == "run":
            do = body.get("do")
            if do == "new":
                work.new(self.pipe, self.user, body["scope"])
            elif do == "go":
                work.go(self.pipe, int(body["id"]), body.get("limit"), [str(x) for x in body.get("to") or ()], body.get("at"))
            else:
                work.change(self.pipe, int(body["id"]), str(do), body.get("limit"))
            return self.home()
        if path == "again":
            waiting.again(self.pipe, str(body.get("kind")), str(body.get("state")))
            return self.queue()
        if path == "spending":
            instance.spending(c, self.pipe.settings, self.user, body, self._to())
            return self.home()
        if path == "start":
            instance.begin(c, self.pipe.settings, self.user, body.get("start"))
            self._people = []
            return self.home()
        if path == "access" and self.access:
            self.access.allow(self.user, UUID(body["user"]), body.get("yes"))
            return self.home()
        raise KeyError(path)
