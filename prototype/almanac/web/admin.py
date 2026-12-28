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

from almanac import credits, instance, profile, waiting, where, work
from almanac.ledger import Ledger
from almanac.moments import origin
from almanac.quality import score

SYNC = 60  # seconds until a new admin of Immich is noticed
LATE = {"runner": 1800, "worker": 45}  # seconds without a sign of life; the runner may be busy with one large library


class Admin:
    def __init__(self, pipe, user: UUID, recent=None, access=None, lock=None, carry=None):
        """recent: where the older photos end and the new ones begin, as in the settings file; a run may have gone further back since. carry(user, path,
        body): does on somebody's own page what a manager approved."""
        self.file = replace(pipe.settings, date_floor=recent or pipe.settings.date_floor)
        self.pipe, self.user, self.access, self.lock = pipe, user, access, lock or threading.RLock()
        self._people, self._counted, self._facts, self._reach = [], 0.0, None, None
        self.carry, self._synced = carry or (lambda *_: None), 0.0

    def _now(self) -> None:
        self.pipe.settings = instance.over(self.pipe.settings, self.pipe.conn)
        if not self._synced or time.monotonic() - self._synced > SYNC:
            credits.sync(self.pipe.conn, self.pipe.db, self.access.first if self.access else self.user)
            self._synced = time.monotonic()

    def _money(self) -> dict:
        """left: what this person can still spend, whatever ends it."""
        c, s, me = self.pipe.conn, self.pipe.settings, self.user
        all_, mine = max(0.0, s.budget_usd - Ledger(c).spent()), credits.left(c, me)
        given, each, wants = c.execute("SELECT (SELECT COALESCE(sum(usd),0) FROM almanac.credit WHERE user_id=%s)::float, monthly::float, mails FROM almanac.money WHERE user_id=%s", (me, me)).fetchone()
        waits = c.execute("SELECT count(*) FROM almanac.request WHERE state='open' AND (%s OR user_id=%s)", (mine is None, me)).fetchone()[0]
        trip = credits.per_trip(c)
        out = {"manager": mine is None, "names": credits.names_managers(c, me), "left": all_ if mine is None else min(all_, mine), "given": given, "monthly": each, "mails": wants, "requests": waits, "trips": int((all_ if mine is None else min(all_, mine)) / trip) if trip else None}
        return out if mine is not None else {**out, "aside": credits.aside(c)}

    def money(self) -> dict:
        """Everybody's pool for managers, for others only their own; and what happened to it, newest first."""
        self._now()
        c, names, boss = self.pipe.conn, self.pipe.db.user_names(), credits.manages(self.pipe.conn, self.user)
        may = {UUID(u) for u in self.access.allowed()} if self.access else set(names)
        spent = dict(c.execute("SELECT payer, sum(cost_usd)::float FROM almanac.model_call WHERE payer IS NOT NULL GROUP BY 1").fetchall())
        given = dict(c.execute("SELECT user_id, sum(usd)::float FROM almanac.credit GROUP BY 1").fetchall())
        rows = [{"id": str(u), "name": names[u], "may": u in may, "manager": immich or manages, "always": immich, "mails": wants, "monthly": float(monthly), "given": given.get(u, 0.0), "spent": spent.get(u, 0.0), "left": credits.left(c, u)}
                for u, immich, manages, wants, monthly in c.execute("SELECT user_id, immich, manages, mails, monthly FROM almanac.money").fetchall() if u in names and (boss or u == self.user)]
        said = [{"user": str(u), "name": names.get(u, "Somebody who has left"), "usd": float(x), "why": why, "by": names.get(by), "note": note, "at": at.isoformat()}
                for u, x, why, by, note, at in c.execute("SELECT user_id, usd, why, by, note, at FROM almanac.credit WHERE %s OR user_id=%s ORDER BY id DESC LIMIT 100", (boss, self.user)).fetchall()]
        itself = c.execute("SELECT COALESCE(sum(cost_usd),0)::float FROM almanac.model_call m JOIN almanac.work w ON w.id = m.work_id WHERE w.asked_by IS NULL").fetchone()[0]
        old = c.execute("SELECT COALESCE(sum(cost_usd),0)::float FROM almanac.model_call m LEFT JOIN almanac.work w ON w.id = m.work_id WHERE m.payer IS NULL AND (w.id IS NULL OR w.asked_by IS NOT NULL)").fetchone()[0]
        return {"people": sorted(rows, key=lambda r: (not r["may"], r["name"].casefold())), "said": said, "requests": self._requests(boss), **({"itself": itself, "before": old} if boss else {})}

    def _requests(self, boss: bool) -> list[dict]:
        """The title of a trip only for who was on it."""
        c, names, out = self.pipe.conn, self.pipe.db.user_names(), []
        for r in credits.requests(c, None if boss else self.user):
            what, _, about = r["key"].partition(":")
            run = work.get(c, int(about)) if what == "run" else None
            trip = c.execute("SELECT title FROM almanac.trip WHERE id=%s AND %s = ANY(members)", (about, self.user)).fetchone() if what in ("write", "score") else None
            out.append({"id": r["id"], "user": str(r["user_id"]), "name": names.get(r["user_id"], "Somebody who has left"), "what": what, "usd": float(r["usd"]), "missing": credits.missing(c, r) if r["state"] == "open" else None, "note": r["note"], "state": r["state"],
                        "by": names.get(r["answered_by"]), "answer": r["answer"], "problem": r["problem"], "at": r["asked_at"].isoformat(), "answered": r["answered_at"] and r["answered_at"].isoformat(), "trip": trip and {"id": about, "title": trip[0]}, "n": r["body"].get("n"),
                        "run": run and {"id": run["id"], "since": run["since"].isoformat(), "until": run["until"] and run["until"].isoformat(), "people": [names.get(p, "?") for p in run["people"]], "steps": run["steps"], "photos": next((x["n"] for x in (run["done"].get("price") or {}).get("rows", ()) if x["key"] == "score"), 0), "trips": (run["done"].get("price") or {}).get("trips")}})
        return out

    def _boss(self) -> None:
        if not credits.manages(self.pipe.conn, self.user):
            raise ValueError("only a manager can do that")

    def _credits(self, do: str, body: dict) -> None:
        c, me, names = self.pipe.conn, self.user, self.pipe.db.user_names()
        if do == "ask":
            credits.ask(c, me, "credits", body.get("usd"), note=body.get("note"))
        elif do == "withdraw":
            key = credits.withdraw(c, me, int(body["id"]))
            if key.startswith("run:"):
                work.answered(self.pipe, int(key[4:]), False)
        elif do == "mails":
            credits.mails(c, me, UUID(str(body["user"])), body.get("on"))
        elif do == "manage":
            if (who := UUID(str(body["user"]))) not in names:
                raise ValueError("choose somebody who has an account in Immich")
            credits.name_manager(c, me, who, body.get("on"))
        elif do == "give":
            self._boss()
            who = [UUID(str(u)) for u in body["users"]]
            if not set(who) <= set(names) or any(credits.manages(c, u) for u in who):
                raise ValueError("choose people who do not manage")
            credits.give(c, me, who, body.get("usd"), body.get("note"), body.get("monthly"))
        elif do == "answer":
            r = credits.answer(c, me, int(body["id"]), body.get("yes"), body.get("usd"), body.get("note"))
            what, _, about = r["key"].partition(":")
            problem = work.answered(self.pipe, int(about), body["yes"]) if what == "run" else None
            if body["yes"] and what in ("write", "score"):
                try:
                    self.carry(r["user_id"], r["body"]["path"], r["body"]["body"])
                except ValueError as e:
                    problem = str(e)
            if problem:
                c.execute("UPDATE almanac.request SET problem=%s WHERE id=%s", (problem[:300], r["id"]))
        else:
            raise ValueError("unknown request")

    def home(self) -> dict:
        self._now()
        c, s = self.pipe.conn, self.pipe.settings
        seen = {n: (about, age) for n, about, age in c.execute("SELECT name, about, extract(epoch FROM now() - at)::float FROM almanac.alive")}
        services = {n: {"ok": n in seen and seen[n][1] < late, "ago": round(seen[n][1]) if n in seen else None, **(seen[n][0] if n in seen else {})} for n, late in LATE.items()}
        month = float(c.execute("SELECT COALESCE(sum(cost_usd),0) FROM almanac.model_call WHERE created_at > now() - interval '30 days'").fetchone()[0])
        return {"user": str(self.user), "name": self.pipe.db.user_names().get(self.user, ""), "access": self.access and {"first": str(self.access.first), "allowed": self.access.allowed()}, "recent": instance.recent(self.file, c).isoformat(), "runs": work.shown(self.pipe, user=self.user), "money": self._money(), "budget_monthly": s.budget_monthly, "choose": [str(u) for u in work.may_choose(self.pipe, self.user)], "services": services, "spent": Ledger(c).spent(), "month": month, "budget": s.budget_usd, "auto": s.auto,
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
        """What was spent, by day, step and model; for who does not manage, what they paid for."""
        self._now()
        c, s = self.pipe.conn, self.pipe.settings
        known = {m.id: (k, m.provider) for k, m in s.models.items()}
        step = {"score": "score", "critic": "score", "detect": "label"}
        rows = c.execute("SELECT date(created_at), tier, model, count(*), sum(cost_usd), sum(input_tokens), sum(cached_tokens), sum(output_tokens), count(*) FILTER (WHERE status = 'failed') "
                         "FROM almanac.model_call WHERE created_at > now() - interval '400 days' AND (%s OR payer=%s) GROUP BY 1, 2, 3 ORDER BY 1, 2, 3", (credits.manages(c, self.user), self.user)).fetchall()
        scores = {str(n): k for n, k in c.execute("SELECT round((draft->>'score')::numeric)::int, count(*) FROM almanac.photo_score WHERE draft ? 'score' GROUP BY 1")}
        return {"budget": s.budget_usd, "spent": Ledger(c).spent(), "scores": scores, "rows": [
            {"day": d.isoformat(), "step": step.get(t, "write"), "tier": t, "model": known.get(m, (m.rsplit("/", 1)[-1], ""))[0], "provider": known.get(m, ("", "other"))[1], "calls": n, "usd": float(u or 0),
             "read": int(i or 0), "cached": int(k or 0), "wrote": int(o or 0), "failed": f} for d, t, m, n, u, i, k, o, f in rows]}

    def post(self, path: str, body: dict) -> dict:
        self._now()
        c = self.pipe.conn
        if path == "price":
            return work.price(self.pipe, work.scope(self.pipe, body, self.user))
        if path == "run":
            do = body.get("do")
            if do != "new":
                run = work.get(c, int(body["id"]))
                if not run or run["asked_by"] != self.user and not credits.manages(c, self.user):
                    raise ValueError("only whoever started this run, or a manager, can do that")
                if do == "front":
                    self._boss()
            if do == "new":
                work.new(self.pipe, self.user, body["scope"])
            elif do == "go":
                work.go(self.pipe, int(body["id"]), body.get("limit"), [str(x) for x in body.get("to") or ()], body.get("at"))
            elif do == "ask":
                work.ask(self.pipe, int(body["id"]), body.get("limit"), [str(x) for x in body.get("to") or ()], body.get("note"))
            else:
                work.change(self.pipe, int(body["id"]), str(do), body.get("limit"))
            return self.home()
        if path == "again":
            waiting.again(self.pipe, str(body.get("kind")), str(body.get("state")))
            return self.queue()
        if path == "credits":
            self._credits(str(body.get("do")), body)
            return {"money": self.money(), "home": self.home()}
        if path == "spending":
            self._boss()
            instance.spending(c, self.pipe.settings, self.user, body, self._to())
            return self.home()
        if path == "start":
            self._boss()
            instance.begin(c, self.pipe.settings, self.user, body.get("start"))
            self._people = []
            return self.home()
        if path == "access" and self.access:
            self.access.allow(self.user, UUID(body["user"]), body.get("yes"))
            return self.home()
        raise KeyError(path)
