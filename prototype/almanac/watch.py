"""The runner. It does what an admin asked for on the page (almanac.work), and, if they switched that on, looks for changes in Immich by
itself and works on what is new. Nothing that costs money begins without one of the two. Albums are proposals until a person makes them."""
from __future__ import annotations

import os
import signal
import threading
import time
from uuid import UUID

import psycopg

from almanac import instance, late, lend, people as faces, profile, readers, work
from almanac.jobs import Queue
from almanac.pipeline import Pipeline
from almanac.publish import scores
from almanac.source.direct import Direct
from almanac.quality import score

RULES = "5:"  # another number sorts every library once more: what a photo needs to count has changed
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
    """Between two builds: what waits is still shared and not held back, and new scores are used."""
    for u in people(pipe):
        pipe.recheck(u)
        score.use(pipe, u)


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
                scores.write(conn, Direct(immich, owner), owner, settings.write_back, lambda: queue.renew(job, 900))
                queue.complete(job)
            except psycopg.Error as e:
                queue.fail(job, f"{type(e).__name__} while writing into Immich's database", retry_in=600)
    return True


def run(settings, db, conn, every: int | None = None, once: bool = False) -> None:
    """every: seconds between two looks for changes; None: as an admin chose on the page, 12 hours if nobody did."""
    stop, built, looked, gets = threading.Event(), None, 0.0, None
    if threading.current_thread() is threading.main_thread():
        for s in (signal.SIGTERM, signal.SIGINT):
            signal.signal(s, lambda *_: stop.set())
    pipe, dsn = Pipeline(settings, db, conn), os.environ.get("IMMICH_WRITE_DSN")
    while not stop.is_set():
        work.alive(conn, "runner", {"writes": bool(dsn)})
        pipe.settings = instance.over(settings, conn)
        busy = work.tick(pipe, print) or straight(pipe, dsn)
        if pipe.settings.auto and not work.current(conn) and (built is None or time.monotonic() - built > (every or pipe.settings.every_hours * 3600)):
            pipe, built = Pipeline(settings, db, conn), time.monotonic()  # a new one each time: it remembers libraries
            build(pipe)
            busy = work.by_itself(pipe, people(pipe)) is not None
        if gets != (now := (pipe.settings.gets, built)):  # after new photos and names, or another choice: who was there and has no album yet
            readers.all_follow(pipe)
            gets = now
        if time.monotonic() - looked > LOOK:
            look(pipe)
            looked = time.monotonic()
        if once and not busy:
            return
        if not busy:
            stop.wait(STEP)
