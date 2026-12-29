"""A piece of work somebody asks for on the page: which trips, of whom, which steps, and how much it may cost.

    sorting   the runner sorts the libraries. Free, nothing leaves the server
    ready     the price is on the page. Nothing is sent before whoever asked says so
    asked     they do not have enough credits, and a manager was asked (almanac.credits)
    line      it waits for its turn
    sending   the worker may take its jobs, up to the limit in USD
    look      it waits for people to look at contact sheets, while another run is sent
    paused    by a person, or because the limit, the credits or the budget are used up
    done, stopped

One is sent at a time. The page only writes here; `tick`, called by the runner (almanac.watch), does the rest. The worker takes a job that belongs
to a piece of work only while that is being sent, and the ledger holds every call to its limit."""
from __future__ import annotations

import time
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from uuid import UUID

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from almanac import captions, compose, costs, credits, instance, lend, profile
from almanac.publish import albums

from almanac.ledger import BUDGET, CREDITS, LIMIT, Ledger
from almanac.moments import describe
from almanac.quality import ask as ask_
from almanac.quality import score

EPOCH = date(1970, 1, 1)
STEPS = ("score", "label", "write")
EARLY = ("sorting", "ready", "asked")
OPEN = (*EARLY, "line", "sending", "look", "paused")
_LINE = 0x616C6D6C
KINDS = {"score": ("score",), "label": ("detect",), "write": ("caption", "weigh")}
MANY = 20   # so many failures, and more than successes: something is wrong, so the run pauses
FAILS = 5   # so many trips that cannot be prepared, and more than a tenth: the run pauses too
AGAIN = 2   # so often a run writes anew what was changed under its hands, by itself
STILL = 900 # seconds without an answer, although something waits: the run stands still, and says so
KEYS = 0.6  # of the key pictures a trip may have, how many get a text, until ten trips here tell
CHECK = 60  # seconds between two looks at whether what waits may still be sent
# How many there are for each image, where no library is sorted yet to count in: measured on two, see docs/costs.md.
SHARES = {"score": 0.117, "label": 0.0113, "occasion": 0.0113, "photo_top": 0.0038, "photo": 0.0034, "album_top": 0.0017, "album": 0.0013}


def get(conn, wid: int) -> dict | None:
    return conn.cursor(row_factory=dict_row).execute("SELECT * FROM almanac.work WHERE id=%s", (wid,)).fetchone()


def opened(conn, *states: str) -> list[dict]:
    return conn.cursor(row_factory=dict_row).execute("SELECT * FROM almanac.work WHERE state = ANY(%s) ORDER BY id", (list(states or OPEN),)).fetchall()


def busy(conn) -> bool:
    """The runner has something to do for a run, now or as soon as its turn comes."""
    return bool(opened(conn, "sorting", "line", "sending"))


def looks(conn, user: UUID) -> int | None:
    """The run that waits for somebody to look at sheets, if this person's photos are part of it: it takes along, and pays for, what they allow."""
    row = conn.execute("SELECT id FROM almanac.work WHERE state IN ('sending','look','line') AND look AND %s = ANY(people) ORDER BY state <> 'sending', id LIMIT 1", (user,)).fetchone()
    return row[0] if row else None


# --- the line ---------------------------------------------------------------------------------------------------

FIRST = "ORDER BY asked_by IS NULL, front DESC NULLS LAST, lined_at, id"  # what the server began by itself comes last


def _turn(conn) -> None:
    """The next in line is sent when nothing else is. A person does not wait for work that goes on by itself: that steps back into the line."""
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(%s)", (_LINE,))
        first = conn.execute(f"SELECT id, asked_by IS NULL FROM almanac.work WHERE state='line' {FIRST} LIMIT 1").fetchone()
        now = conn.execute("SELECT id, asked_by IS NULL FROM almanac.work WHERE state='sending'").fetchone()
        if not first or now and (first[1] or not now[1]):
            return
        if now:
            conn.execute("UPDATE almanac.work SET state='line' WHERE id=%s", (now[0],))
        conn.execute("UPDATE almanac.work SET state='sending', went_at=COALESCE(went_at, now()) WHERE id=%s", (first[0],))


def _start(conn, wid: int, *states: str) -> bool:
    done = conn.execute("UPDATE almanac.work SET state='line', lined_at=now(), starts_at=NULL, problem=NULL WHERE id=%s AND state = ANY(%s)", (wid, list(states))).rowcount
    _turn(conn)
    return done > 0


def place(conn, wid: int) -> int:
    """How many go before this one, with the one that is being sent."""
    ids = [i for i, in conn.execute(f"SELECT id FROM almanac.work WHERE state='line' {FIRST}")]
    person = conn.execute("SELECT 1 FROM almanac.work WHERE state='sending' AND asked_by IS NOT NULL").fetchone()
    return (ids.index(wid) if wid in ids else 0) + bool(person)


def spent(conn, wid: int) -> float:
    return float(conn.execute("SELECT COALESCE(sum(cost_usd),0) FROM almanac.model_call WHERE work_id=%s", (wid,)).fetchone()[0])


# --- what an admin asks for ------------------------------------------------------------------------------------

def may_choose(pipe, user: UUID) -> set[UUID]:
    """Whose photos somebody may spend money on: managers everybody's, others their own and, on trips they were on, those of people whose trip
    photos are added for the others anyway."""
    known = set(pipe.db.user_names())
    return known if credits.manages(pipe.conn, user) else known & {user, *lend.adding(pipe.conn, pipe.settings)}


def scope(pipe, body: dict, user: UUID | None = None) -> dict:
    """What came from the page, checked. user: who asks."""
    since, until = (date.fromisoformat(body[k]) if body.get(k) else None for k in ("since", "until"))
    known = set(pipe.db.user_names())
    people = sorted({UUID(str(x)) for x in body["people"]})
    steps = [s for s in STEPS if s in body["steps"]]
    if not since or until and until <= since:
        raise ValueError("the period ends before it begins")
    if not people or not set(people) <= known:
        raise ValueError("choose at least one person")
    small = user is not None and not credits.manages(pipe.conn, user)
    if small and not set(people) <= may_choose(pipe, user):
        raise ValueError("only a manager can choose these people")
    if small and since < pipe.settings.date_floor:
        raise ValueError(f"photos before {pipe.settings.date_floor.isoformat()} are not sorted yet: a manager decides how far back this goes")
    if len(steps) != len(set(body["steps"])) or body.get("way", "now") not in ("now", "later") or type(body.get("look")) is not bool:
        raise ValueError("unknown choice")
    return {"since": since, "until": until, "people": people, "steps": steps, "way": body.get("way", "now"), "look": body["look"], "only_of": user if small else None}


def new(pipe, by: UUID | None, body: dict) -> int:
    what = scope(pipe, body, by)
    if what["way"] != "now":
        raise ValueError("sending by tomorrow is not built yet")
    with pipe.conn.transaction():
        if any(r["asked_by"] == by for r in opened(pipe.conn, *EARLY)):
            raise ValueError("you have a run that has not begun yet: start or cancel it first")
        if what["since"] < pipe.settings.date_floor:
            instance.put(pipe.conn, by, since=what["since"].isoformat())
        return pipe.conn.execute("INSERT INTO almanac.work (asked_by, payer, since, until, people, steps, way, look, only_of) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id",
                                 (by, by, *(what[k] for k in ("since", "until", "people", "steps", "way", "look", "only_of")))).fetchone()[0]


def go(pipe, wid: int, limit: float, told: list[str], at: str | None = None) -> None:
    """The yes: to these providers, up to this much. at: not before this moment."""
    when = datetime.fromisoformat(at) if at else None
    if when and (when.tzinfo is None or not when < datetime.now(when.tzinfo) + timedelta(days=30)):
        raise ValueError("a time within the next 30 days")
    run = _of(pipe.conn, wid, "ready")
    if set(to(pipe, run)) != set(told):
        raise ValueError("who gets the pictures has changed: please load the page again")
    _limit(pipe, run, limit)
    _afford(pipe.conn, run, limit)
    if when:
        pipe.conn.execute("UPDATE almanac.work SET starts_at=%s, told=%s, problem=NULL WHERE id=%s AND state='ready'", (when, sorted(told), wid))
        return
    pipe.conn.execute("UPDATE almanac.work SET told=%s WHERE id=%s AND state='ready'", (sorted(told), wid))
    _start(pipe.conn, wid, "ready")


def _afford(conn, run: dict, limit) -> None:
    if run["payer"] and limit is not None:
        credits.afford(conn, run["payer"], round(limit - spent(conn, run["id"]), 2))


def ask(pipe, wid: int, limit, told: list[str], note=None) -> None:
    """More than whoever asked has: a manager is asked. For a run that has not begun, or one that is paused because the credits ran out."""
    run = _of(pipe.conn, wid, "ready", "asked", "paused")
    if set(to(pipe, run)) != set(told):
        raise ValueError("who gets the pictures has changed: please load the page again")
    _limit(pipe, run, limit)
    usd = round(limit - spent(pipe.conn, wid), 2)
    with pipe.conn.transaction():
        credits.ask(pipe.conn, run["asked_by"], f"run:{wid}", usd, {"limit": limit}, note)
        pipe.conn.execute("UPDATE almanac.work SET told=%s, starts_at=NULL, state=CASE WHEN state='ready' THEN 'asked' ELSE state END WHERE id=%s", (sorted(told), wid))


def answered(pipe, wid: int, yes: bool) -> str | None:
    """After a manager's word: it takes its place in the line, or goes back to whoever asked. Returns why it could not begin."""
    run = get(pipe.conn, wid)
    if not run or run["state"] not in ("asked", "paused"):
        return "the run has ended meanwhile" if yes else None
    why = None
    if yes and set(to(pipe, run)) != set(run["told"]):
        why = "who gets the pictures has changed: please start it again"
    elif yes and (mine := credits.left(pipe.conn, run["payer"])) is not None:  # a manager may have given less than was asked for
        most = round(spent(pipe.conn, wid) + int(mine * 100) / 100, 2)
        if mine < 0.01:
            why = credits.SHORT
        elif float(run["limit_usd"]) > most:
            pipe.conn.execute("UPDATE almanac.work SET limit_usd=%s WHERE id=%s", (most, wid))
    if yes and not why:
        _again(pipe.conn, wid)
        _start(pipe.conn, wid, "asked", "paused")
    else:
        pipe.conn.execute("UPDATE almanac.work SET state='ready', problem=%s WHERE id=%s AND state='asked'", (why, wid))
    return why


def _again(conn, wid: int) -> None:
    conn.execute("UPDATE almanac.job SET run_after=now(), last_error=NULL WHERE work_id=%s AND state='queued'", (wid,))


def _limit(pipe, run: dict, limit) -> None:
    if type(limit) not in (int, float) or not 0 < limit < 10000:
        raise ValueError("the limit is an amount in USD")
    if limit < spent(pipe.conn, run["id"]):
        raise ValueError("more than that is spent already")
    pipe.conn.execute("UPDATE almanac.work SET limit_usd=%s WHERE id=%s", (limit, run["id"]))


def change(pipe, wid: int, do: str, limit=None) -> None:
    """pause, resume (with a new limit if there is one), stop, retry what failed, go on without the sheets nobody has looked at, or to the front of the line."""
    c = pipe.conn
    if do == "pause":
        _of(c, wid, "sending", "line", "look")
        c.execute("UPDATE almanac.work SET state='paused', problem=NULL WHERE id=%s AND state IN ('sending','line','look')", (wid,))
        _turn(c)
    elif do == "resume":
        run = _of(c, wid, "paused")
        if limit is not None:
            _limit(pipe, run, limit)
            _afford(c, run, limit)
        _again(c, wid)
        c.execute("UPDATE almanac.request SET state='withdrawn', answered_at=now() WHERE key=%s AND state='open'", (f"run:{wid}",))
        if run["problem"] == "most answers failed":
            _note(c, run, insist=True)
        _start(c, wid, "paused")
    elif do == "retry":
        _of(c, wid, "sending", "line", "look", "paused")
        c.execute("UPDATE almanac.job SET state='queued', attempts=0, run_after=now(), last_error=NULL WHERE work_id=%s AND state='dead'", (wid,))
    elif do == "go on":
        _note(c, _of(c, wid, "sending", "line", "look"), unlooked=True)
    elif do == "front":
        _of(c, wid, "line")
        c.execute("UPDATE almanac.work SET front=now() WHERE id=%s", (wid,))
        _turn(c)
    elif do == "stop":
        _of(c, wid, *OPEN)
        with c.transaction():
            c.execute("UPDATE almanac.work SET state='stopped', ended_at=now() WHERE id=%s", (wid,))
            c.execute("UPDATE almanac.request SET state='withdrawn', answered_at=now() WHERE key=%s AND state='open'", (f"run:{wid}",))
            left = c.execute("UPDATE almanac.job SET state='dead', last_error='stopped on the page' WHERE work_id=%s AND state='queued' RETURNING kind, payload", (wid,)).fetchall()
            score.drop(pipe, [UUID(p["photo"]) for kind, p in left if kind == "score"])
            _unlook(c, [m for m, in c.execute("SELECT DISTINCT payload->>'moment' FROM almanac.job WHERE work_id=%s AND kind='detect' AND state <> 'done'", (wid,))])
        _turn(c)
    else:
        raise ValueError("unknown action")


def _of(conn, wid: int, *states: str) -> dict:
    run = get(conn, wid)
    if not run or run["state"] not in states:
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
                                     "AND (%s::date IS NULL OR first_day < %s) AND (%s::uuid IS NULL OR %s = ANY(members)) ORDER BY first_day DESC, id",
                                     (run["people"], run["since"], run["until"], run["until"], run.get("only_of"), run.get("only_of")))]


def under_way(conn, trips: list[str]) -> set[str]:
    return {t for t, in conn.execute("SELECT id FROM almanac.trip WHERE id = ANY(%s) AND open_until >= current_date", (list(trips),))}


SETS = """FROM almanac.moment m WHERE m.owner_id = ANY(%s) AND m.upload <> 'refused' AND COALESCE((m.context->>'pictures')::int, (m.context->>'photos')::int) >= %s
          AND EXISTS (SELECT 1 FROM almanac.trip_moment x WHERE x.moment_id = m.id AND NOT x.late AND x.trip_id = ANY(%s))"""
# As detect.current has it: a model's answer about other photos than the set has now counts for nothing, so the set is asked about again.
UNSEEN = """ AND NOT EXISTS (SELECT 1 FROM almanac.answer a, LATERAL (SELECT ARRAY(SELECT x.asset_id FROM almanac.moment_asset x WHERE x.moment_id = a.moment_id AND x.left_out IS NULL) AS now) s
             WHERE a.moment_id = m.id AND (a.source='person' OR cardinality(a.photos) > 0 AND a.photos <@ s.now AND s.now <@ a.photos))"""


DUE = """SELECT DISTINCT a.asset_id FROM almanac.trip_asset a JOIN almanac.moment_asset x USING (asset_id) JOIN almanac.moment m ON m.id = x.moment_id WHERE a.trip_id = ANY(%s)
         AND m.owner_id = ANY(%s) AND x.left_out IS NULL AND (a.value IS NULL OR a.value >= %s) AND NOT EXISTS (SELECT 1 FROM almanac.photo_score s WHERE s.asset_id = a.asset_id AND
         (s.draft IS NOT NULL OR s.stopped_by IS NOT NULL)) AND NOT EXISTS (SELECT 1 FROM almanac.photo_mark k WHERE k.asset_id = a.asset_id AND k.said ? 'keep')
         AND NOT EXISTS (SELECT 1 FROM almanac.passed_over o WHERE o.asset_id = a.asset_id)"""


def _ready(c, run: dict) -> list[UUID]:
    """Whose library is sorted, at least in part."""
    return [u for u in run["people"] if u in _far(c, run)]


def _far(c, run: dict) -> dict[UUID, date]:
    """How far back whose library is sorted."""
    return dict(c.execute("SELECT user_id, since FROM almanac.watched WHERE user_id = ANY(%s) AND since IS NOT NULL", (run["people"],)).fetchall())


def _unsorted(pipe, run: dict) -> int:
    """Photos of this run that nobody has sorted yet: of those, what is to be sent and paid is a guess."""
    far, until = _far(pipe.conn, run), run["until"]
    return sum(pipe.db.count(u, run["since"], until if u not in far or until and until < far[u] else far[u]) for u in run["people"] if u not in far or far[u] > run["since"])


def due(pipe, run: dict) -> list[UUID]:
    """The photos that price() counts as still to be scored in what is sorted."""
    ready = _ready(pipe.conn, run)
    return [a for a, in pipe.conn.execute(DUE, (roots(pipe.conn, {**run, "people": ready}), ready, score.choose.RULES["send"]))]


def unlabelled(pipe, trips: list[str], who) -> int:
    """How many occasions of these trips no model has labelled yet: nothing can be written about them."""
    from almanac.pipeline import ENOUGH
    return pipe.conn.execute(f"SELECT count(*) {SETS}{UNSEEN}", (list(who), ENOUGH, trips)).fetchone()[0]


def price(pipe, run: dict, exact: bool = False) -> dict:
    """What there is still to do, and what it costs: now, and if one could wait until tomorrow. Counted where a library is sorted that far
    back, else worked out from the number of images. exact: leave out photos that look like another one, as the run itself will."""
    from almanac.pipeline import ENOUGH
    c, s, who = pipe.conn, pipe.settings, run["people"]
    ready = _ready(c, run)
    images = {u: pipe.db.count(u, run["since"], run["until"]) for u in who}
    trips, n = roots(c, {**run, "people": ready}), dict.fromkeys(SHARES, 0)
    if exact:
        n["score"] = sum(len(score.waiting(pipe, u, trips, owners={u})) for u in ready)
    else:
        n["score"] = c.execute(f"SELECT count(*) FROM ({DUE}) x", (trips, ready, score.choose.RULES["send"])).fetchone()[0]
    sets, unseen = ({m for m, in c.execute(f"SELECT m.id {SETS}{more}", (ready, ENOUGH, trips))} for more in ("", UNSEEN))
    n["label"] = len(unseen)
    texts = c.execute("SELECT c.trip_id, c.kind, c.sheets, c.moments FROM almanac.caption c WHERE c.trip_id = ANY(%s) AND EXISTS (SELECT 1 FROM almanac.caption_text t WHERE t.caption_id = c.id)", (trips,)).fetchall()
    # Texts from a sheet that was drawn anew since are written again.
    stood = captions.standing(c, [x[2] for x in texts])
    stand = [x for x, stands in zip(texts, stood) if stands]
    wrote = Counter((t, k) for t, k, *_ in stand)
    going = under_way(c, trips)  # key pictures and album texts wait until a trip is over
    # A trip that was written about and has nothing new gets no more texts than were laid out for it, whatever it could have had.
    open_ = _news(c, trips) | {t for (t, *_), stands in zip(texts, stood) if not stands}
    laid = Counter({(t, k): x for t, k, x in c.execute("SELECT trip_id, kind, count(*) FROM almanac.caption WHERE trip_id = ANY(%s) GROUP BY 1, 2", (trips,))})
    of = lambda some: {t for t, in c.execute("SELECT DISTINCT trip_id FROM almanac.trip_moment WHERE NOT late AND moment_id = ANY(%s) AND trip_id = ANY(%s)", (list(some), trips))}
    open_ |= of(unseen) | {t for t in of(sets) if not laid[t, "occasion"]}  # not labelled yet, or it could not be prepared
    told = {m for _, k, _, moments in stand if k == "occasion" for m in moments}
    n["occasion"] = len({m for m, in c.execute("SELECT moment_id FROM almanac.trip_moment WHERE NOT late AND trip_id = ANY(%s)", (list(open_),))} & sets - told)
    parts = dict(c.execute("SELECT parent, count(*) FROM almanac.trip WHERE parent = ANY(%s) GROUP BY 1", (trips,)).fetchall())
    kinds = {t: compose.keys(compose.special(c, t), s) for t in set(trips) - going}
    # Not every trip has as many pictures worth a text as it may have: what those written about so far had tells how many come.
    past = [(laid[t, "photo"], many) for t, (many, auto, _) in kinds.items() if many == auto and many and t not in open_ and laid[t, "occasion"]]
    share = sum(min(x) for x in past) / sum(many for _, many in past) if len(past) >= 10 else KEYS
    for t, (many, auto, top) in kinds.items():
        want = (many if many != auto else many * share, parts.get(t, 0) + 1) if t in open_ else (laid[t, "photo"], laid[t, "album"])
        for k, x in zip(("photo", "album"), want):
            n[f"{k}_top" if top else k] += max(0, x - wrote[t, k])
    n["occasion"] += sum(max(0, laid[t, "occasion"] - wrote[t, "occasion"]) for t in set(trips) - open_)
    n = {k: round(x) for k, x in n.items()}
    guess = _unsorted(pipe, run)
    more = {k: round(guess * SHARES[k]) for k in n}
    n, guessed = {k: v + more[k] for k, v in n.items()}, 0.0
    rows, w = [], s.writers

    def add(step, what, k, model, each, of):
        nonlocal guessed
        if n[k] and model:
            guessed += more[k] * each
            rows.append({"key": k, "step": step, "what": what, "by": model if isinstance(model, str) else " and ".join(model), "n": n[k], "guess": more[k], "of": of, "usd": n[k] * each,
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
    return {"rows": rows, "usd": sum(r["usd"] for r in rows), "later": sum(r["later"] for r in rows), "trips": len(trips), "images": sum(images.values()), "unsorted": guess, "guessed": guessed, "to": to(pipe, run), "exact": exact and not guess, "under_way": len(going), "lost": _lost(c, run)}


# --- the runner's part ------------------------------------------------------------------------------------------

def tick(pipe, report=lambda *_: None) -> bool:
    """One step on. False: there is nothing to do until somebody or something else has moved."""
    c = pipe.conn
    if not (runs := opened(c)):
        return False
    pipe.settings = instance.over(pipe.settings, c)
    idle = not busy(c)
    for run in [r for r in runs if r["state"] == "look"]:  # somebody looked, or nobody else needs the line
        if idle or run["done"].get("unlooked") or waits(c, run["id"], "label") or not _unlooked(pipe, run):
            _start(c, run["id"], "look")
    _turn(c)
    # What is sent first, then sorting for another, which is quick when nothing changed.
    for state, step in (("sending", _send), ("sorting", _sort), ("ready", _due)):
        if any(_step(pipe, run, step, report) for run in opened(c, state)):
            return True
    return False


def _step(pipe, run: dict, step, report) -> bool:
    try:
        return step(pipe, run, report)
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

    def between(n, of):
        alive(pipe.conn, "runner")
        if not _going(pipe.conn, run, "sorting"):
            raise ask_.GiveWay
    pipe.between = between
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
    if not pipe.conn.execute("SELECT 1 FROM almanac.work WHERE id=%s AND state='ready' AND starts_at <= now()", (run["id"],)).fetchone():
        return False
    return _start(pipe.conn, run["id"], "ready")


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
    if "write" in run["steps"] and "write" not in run["done"].get("laid", {}):  # while texts are lined up trip by trip nobody could say how many there will be
        rows = [r for r in price(pipe, run)["rows"] if r["step"] == "write"]
        _note(c, run, texts={"n": sum(r["n"] for r in rows), "usd": sum(r["usd"] for r in rows), "done": _written(c, wid)})
    _note(c, run, checked=time.time())


def _written(conn, wid: int) -> int:
    return conn.execute("SELECT count(*) FROM almanac.job WHERE work_id=%s AND kind='caption' AND state='done'", (wid,)).fetchone()[0]


def _ahead(conn, run: dict, open_: int) -> dict | None:
    """What a run has still to write: {"n", "of", "usd", "minutes"}. of: all it will have written. Counted from its trips every minute until all is lined up, then from the
    jobs. minutes: at the pace of the last ten, None before there is one."""
    if not (said := run["done"].get("texts")) or run["state"] in ("done", "stopped"):
        return None
    done = _written(conn, run["id"])
    n = open_ if "write" in run["done"].get("laid", {}) else max(open_, said["done"] + said["n"] - done)
    calls, took = conn.execute("SELECT count(*), extract(epoch FROM now() - greatest(min(created_at), now() - interval '10 minutes'))::float8 FROM almanac.model_call WHERE work_id=%s "
                               "AND tier NOT IN ('score','detect','weight','judge') AND created_at > now() - interval '10 minutes'", (run["id"],)).fetchone()
    return {"n": n, "of": done + n, "usd": said["usd"] * n / said["n"] if said["n"] else 0.0, "minutes": max(1, round(n * took / calls / 60)) if n and calls > 20 and run["state"] == "sending" else None}


def _send(pipe, run, report) -> bool:
    c, who, wid = pipe.conn, run["people"], run["id"]
    if ends := c.execute("SELECT last_error FROM almanac.job WHERE work_id=%s AND state='queued' AND last_error = ANY(%s) LIMIT 1", (wid, [LIMIT, CREDITS, BUDGET])).fetchone():
        c.execute("UPDATE almanac.work SET state='paused', problem=%s WHERE id=%s AND state='sending'", (ends[0], wid))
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
            if opened(c, "line"):  # the others do not wait for somebody's eyes
                c.execute("UPDATE almanac.work SET state='look' WHERE id=%s AND state='sending'", (wid,))
                return True
            return False
        if step == "score":
            for u in who:
                score.use(pipe, u)
    if "write" in laid and run["done"].get("again", 0) < AGAIN and (left := _unwritten(c, run)):
        pipe.work = wid
        n = _write(pipe, run, left)
        _note(c, run, again=run["done"].get("again", 0) + 1, laid={**laid, "write": {**laid["write"], "at": time.time()}})
        report("write again", n)
        return True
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
    pipe.mend()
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
    _note(pipe.conn, run, skipped={**{t: why for t, why in (run["done"].get("skipped") or {}).items() if t not in trips}, **bad})
    return n


def _unwritten(conn, run: dict) -> list[str]:
    """Trips of which this run gave a text up because its photos, picture or settings changed meanwhile. Laid out anew, with only what may be sent now, it can be written.
    Not if a provider may not have it: that stays so until somebody says yes."""
    return [t for t, in conn.execute("SELECT DISTINCT c.trip_id FROM almanac.job j JOIN almanac.caption c ON c.id = j.payload->>'caption' WHERE j.work_id=%s AND j.kind='caption' "
                                     "AND c.stopped IS NOT NULL AND c.stopped <> 'provider' ORDER BY 1", (run["id"],))]


def still(conn, run: dict) -> dict | None:
    """Since when a run that is being sent has had no answer, and what its jobs say they wait for. None while it moves, or has nothing to wait for."""
    if run["state"] != "sending":
        return None
    waiting, busy_, last = conn.execute("SELECT count(*) FILTER (WHERE state='queued'), count(*) FILTER (WHERE state='running' AND lease_until > now()), "
                                        "(SELECT max(created_at) FROM almanac.model_call WHERE work_id=%s) FROM almanac.job WHERE work_id=%s", (run["id"], run["id"])).fetchone()
    laid = [datetime.fromtimestamp(x["at"], timezone.utc) for x in run["done"].get("laid", {}).values()]
    since = max((x for x in (last, run["went_at"], run["lined_at"], *laid) if x), default=None)
    if not since or not waiting or busy_ or (datetime.now(timezone.utc) - since).total_seconds() < STILL:
        return None
    why = conn.execute("SELECT last_error FROM almanac.job WHERE work_id=%s AND state='queued' GROUP BY 1 ORDER BY count(*) DESC, 1 LIMIT 1", (run["id"],)).fetchone()[0]
    return {"since": since.isoformat(), "waiting": waiting, "why": why}


def stuck(conn) -> bool:
    """The only thing the runner has to do for a run is to wait for one that stands still."""
    return not opened(conn, "sorting") and any(still(conn, r) for r in opened(conn, "sending"))


def tell(conn) -> None:
    """One mail when a run stands still, stopped at a problem, or waits for somebody's eyes: to managers and to whoever started it, if they want mails."""
    for run in opened(conn, "sending", "paused", "look"):
        if quiet := still(conn, run):
            key, subject = f"still:{run['id']}:{quiet['since']}", "a run stands still"
            say = f"It has had no answer since {STILL // 60} minutes or longer, and {quiet['waiting']} steps wait" + (f": {quiet['why']}." if quiet["why"] else ".")
        elif run["state"] == "paused" and run["problem"] and run["problem"] != BUDGET:  # that the budget is used up is a mail of its own
            key, subject, say = f"paused:{run['id']}:{run['lined_at'] or run['went_at']}", "a run is paused", f"It paused because {run['problem']}. It goes on when somebody presses “Go on”."
        elif run["state"] == "look":
            key, subject, say = f"look:{run['id']}:{run['lined_at'] or run['went_at']}", "a run waits for you", "Somebody has to look at contact sheets before they are sent."
        else:
            continue
        if conn.execute("INSERT INTO almanac.notice (key) VALUES (%s) ON CONFLICT DO NOTHING", (key,)).rowcount:
            done, of = conn.execute("SELECT count(*) FILTER (WHERE state IN ('done','dead')), count(*) FROM almanac.job WHERE work_id=%s", (run["id"],)).fetchone()
            for u in credits.wants(conn, run["asked_by"]):
                credits.mail(conn, u, key, f"Almanac: {subject}", f"The run for photos since {run['since']:%d.%m.%Y}: {done} of {of} steps are done, for ${spent(conn, run['id']):.2f}.\n{say}\n\n"
                             "What is done is kept. Look under Runs in Almanac. You can switch these mails off under People.")


def _lost(conn, run: dict) -> int:
    """Photos of these people and this period that are left out because their file is gone."""
    from almanac.pipeline import LOST
    return conn.execute("SELECT count(DISTINCT a.asset_id) FROM almanac.moment_asset a JOIN almanac.moment m ON m.id = a.moment_id WHERE a.left_out=%s AND m.owner_id = ANY(%s) AND m.starts_at >= %s "
                        "AND (%s::date IS NULL OR m.starts_at < %s)", (LOST, run["people"], run["since"], run["until"], run["until"])).fetchone()[0]


def _news(conn, trips: list[str]) -> set[str]:
    """Of these trips those with something to write about that was not there the last time: labels since then, or a trip that is over now."""
    return {t for t, in conn.execute("SELECT t.id FROM almanac.trip t WHERE id = ANY(%s) AND (wrote_open AND open_until >= current_date IS NOT TRUE OR EXISTS (SELECT 1 FROM almanac.trip_moment x "
                        "JOIN almanac.answer a USING (moment_id) WHERE x.trip_id = t.id AND NOT x.late AND a.created_at > COALESCE(t.wrote_at, '-infinity')) "
                        # What a run could not finish comes again, a day later.
                        "OR t.wrote_at < now() - interval '23 hours' AND EXISTS (SELECT 1 FROM almanac.caption c WHERE c.trip_id = t.id AND c.stopped IN ('redrawn','occasions')))", (trips,))}


def _writes(pipe, trips: list[str], more: bool) -> bool:
    """Whether a run by itself writes too, as an admin chose. more: it scores and labels new photos, which gives it something to write about."""
    c, often = pipe.conn, pipe.settings.write_every
    if often == "asked":
        return False
    if often in ("day", "week") and c.execute("SELECT 1 FROM almanac.work WHERE asked_by IS NULL AND 'write' = ANY(steps) AND state <> 'stopped' AND asked_at > now() - %s * interval '1 hour'",
                                              ({"day": 23, "week": 167}[often],)).fetchone():
        return False
    going = under_way(c, trips) if often == "over" else set()
    return more or bool(_news(c, [t for t in trips if t not in going]))


def by_itself(pipe, owners) -> int | None:
    """A run of its own for what is new, if an admin switched that on, enough is waiting, and this month's money lasts. The cheap steps come as
    often as there are enough photos, the writing as often as an admin chose."""
    s, c = pipe.settings, pipe.conn
    if not s.auto or not owners or busy(c) or any(r["asked_by"] is None for r in opened(c)):
        return None
    since = date.fromisoformat(s.auto["since"])
    trips = roots(c, {"people": sorted(owners), "since": since, "until": None})
    many = score.enough(pipe, owners, trips)
    steps = [x for x in STEPS if (many if x != "write" else _writes(pipe, trips, many))]
    if not steps:
        return None
    used = float(c.execute("SELECT COALESCE(sum(m.cost_usd),0) FROM almanac.model_call m JOIN almanac.work w ON w.id = m.work_id WHERE w.asked_by IS NULL AND m.created_at > now() - interval '30 days'").fetchone()[0])
    left = min(s.auto["usd"] - used, s.budget_usd - Ledger(c).spent() - credits.aside(c))  # what people were given stays for them
    if left < 0.01:
        return None
    run = {"since": since, "until": None, "people": sorted(owners), "steps": steps}
    if many:
        c.execute("DELETE FROM almanac.gathering WHERE kind='score'")
    return c.execute("INSERT INTO almanac.work (since, people, steps, look, told, limit_usd, state, went_at) VALUES (%s,%s,%s,%s,%s,%s,'sending',now()) RETURNING id",
                     (run["since"], run["people"], run["steps"], not s.auto["unseen"], s.auto["to"], round(left - 0.005, 2))).fetchone()[0]


def _skipped(conn, bad: dict, user: UUID | None = None) -> list[dict]:
    """The trips a run passed over, by the name that needs no writer."""
    out = []
    for t, title, kind, facts, first, last, there in conn.execute("SELECT id, title, kind, facts, first_day, last_day, %s::uuid IS NULL OR %s = ANY(members) FROM almanac.trip WHERE id = ANY(%s) ORDER BY first_day DESC", (user, user, list(bad))):
        name = "A trip of others" if not there else title or describe.title(describe.facts(facts["stops"], [], facts["people"], facts["home"], kind, facts.get("land"), facts.get("start")))
        out.append({"trip": t, "title": f"{name}, {describe.when((first - EPOCH).days, (last - EPOCH).days)}", "why": bad[t]})
    return out


# --- what the page shows ----------------------------------------------------------------------------------------

def alive(conn, name: str, about: dict | None = None) -> None:
    conn.execute("INSERT INTO almanac.alive (name, about) VALUES (%s,%s) ON CONFLICT (name) DO UPDATE SET at=now(), about=CASE WHEN %s THEN excluded.about ELSE alive.about END", (name, Jsonb(about or {}), about is not None))


def shown(pipe, limit: int = 10, user: UUID | None = None) -> list[dict]:
    """The open runs and those before them, newest first, each with how far it is. user: whose page it is. Of the runs of others somebody who does
    not manage sees only that they are there; and nobody the title of a trip they were not on."""
    c, out, names = pipe.conn, [], pipe.db.user_names()
    all_ = user is None or credits.manages(c, user)
    for r in c.cursor(row_factory=dict_row).execute("SELECT * FROM (SELECT *, state = ANY(%s) AS here, row_number() OVER (PARTITION BY state = ANY(%s) ORDER BY id DESC) AS n FROM almanac.work WHERE %s OR asked_by = %s OR state = ANY(%s)) x "
                                                    "WHERE here OR n <= %s ORDER BY id DESC", (list(OPEN), list(OPEN), all_, user, list(OPEN), limit)).fetchall():
        mine = all_ or r["asked_by"] == user
        about = {"id": r["id"], "by": str(r["asked_by"]) if r["asked_by"] else None, "who": names.get(r["asked_by"]), "state": r["state"], "may": mine, "place": place(c, r["id"]) if r["state"] == "line" else None}
        if not mine:
            out.append(about)
            continue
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
            steps.append({"step": s, "laid": bool(laid), "done": j.get("done", 0), "failed": j.get("dead", 0) if r["state"] != "stopped" else 0, "of": open_ + ended, "usd": float(paid.get(s, 0)), "ahead": _ahead(c, r, open_) if s == "write" else None,
                          "minutes": round(open_ * took / ended / 60) if r["state"] == "sending" and ended > 20 and open_ else None})
        error = c.execute("SELECT last_error FROM almanac.job WHERE work_id=%s AND last_error IS NOT NULL AND state IN ('queued','dead') ORDER BY state='dead' DESC, id DESC LIMIT 1", (r["id"],)).fetchone() if r["state"] in OPEN else None
        look = _unlooked(pipe, r) if r["state"] in ("sending", "line", "look") and r["look"] and "label" in r["done"].get("laid", {}) and not r["done"].get("unlooked") else 0
        asked = c.execute("SELECT id, usd, note, asked_at FROM almanac.request WHERE key=%s AND state='open'", (f"run:{r['id']}",)).fetchone()
        said = c.execute("SELECT answer FROM (SELECT * FROM almanac.request WHERE key=%s ORDER BY id DESC LIMIT 1) x WHERE state='declined'", (f"run:{r['id']}",)).fetchone() if r["state"] in ("ready", "paused") else None
        out.append({**about, "still": still(c, r), "asked": asked and {"id": asked[0], "usd": float(asked[1]), "note": asked[2], "at": asked[3].isoformat()}, "declined": said and (said[0] or ""), "since": r["since"].isoformat(), "until": r["until"] and r["until"].isoformat(), "people": [str(x) for x in r["people"]],
                    "steps": steps, "look": r["look"], "problem": r["problem"], "error": error and error[0], "limit": r["limit_usd"] and float(r["limit_usd"]), "spent": spent(c, r["id"]), "to_look": look, "skipped": _skipped(c, r["done"].get("skipped") or {}, user),
                    **{k: r["done"].get(k) for k in ("price", "sorted", "to_sort", "sorting")}, **{k: r[k] and r[k].isoformat() for k in ("asked_at", "went_at", "ended_at", "starts_at")}})
    return out
