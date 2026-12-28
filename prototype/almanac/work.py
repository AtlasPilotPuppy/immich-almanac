"""A piece of work an admin asks for on the page: which trips, of whom, which steps, and how much it may cost.

    sorting   the runner sorts the libraries. Free, nothing leaves the server
    ready     the price is on the page. Nothing is sent before an admin says so
    sending   the worker may take its jobs, up to the limit in USD
    paused    by an admin, or because the limit is reached
    done, stopped

One at a time. The page only writes here; `tick`, called by the runner (almanac.watch), does the rest. The worker takes a job that belongs
to a piece of work only while that is being sent, and the ledger holds every call to its limit."""
from __future__ import annotations

import time
from collections import Counter
from datetime import date, datetime, timedelta
from uuid import UUID

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from almanac import captions, compose, costs, instance, lend, profile
from almanac.publish import albums

from almanac.ledger import LIMIT, Ledger
from almanac.moments import describe
from almanac.quality import score

EPOCH = date(1970, 1, 1)
STEPS = ("score", "label", "write")
OPEN = ("sorting", "ready", "sending", "paused")
KINDS = {"score": ("score",), "label": ("detect",), "write": ("caption", "weigh")}
MANY = 20   # so many failures, and more than successes: something is wrong, so the run pauses
FAILS = 5   # so many trips that cannot be prepared, and more than a tenth: the run pauses too
CHECK = 60  # seconds between two looks at whether what waits may still be sent
# How many there are for each image, where no library is sorted yet to count in: measured on two, see docs/costs.md.
SHARES = {"score": 0.117, "label": 0.0113, "occasion": 0.0113, "photo_top": 0.0038, "photo": 0.0034, "album_top": 0.0017, "album": 0.0013}


def current(conn) -> dict | None:
    return conn.cursor(row_factory=dict_row).execute("SELECT * FROM almanac.work WHERE state = ANY(%s)", (list(OPEN),)).fetchone()


def sending(conn) -> int | None:
    row = conn.execute("SELECT id FROM almanac.work WHERE state='sending'").fetchone()
    return row[0] if row else None


def spent(conn, wid: int) -> float:
    return float(conn.execute("SELECT COALESCE(sum(cost_usd),0) FROM almanac.model_call WHERE work_id=%s", (wid,)).fetchone()[0])


# --- what an admin asks for ------------------------------------------------------------------------------------

def scope(pipe, body: dict) -> dict:
    """What came from the page, checked."""
    since, until = (date.fromisoformat(body[k]) if body.get(k) else None for k in ("since", "until"))
    known = set(pipe.db.user_names())
    people = sorted({UUID(str(x)) for x in body["people"]})
    steps = [s for s in STEPS if s in body["steps"]]
    if not since or until and until <= since:
        raise ValueError("the period ends before it begins")
    if not people or not set(people) <= known:
        raise ValueError("choose at least one person")
    if len(steps) != len(set(body["steps"])) or body.get("way", "now") not in ("now", "later") or type(body.get("look")) is not bool:
        raise ValueError("unknown choice")
    return {"since": since, "until": until, "people": people, "steps": steps, "way": body.get("way", "now"), "look": body["look"]}


def new(pipe, by: UUID | None, body: dict) -> int:
    what = scope(pipe, body)
    if what["way"] != "now":
        raise ValueError("sending by tomorrow is not built yet")
    with pipe.conn.transaction():
        if current(pipe.conn):
            raise ValueError("there is an open run already: finish or stop it first")
        if what["since"] < pipe.settings.date_floor:
            instance.put(pipe.conn, by, since=what["since"].isoformat())
        return pipe.conn.execute("INSERT INTO almanac.work (asked_by, since, until, people, steps, way, look) VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING id",
                                 (by, *(what[k] for k in ("since", "until", "people", "steps", "way", "look")))).fetchone()[0]


def go(pipe, wid: int, limit: float, told: list[str], at: str | None = None) -> None:
    """An admin's yes: to these providers, up to this much. at: not before this moment."""
    when = datetime.fromisoformat(at) if at else None
    if when and (when.tzinfo is None or not when < datetime.now(when.tzinfo) + timedelta(days=30)):
        raise ValueError("a time within the next 30 days")
    run = _of(pipe.conn, wid, "ready")
    if set(to(pipe, run)) != set(told):
        raise ValueError("who gets the pictures has changed: please load the page again")
    _limit(pipe, run, limit)
    if when:
        pipe.conn.execute("UPDATE almanac.work SET starts_at=%s, told=%s, problem=NULL WHERE id=%s AND state='ready'", (when, sorted(told), wid))
        return
    pipe.conn.execute("UPDATE almanac.work SET state='sending', went_at=now(), starts_at=NULL, told=%s, problem=NULL WHERE id=%s AND state='ready'", (sorted(told), wid))


def _limit(pipe, run: dict, limit) -> None:
    if type(limit) not in (int, float) or not 0 < limit < 10000:
        raise ValueError("the limit is an amount in USD")
    if limit < spent(pipe.conn, run["id"]):
        raise ValueError("more than that is spent already")
    pipe.conn.execute("UPDATE almanac.work SET limit_usd=%s WHERE id=%s", (limit, run["id"]))


def change(pipe, wid: int, do: str, limit=None) -> None:
    """pause, resume (with a new limit if there is one), stop, retry what failed, or go on without the sheets nobody has looked at."""
    c = pipe.conn
    if do == "pause":
        _of(c, wid, "sending")
        c.execute("UPDATE almanac.work SET state='paused', problem=NULL WHERE id=%s AND state='sending'", (wid,))
    elif do == "resume":
        run = _of(c, wid, "paused")
        if limit is not None:
            _limit(pipe, run, limit)
        c.execute("UPDATE almanac.job SET run_after=now(), last_error=NULL WHERE work_id=%s AND state='queued'", (wid,))
        if run["problem"] == "most answers failed":
            _note(c, run, insist=True)
        c.execute("UPDATE almanac.work SET state='sending', problem=NULL WHERE id=%s AND state='paused'", (wid,))
    elif do == "retry":
        _of(c, wid, "sending", "paused")
        c.execute("UPDATE almanac.job SET state='queued', attempts=0, run_after=now(), last_error=NULL WHERE work_id=%s AND state='dead'", (wid,))
    elif do == "go on":
        run = _of(c, wid, "sending")
        _note(c, run, unlooked=True)
    elif do == "stop":
        _of(c, wid, *OPEN)
        with c.transaction():
            c.execute("UPDATE almanac.work SET state='stopped', ended_at=now() WHERE id=%s", (wid,))
            left = c.execute("UPDATE almanac.job SET state='dead', last_error='stopped on the page' WHERE work_id=%s AND state='queued' RETURNING kind, payload", (wid,)).fetchall()
            score.drop(pipe, [UUID(p["photo"]) for kind, p in left if kind == "score"])
            _unlook(c, [m for m, in c.execute("SELECT DISTINCT payload->>'moment' FROM almanac.job WHERE work_id=%s AND kind='detect' AND state <> 'done'", (wid,))])
    else:
        raise ValueError("unknown action")


def _of(conn, wid: int, *states: str) -> dict:
    run = current(conn)
    if not run or run["id"] != wid or run["state"] not in states:
        raise ValueError("this run has moved on: please look again")
    return run


def _note(conn, run: dict, **said) -> None:
    run["done"] = {**run["done"], **said}
    conn.execute("UPDATE almanac.work SET done = done || %s WHERE id=%s", (Jsonb(said), run["id"]))


# --- the price --------------------------------------------------------------------------------------------------

def to(pipe, run: dict) -> list[str]:
    """Every provider that would get something in this run."""
    s, out = pipe.settings, set()
    if "score" in run["steps"]:
        out |= set(score.to(s))
    if "label" in run["steps"]:
        out |= {s.models[m].provider for o in run["people"] if (r := pipe.route(o)) for m in s.routes[r].models}
    if "write" in run["steps"]:
        out |= {s.models[m].provider for m in {*(m for v in s.writers.values() for m in v[:1]), *([s.judge] if s.judge else [])}}
    return sorted(out)


def roots(conn, run: dict) -> list[str]:
    """The trips it is about, newest first, also those whose album is made: those that began in the period, with somebody of these people on them."""
    return [t for t, in conn.execute("SELECT id FROM almanac.trip WHERE parent IS NULL AND source <> 'album' AND status <> 'refused' AND members && %s::uuid[] AND first_day >= %s "
                                     "AND (%s::date IS NULL OR first_day < %s) ORDER BY first_day DESC, id", (run["people"], run["since"], run["until"], run["until"]))]


def under_way(conn, trips: list[str]) -> set[str]:
    return {t for t, in conn.execute("SELECT id FROM almanac.trip WHERE id = ANY(%s) AND open_until >= current_date", (list(trips),))}


SETS = """FROM almanac.moment m WHERE m.owner_id = ANY(%s) AND m.upload <> 'refused' AND COALESCE((m.context->>'pictures')::int, (m.context->>'photos')::int) >= %s
          AND EXISTS (SELECT 1 FROM almanac.trip_moment x WHERE x.moment_id = m.id AND NOT x.late AND x.trip_id = ANY(%s))"""
# As detect.current has it: a model's answer about other photos than the set has now counts for nothing, so the set is asked about again.
UNSEEN = """ AND NOT EXISTS (SELECT 1 FROM almanac.answer a, LATERAL (SELECT ARRAY(SELECT x.asset_id FROM almanac.moment_asset x WHERE x.moment_id = a.moment_id AND x.left_out IS NULL) AS now) s
             WHERE a.moment_id = m.id AND (a.source='person' OR cardinality(a.photos) > 0 AND a.photos <@ s.now AND s.now <@ a.photos))"""


def unlabelled(pipe, trips: list[str], who) -> int:
    """How many occasions of these trips no model has labelled yet: nothing can be written about them."""
    from almanac.pipeline import ENOUGH
    return pipe.conn.execute(f"SELECT count(*) {SETS}{UNSEEN}", (list(who), ENOUGH, trips)).fetchone()[0]


def price(pipe, run: dict, exact: bool = False) -> dict:
    """What there is still to do, and what it costs: now, and if one could wait until tomorrow. Counted where a library is sorted that far
    back, else worked out from the number of images. exact: leave out photos that look like another one, as the run itself will."""
    from almanac.pipeline import ENOUGH
    c, s, who = pipe.conn, pipe.settings, run["people"]
    far = dict(c.execute("SELECT user_id, since FROM almanac.watched WHERE user_id = ANY(%s)", (who,)).fetchall())
    ready = [u for u in who if far.get(u) and far[u] <= run["since"]]
    images = {u: pipe.db.count(u, run["since"], run["until"]) for u in who}
    trips, n = roots(c, {**run, "people": ready}), dict.fromkeys(SHARES, 0)
    if exact:
        n["score"] = sum(len(score.waiting(pipe, u, trips, owners={u})) for u in ready)
    else:
        n["score"] = c.execute("SELECT count(DISTINCT a.asset_id) FROM almanac.trip_asset a JOIN almanac.moment_asset x USING (asset_id) JOIN almanac.moment m ON m.id = x.moment_id WHERE a.trip_id = ANY(%s) "
                               "AND m.owner_id = ANY(%s) AND x.left_out IS NULL AND (a.value IS NULL OR a.value >= %s) AND NOT EXISTS (SELECT 1 FROM almanac.photo_score s WHERE s.asset_id = a.asset_id AND "
                               "(s.draft IS NOT NULL OR s.stopped_by IS NOT NULL)) AND NOT EXISTS (SELECT 1 FROM almanac.photo_mark k WHERE k.asset_id = a.asset_id AND k.said ? 'keep')",
                               (trips, ready, score.choose.RULES["send"])).fetchone()[0]
    sets, unseen = ({m for m, in c.execute(f"SELECT m.id {SETS}{more}", (ready, ENOUGH, trips))} for more in ("", UNSEEN))
    n["label"] = len(unseen)
    texts = c.execute("SELECT c.trip_id, c.kind, c.sheets, c.moments FROM almanac.caption c WHERE c.trip_id = ANY(%s) AND EXISTS (SELECT 1 FROM almanac.caption_text t WHERE t.caption_id = c.id)", (trips,)).fetchall()
    # Texts from a sheet that was drawn anew since are written again.
    stand = [x for x, stands in zip(texts, captions.standing(c, [x[2] for x in texts])) if stands]
    wrote = Counter((t, k) for t, k, *_ in stand)
    n["occasion"] = len(sets - {m for _, k, _, moments in stand if k == "occasion" for m in moments})
    parts = dict(c.execute("SELECT parent, count(*) FROM almanac.trip WHERE parent = ANY(%s) GROUP BY 1", (trips,)).fetchall())
    going = under_way(c, trips)  # key pictures and album texts wait until a trip is over
    for t in set(trips) - going:
        many, _, top = compose.keys(compose.special(c, t), s)
        n["photo_top" if top else "photo"] += max(0, many - wrote.get((t, "photo"), 0))
        n["album_top" if top else "album"] += max(0, parts.get(t, 0) + 1 - wrote.get((t, "album"), 0))
    guess = sum(images[u] for u in who if u not in ready)
    n = {k: v + round(guess * SHARES[k]) for k, v in n.items()}
    rows, w = [], s.writers

    def add(step, what, k, model, each, of):
        if n[k] and model:
            rows.append({"key": k, "step": step, "what": what, "by": model if isinstance(model, str) else " and ".join(model), "n": n[k], "of": of, "usd": n[k] * each,
                         "later": n[k] * each * (s.models[model].batch if isinstance(model, str) else 1.0)})
    if "score" in run["steps"] and score.judges(s):
        add("score", "Score photos", "score", score.judges(s), score.usd(s), "photos")
    if "label" in run["steps"] and s.default_route:
        add("label", "Label occasions", "label", list(s.routes[s.default_route].models), s.usd_per_set(s.default_route), "contact sheets")
    if "write" in run["steps"] and w.get("occasion"):
        plain = w["occasion"][0]
        add("write", "Write about occasions", "occasion", plain, costs.each(pipe, "occasion", plain), "captions")
        for k, name, of in (("photo", "Write about key pictures", "captions"), ("album", "Write album texts", "texts")):
            for key, model in ((f"{k}_top", (w.get(k) or [plain])[0]), (k, plain)):
                add("write", name + (" of special trips" if key.endswith("top") else ""), key, model, costs.each(pipe, k, model), of)
    return {"rows": rows, "usd": sum(r["usd"] for r in rows), "later": sum(r["later"] for r in rows), "trips": len(trips), "images": sum(images.values()), "unsorted": guess, "to": to(pipe, run), "exact": exact and not guess, "under_way": len(going), "lost": _lost(c, run)}


# --- the runner's part ------------------------------------------------------------------------------------------

def tick(pipe, report=lambda *_: None) -> bool:
    """One step on. False: there is nothing to do until somebody or something else has moved."""
    run = current(pipe.conn)
    if not run:
        return False
    pipe.settings = instance.over(pipe.settings, pipe.conn)
    try:
        return {"sorting": _sort, "ready": _due, "sending": _send}.get(run["state"], lambda *_: False)(pipe, run, report)
    except (psycopg.OperationalError, psycopg.InterfaceError):
        raise
    except Exception as e:  # told on the page, and tried again when an admin says so
        report("stopped at an error:", f"{type(e).__name__}: {e}")
        pipe.conn.execute("UPDATE almanac.work SET problem=%s, state=CASE WHEN state='sending' THEN 'paused' WHEN state='sorting' THEN 'stopped' ELSE state END, "
                          "ended_at=CASE WHEN state='sorting' THEN now() END WHERE id=%s", (f"{type(e).__name__}: {e}"[:500], run["id"]))
        return False
    finally:
        pipe.work = None


def _going(conn, run: dict, state: str) -> bool:
    return conn.execute("SELECT state FROM almanac.work WHERE id=%s", (run["id"],)).fetchone()[0] == state


def _sort(pipe, run, report) -> bool:
    from almanac import watch
    pipe._libraries.clear()  # they may have to go further back now

    def step(n, of, name):
        _note(pipe.conn, run, sorted=n, to_sort=of, sorting=name)
        alive(pipe.conn, "runner")
        return _going(pipe.conn, run, "sorting")
    if watch.build(pipe, report, run["people"], run["since"], step) is None:
        return False  # stopped meanwhile
    _note(pipe.conn, run, price=price(pipe, run, exact=True), sorting=None)
    pipe.conn.execute("UPDATE almanac.work SET state='ready' WHERE id=%s AND state='sorting'", (run["id"],))
    return True


def _due(pipe, run, report) -> bool:
    """A run that has its yes begins when its time has come."""
    if set(to(pipe, run)) != set(run["told"] or ()) and run["starts_at"]:
        pipe.conn.execute("UPDATE almanac.work SET starts_at=NULL, problem='who gets the pictures has changed: please start it again' WHERE id=%s AND state='ready'", (run["id"],))
        return False
    return pipe.conn.execute("UPDATE almanac.work SET state='sending', went_at=now() WHERE id=%s AND state='ready' AND starts_at <= now()", (run["id"],)).rowcount > 0


def _check(pipe, run) -> None:
    """Once a minute: may everything that waits still be sent? The worker cannot see who shares what in Immich, and waits for this."""
    if time.time() - run["done"].get("checked", 0) <= CHECK:
        return
    c, who, wid = pipe.conn, run["people"], run["id"]
    # Also of whoever looked at a sheet for somebody else: that yes holds only while they can still open the photos.
    others = [u for u, in c.execute("SELECT DISTINCT m.allowed_by FROM almanac.job j JOIN almanac.moment m ON m.id = j.payload->>'moment' WHERE j.work_id=%s AND j.kind='detect' "
                                    "AND j.state IN ('queued','running') AND m.allowed_by <> ALL(%s)", (wid, who))]
    for u in (*who, *others):
        pipe.recheck(u)
        pipe.recall(u, {m for m in pipe.pool_members(u) if pipe.cloud_allowed(m)})
    for u in who:
        score.use(pipe, u)
    _note(c, run, checked=time.time())


def _send(pipe, run, report) -> bool:
    c, who, wid = pipe.conn, run["people"], run["id"]
    if c.execute("SELECT 1 FROM almanac.job WHERE work_id=%s AND state='queued' AND last_error LIKE %s LIMIT 1", (wid, LIMIT + "%")).fetchone():
        c.execute("UPDATE almanac.work SET state='paused', problem=%s WHERE id=%s AND state='sending'", (LIMIT, wid))
        return False
    failed, fine = c.execute("SELECT count(*) FILTER (WHERE state='dead'), count(*) FILTER (WHERE state='done') FROM almanac.job WHERE work_id=%s", (wid,)).fetchone()
    if failed >= MANY and failed > fine and not run["done"].get("insist"):
        c.execute("UPDATE almanac.work SET state='paused', problem='most answers failed' WHERE id=%s AND state='sending'", (wid,))
        return False
    _check(pipe, run)
    laid = run["done"].get("laid", {})
    for step in run["steps"]:
        if step not in laid:
            pipe.work, trips = wid, roots(c, run)
            n = {"score": _score, "label": _label, "write": _write}[step](pipe, run, trips)
            _note(c, run, laid={**laid, step: {"n": n, "at": time.time()}})
            report(step, n)
            return True
        if waits(c, wid, step):
            return False
        if step == "label" and run["look"] and not run["done"].get("unlooked") and _unlooked(pipe, run):
            return False
        if step == "score":
            for u in who:
                score.use(pipe, u)
    # The occasions have been weighed now, and the big ones come first in albums and prints. Free.
    new = [t for t, in c.execute("SELECT t.id FROM almanac.trip t WHERE t.status <> 'refused' AND EXISTS (SELECT 1 FROM almanac.job j WHERE j.work_id=%s AND j.kind='weigh' AND j.state='done' "
                                 "AND j.payload->>'trip' IN (t.id, t.parent))", (wid,))]
    if new:
        # An album in Immich follows by itself only if nothing a person changed is waiting, and what came is of somebody whose photos are added.
        even, whose = [t for t in new if not albums.behind(c, t)], lend.adding(c, pipe.settings)
        score.choose.run(pipe, new, decided=True)
        for t, in c.execute("SELECT DISTINCT a.trip_id FROM almanac.trip_asset a JOIN almanac.lent l ON a.asset_id = ANY(l.photos) WHERE a.trip_id = ANY(%s) AND a.short AND a.chosen IS NOT NULL "
                            "AND l.state='here' AND l.owner_id = ANY(%s)", (even, list(whose))).fetchall():
            lend.follow(pipe, t)
    score.tidy(pipe)
    c.execute("UPDATE almanac.work SET state='done', ended_at=now() WHERE id=%s AND state='sending'", (wid,))
    return True


def waits(conn, wid: int, step: str) -> int:
    return conn.execute("SELECT count(*) FROM almanac.job WHERE work_id=%s AND kind = ANY(%s) AND state IN ('queued','running')", (wid, list(KINDS[step]))).fetchone()[0]


def _score(pipe, run, trips) -> int:
    if not set(score.to(pipe.settings)) <= set(run["told"]):
        return 0
    return sum(score.update(pipe, u, trips) for u in run["people"] if _going(pipe.conn, run, "sending"))


def _sheets(pipe, run, trips) -> list[tuple[str, UUID, str | None, str]]:
    from almanac.pipeline import ENOUGH
    may = [u for u in run["people"] if pipe.cloud_allowed(u)]
    return pipe.conn.execute(f"SELECT m.id, m.owner_id, m.sheet_sha, m.upload {SETS}{UNSEEN} ORDER BY m.starts_at DESC", (may, ENOUGH, trips)).fetchall()


def _label(pipe, run, trips) -> int:
    pipe.prepare([m for m, _, sha, _ in _sheets(pipe, run, trips) if sha is None])
    n, owners = 0, {o for _, o, *_ in _sheets(pipe, run, trips)}
    for u in owners:
        told = sorted(set(run["told"]) & set(pipe.recipients({u})))  # who gets a sheet of this person
        if run["look"]:  # only a person's yes counts here, and only for whom they said it; not what an earlier run let go
            _unlook(pipe.conn, [m for m, o, *_ in _sheets(pipe, run, trips) if o == u], told)
        rows = [(m, sha, upload) for m, o, sha, upload in _sheets(pipe, run, trips) if o == u and sha and (upload == "allowed" or not run["look"])]
        looked = dict(pipe.conn.execute("SELECT id, looked_by FROM almanac.moment WHERE id = ANY(%s) AND upload='allowed' AND looked_by IS NOT NULL", ([m for m, *_ in rows],)).fetchall())
        for eyes in {looked.get(m, u) for m, *_ in rows}:  # whoever said yes must still be able to open the photos
            some = {m: sha for m, sha, _ in rows if looked.get(m, u) == eyes}
            can = pipe.viewable(eyes, list(some))
            n += pipe.look({u}, {m: sha for m, sha in some.items() if m in can}, [], told=told)
    return n


def _unlook(conn, moments: list[str], told: list[str] = ()) -> None:
    """Take back what no person has looked at, or looked at for others than who would get it now, and nobody has answered yet."""
    conn.execute("UPDATE almanac.moment m SET upload='waiting', allowed_sha=NULL, allowed_to=NULL, looked_by=NULL WHERE id = ANY(%s) AND upload='allowed' "
                 "AND (looked_by IS NULL OR (%s::text[] <@ allowed_to) IS NOT TRUE) AND NOT EXISTS (SELECT 1 FROM almanac.answer a WHERE a.moment_id = m.id)", (moments, list(told)))


def _unlooked(pipe, run) -> int:
    return sum(sha is not None and upload == "waiting" for *_, sha, upload in _sheets(pipe, run, roots(pipe.conn, run)))


def _write(pipe, run, trips) -> int:
    """About a trip that still goes on only its occasions, or nothing yet: what is to be said of the whole of it comes when it is over."""
    n, composer, bad, going = 0, compose.Composer(pipe), {}, under_way(pipe.conn, trips)
    if run["asked_by"] is None and pipe.settings.write_every == "over":
        trips = [t for t in trips if t not in going]
    for t in trips:
        if not _going(pipe.conn, run, "sending"):
            break
        members = pipe.conn.execute("SELECT members FROM almanac.trip WHERE id=%s", (t,)).fetchone()[0]
        try:
            composer.compose(t)
            n += composer.ask(t, *compose.writer(pipe, members), kinds=("occasion",) if t in going else compose.ALL)
        except (psycopg.OperationalError, psycopg.InterfaceError):
            raise
        except Exception as e:  # the others go on; this one is named on the page, and comes again with the next run
            bad[t] = f"{type(e).__name__}: {e}"[:300]
            pipe.conn.execute("UPDATE almanac.trip SET wrote_at=now(), wrote_open=false WHERE id=%s", (t,))  # no reason for a run of its own
            if len(bad) >= FAILS and len(bad) * 10 > len(trips):
                raise
        alive(pipe.conn, "runner")
        _check(pipe, run)  # texts that are lined up already are written meanwhile
    _note(pipe.conn, run, skipped=bad)
    return n


def _lost(conn, run: dict) -> int:
    """Photos of these people and this period that are left out because their file is gone."""
    from almanac.pipeline import LOST
    return conn.execute("SELECT count(DISTINCT a.asset_id) FROM almanac.moment_asset a JOIN almanac.moment m ON m.id = a.moment_id WHERE a.left_out=%s AND m.owner_id = ANY(%s) AND m.starts_at >= %s "
                        "AND (%s::date IS NULL OR m.starts_at < %s)", (LOST, run["people"], run["since"], run["until"], run["until"])).fetchone()[0]


def _news(conn, trips: list[str]) -> bool:
    """Whether there is something to write about that was not there the last time: labels since then, or a trip that is over now."""
    return conn.execute("SELECT 1 FROM almanac.trip t WHERE id = ANY(%s) AND (wrote_open AND open_until >= current_date IS NOT TRUE OR EXISTS (SELECT 1 FROM almanac.trip_moment x "
                        "JOIN almanac.answer a USING (moment_id) WHERE x.trip_id = t.id AND NOT x.late AND a.created_at > COALESCE(t.wrote_at, '-infinity'))) LIMIT 1", (trips,)).fetchone() is not None


def _writes(pipe, trips: list[str], more: bool) -> bool:
    """Whether a run by itself writes too, as an admin chose. more: it scores and labels new photos, which gives it something to write about."""
    c, often = pipe.conn, pipe.settings.write_every
    if often == "asked":
        return False
    if often in ("day", "week") and c.execute("SELECT 1 FROM almanac.work WHERE asked_by IS NULL AND 'write' = ANY(steps) AND state <> 'stopped' AND asked_at > now() - %s * interval '1 hour'",
                                              ({"day": 23, "week": 167}[often],)).fetchone():
        return False
    going = under_way(c, trips) if often == "over" else set()
    return more or _news(c, [t for t in trips if t not in going])


def by_itself(pipe, owners) -> int | None:
    """A run of its own for what is new, if an admin switched that on, enough is waiting, and this month's money lasts. The cheap steps come as
    often as there are enough photos, the writing as often as an admin chose."""
    s, c = pipe.settings, pipe.conn
    if not s.auto or current(c) or not owners:
        return None
    since = date.fromisoformat(s.auto["since"])
    trips = roots(c, {"people": sorted(owners), "since": since, "until": None})
    many = score.enough(pipe, owners, trips)
    steps = [x for x in STEPS if (many if x != "write" else _writes(pipe, trips, many))]
    if not steps:
        return None
    used = float(c.execute("SELECT COALESCE(sum(m.cost_usd),0) FROM almanac.model_call m JOIN almanac.work w ON w.id = m.work_id WHERE w.asked_by IS NULL AND m.created_at > now() - interval '30 days'").fetchone()[0])
    left = min(s.auto["usd"] - used, s.budget_usd - Ledger(c).spent())
    if left < 0.01:
        return None
    run = {"since": since, "until": None, "people": sorted(owners), "steps": steps}
    if many:
        c.execute("DELETE FROM almanac.gathering WHERE kind='score'")
    return c.execute("INSERT INTO almanac.work (since, people, steps, look, told, limit_usd, state, went_at) VALUES (%s,%s,%s,%s,%s,%s,'sending',now()) RETURNING id",
                     (run["since"], run["people"], run["steps"], not s.auto["unseen"], s.auto["to"], round(left - 0.005, 2))).fetchone()[0]


def _skipped(conn, bad: dict) -> list[dict]:
    """The trips a run passed over, by the name that needs no writer."""
    out = []
    for t, title, kind, facts, first, last in conn.execute("SELECT id, title, kind, facts, first_day, last_day FROM almanac.trip WHERE id = ANY(%s) ORDER BY first_day DESC", (list(bad),)):
        name = title or describe.title(describe.facts(facts["stops"], [], facts["people"], facts["home"], kind, facts.get("land"), facts.get("start")))
        out.append({"trip": t, "title": f"{name}, {describe.when((first - EPOCH).days, (last - EPOCH).days)}", "why": bad[t]})
    return out


# --- what the page shows ----------------------------------------------------------------------------------------

def alive(conn, name: str, about: dict | None = None) -> None:
    conn.execute("INSERT INTO almanac.alive (name, about) VALUES (%s,%s) ON CONFLICT (name) DO UPDATE SET at=now(), about=CASE WHEN %s THEN excluded.about ELSE alive.about END", (name, Jsonb(about or {}), about is not None))


def shown(pipe, limit: int = 10) -> list[dict]:
    """The open run and those before it, newest first, each with how far it is."""
    c, out = pipe.conn, []
    for r in c.cursor(row_factory=dict_row).execute("SELECT * FROM almanac.work ORDER BY id DESC LIMIT %s", (limit,)).fetchall():
        jobs, paid = {}, dict(c.execute("SELECT CASE tier WHEN 'score' THEN 'score' WHEN 'detect' THEN 'label' ELSE 'write' END, sum(cost_usd) FROM almanac.model_call WHERE work_id=%s GROUP BY 1", (r["id"],)).fetchall())
        for kind, state, n in c.execute("SELECT kind, state, count(*) FROM almanac.job WHERE work_id=%s GROUP BY 1, 2", (r["id"],)):
            step = next(s for s, kinds in KINDS.items() if kind in kinds)
            jobs.setdefault(step, {}).setdefault(state, 0)
            jobs[step][state] += n
        steps = []
        for s in r["steps"]:
            j, laid = jobs.get(s, {}), r["done"].get("laid", {}).get(s)
            open_, ended = j.get("queued", 0) + j.get("running", 0), j.get("done", 0) + j.get("dead", 0)
            took = time.time() - laid["at"] if laid else 0
            steps.append({"step": s, "laid": bool(laid), "done": j.get("done", 0), "failed": j.get("dead", 0) if r["state"] != "stopped" else 0, "of": open_ + ended, "usd": float(paid.get(s, 0)),
                          "minutes": round(open_ * took / ended / 60) if r["state"] == "sending" and ended > 20 and open_ else None})
        error = c.execute("SELECT last_error FROM almanac.job WHERE work_id=%s AND last_error IS NOT NULL AND state IN ('queued','dead') ORDER BY state='dead' DESC, id DESC LIMIT 1", (r["id"],)).fetchone() if r["state"] in OPEN else None
        look = _unlooked(pipe, r) if r["state"] == "sending" and r["look"] and "label" in r["done"].get("laid", {}) and not r["done"].get("unlooked") else 0
        out.append({"id": r["id"], "by": str(r["asked_by"]) if r["asked_by"] else None, "since": r["since"].isoformat(), "until": r["until"] and r["until"].isoformat(), "people": [str(x) for x in r["people"]],
                    "steps": steps, "look": r["look"], "state": r["state"], "problem": r["problem"], "error": error and error[0], "limit": r["limit_usd"] and float(r["limit_usd"]), "spent": spent(c, r["id"]), "to_look": look, "skipped": _skipped(c, r["done"].get("skipped") or {}),
                    **{k: r["done"].get(k) for k in ("price", "sorted", "to_sort", "sorting")}, **{k: r[k] and r[k].isoformat() for k in ("asked_at", "went_at", "ended_at", "starts_at")}})
    return out
