"""The runner. It does what an admin asked for on the page (almanac.work), and, if they switched that on, looks for changes in Immich by
itself and works on what is new. Nothing that costs money begins without one of the two. Albums are proposals until a person makes them."""
from __future__ import annotations

import os
import signal
import threading
import time
from contextlib import closing
from uuid import UUID

import psycopg

from almanac import credits, heard, instance, known, late, lend, live, people as faces, profile, readers, work
from almanac.jobs import Queue
from almanac.ledger import Ledger
from almanac.pipeline import Pipeline
from almanac.publish import scores, stacks
from almanac.similarity import raw
from almanac.source.direct import Direct
from almanac.quality import score

RULES = "6:"  # another number sorts every library once more: what a photo needs to count has changed, or what is noted of a trip
TURN = 5  # seconds until another choice of how often to look for RAW and finished pictures is noticed
LOOK, STEP = 60, 3  # seconds between looks at what waits for the worker and at new scores; and at what the page asks for


def people(pipe) -> list:
    """Those who have been through the setup page, or everybody if an admin said so. Otherwise nobody's library is worked on unasked."""
    return [u for u in pipe.db.user_names() if pipe.settings.everybody or profile.load(pipe.conn, u).done]


def said(conn, owners: list) -> str:
    """Changes whenever a person lets a held-back photo in or keeps one out, photos are lent to a trip, or somebody has another name: Immich
    knows nothing of that."""
    return conn.execute("SELECT concat((SELECT md5(string_agg(asset_id::text || fine, ',' ORDER BY asset_id)) FROM almanac.reviewed_asset WHERE owner_id = ANY(%(o)s)), '|', (SELECT md5(string_agg(concat(asset_id, how, told), ',' ORDER BY asset_id)) FROM almanac.late_photo WHERE owner_id = ANY(%(o)s)), '|', "
                        "(SELECT md5(string_agg(concat(id, state = 'back', photos), ',' ORDER BY id)) FROM almanac.lent WHERE state <> 'here' AND (owner_id = ANY(%(o)s) OR members && %(o)s)), '|', (SELECT md5(string_agg(concat(person, name), ',' ORDER BY person)) FROM almanac.face_name WHERE owner_id = ANY(%(o)s)))", {"o": owners}).fetchone()[0]


def build(pipe, report=print, who=None, since=None, step=lambda n, of, name: True) -> int | None:
    """Bring the trips of these people up to date (default: of everybody) if photos of theirs, or of those they share with, changed since,
    or if they were not sorted that far back yet. Free, and nothing leaves the server. step: told before each group; False ends it (None)."""
    due, state = {}, {}
    faces.refresh(pipe)
    late.look(pipe)
    since = min(since or pipe.settings.date_floor, pipe.settings.date_floor)
    for u in people(pipe) if who is None else who:
        ours = pipe.groups_of(u)
        owners = sorted({u, *(o for g in ours for o in g.contributors)})
        now = f"{RULES}near{pipe.settings.near}:{','.join(sorted(str(u)[:8] for u in lend.adding(pipe.conn, pipe.settings)))}:" + pipe.db.state(owners, pipe.settings.date_floor) + "|" + said(pipe.conn, owners)
        row = pipe.conn.execute("SELECT state, since FROM almanac.watched WHERE user_id=%s", (u,)).fetchone()
        if not row or row[0] != now or who is not None and (row[1] is None or row[1] > since):
            state[u] = (now, [(g.source, g.members, g.pool) for g in ours])
            due |= {(g.source, g.members, g.pool): g for g in ours}
    names, left = pipe.db.user_names(), dict.fromkeys(due)
    for n, (key, g) in enumerate(due.items()):
        if not step(n, len(due), " and ".join(names.get(m, "?") for m in g.members) if g.source != "album" else "a shared album"):
            return None
        report(g.source, len(g.members), pipe.build(g, 0))
        left.pop(key)
        for u in [u for u, (_, keys) in state.items() if not left.keys() & set(keys)]:  # a run that is broken off goes on from here
            now, _ = state.pop(u)
            pipe.withdraw_unlisted(u)
            pipe.conn.execute("INSERT INTO almanac.watched (user_id, state, since) VALUES (%s,%s,%s) ON CONFLICT (user_id) DO UPDATE SET state=excluded.state, since=excluded.since, at=now()", (u, now, pipe.settings.date_floor))
    if due:  # when everybody's occasions are known, also those of the others who were there
        for g in pipe.groups():
            if not step(len(due), len(due), "trips taken together"):
                return None
            if lend.auto(pipe, g):
                for x in pipe.groups():
                    if (x.source, x.members) == (g.source, g.members):
                        pipe.build_trips(x)
    return len(due)


def look(pipe) -> None:
    """Between two builds: what waits is still shared and not held back, new scores are used, and Immich hears of whom somebody named."""
    for u in people(pipe):
        pipe.recheck(u)
        score.use(pipe, u)
    known.plan(pipe)
    heard.look(pipe)


def money(pipe) -> None:
    """What a new month brings, requests nobody answered, and mails about both and about the budget."""
    c = pipe.conn
    credits.monthly(c)
    for key in credits.expire(c):
        if key.startswith("run:"):
            work.answered(pipe, int(key[4:]), False)
    credits.tell(c, pipe.db.user_names(), pipe.settings.budget_usd, Ledger(c).spent())


def pairs(conn, db, settings) -> int:
    """RAW and finished picture of one shot, stacked soon after both arrived, for people who asked for stacks. Everything else about new photos
    waits for the next build, also bursts: those take these pairs in, see almanac.publish.stacks."""
    n = 0
    for owner, in conn.execute("SELECT owner_id FROM almanac.user_setting WHERE (profile->>'stacks')::boolean").fetchall():
        rows = db.arrived(owner, settings.date_floor)
        if not any(new and not stacked for *_, stacked, new in rows):
            continue
        ids, files, when, liked, _, _ = zip(*rows)
        stacked, new, made = {r[0] for r in rows if r[4]}, {r[0] for r in rows if r[5]}, stacks.ours(conn, owner)
        for s in raw.shots(ids, files, when, liked):
            if stacked.isdisjoint(s) and not new.isdisjoint(s) and stacks.is_open(s, stacked, made):
                n += stacks.ask(conn, owner, [s])
    return n


def soon(settings, connect, stop) -> None:
    """Beside the builds, which take minutes. connect: gives new connections to both databases, (ours, ImmichDB)."""
    looked = None
    while not stop.is_set():
        try:
            conn, db = connect()
            with conn, closing(db):
                db.require_supported_version()
                while not stop.is_set():
                    now = instance.over(settings, conn)
                    if now.pairs_every and (looked is None or time.monotonic() - looked >= now.pairs_every):
                        looked = time.monotonic()
                        pairs(conn, db, now)
                    stop.wait(TURN)
        except Exception as e:  # a database restarted, or Immich was updated: stacks must not stop for good
            print("pairs:", type(e).__name__, flush=True)
            stop.wait(LOOK)


def straight(pipe, dsn: str | None) -> bool:
    """What waits because somebody's key is missing or may not, written into Immich's database instead. True: something was done."""
    settings, conn = pipe.settings, pipe.conn
    if not dsn or not settings.db_write:
        return False
    if names := conn.execute("SELECT owner_id, person, name, at FROM almanac.person_name WHERE state='here'").fetchall():
        counts = faces.own_names(pipe)  # not one that somebody changed in Immich since
        names = [n for n in names if (n[0], n[1]) in counts]
    job = (queue := Queue(conn)).claim("note", 900, stuck=(scores.NO_KEY, scores.MAY_NOT))
    if not names and not job:
        return False
    with psycopg.connect(dsn, autocommit=True) as immich:
        for owner, person, name, at in names:
            Direct(immich, owner).name_person(str(person), name)
            conn.execute("UPDATE almanac.person_name SET state='made' WHERE owner_id=%s AND person=%s AND at=%s", (owner, person, at))
        if job:
            owner = UUID(job.payload["owner"])
            try:
                scores.write(conn, Direct(immich, owner), owner, settings, lambda: queue.renew(job, 900))
                queue.complete(job)
            except psycopg.Error as e:
                queue.fail(job, f"{type(e).__name__} while writing into Immich's database", retry_in=600)
    return True


def run(settings, db, conn, every: int | None = None, once: bool = False, connect=None) -> None:
    """every: seconds between two looks for changes, and between two runs by themselves; None: as an admin chose on the page. connect: see soon."""
    stop, built, worked, looked, gets, grew = threading.Event(), None, None, 0.0, None, None
    if threading.current_thread() is threading.main_thread():
        for s in (signal.SIGTERM, signal.SIGINT):
            signal.signal(s, lambda *_: stop.set())
    pipe, dsn = Pipeline(settings, db, conn), os.environ.get("IMMICH_WRITE_DSN")
    if connect and not once:
        threading.Thread(target=soon, args=(settings, connect, stop), daemon=True).start()
    while not stop.is_set():
        work.alive(conn, "runner", {"writes": bool(dsn)})
        pipe.settings = instance.over(settings, conn)
        busy = work.tick(pipe, print) or straight(pipe, dsn)
        over = lambda last, seconds: last is None or time.monotonic() - last > (every or seconds)
        pay = bool(pipe.settings.auto) and over(worked, pipe.settings.every_hours * 3600) and not any(r["asked_by"] is None for r in work.opened(conn))
        # Sorting is free and does not wait for the paid work, nor for a run that waits for a person.
        if not work.busy(conn) and (over(built, pipe.settings.look_every * 60) or pay):
            pipe, built = Pipeline(settings, db, conn), time.monotonic()  # a new one each time: it remembers libraries
            build(pipe)
            if pay:
                worked = time.monotonic()
                busy = work.by_itself(pipe, people(pipe)) is not None
        if grew != (now := (built, conn.execute("SELECT max(ended_at) FROM almanac.work").fetchone()[0])):  # after new photos, scores or words
            live.follow(pipe)
            grew = now
        if gets != (now := (pipe.settings.gets, built)):  # after new photos and names, or another choice: who was there and has no album yet
            readers.all_follow(pipe)
            gets = now
        if time.monotonic() - looked > LOOK:
            look(pipe)
            money(pipe)
            looked = time.monotonic()
        if once and not busy:
            return
        if not busy:
            stop.wait(STEP)
