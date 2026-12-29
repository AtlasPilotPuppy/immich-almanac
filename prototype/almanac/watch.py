"""The runner. It does what an admin asked for on the page (almanac.work), and, if they switched that on, looks for changes in Immich by
itself and works on what is new. Nothing that costs money begins without one of the two. Albums are proposals until a person makes them."""
from __future__ import annotations

import hashlib
import json
import os
import signal
import threading
import time
from contextlib import closing
from datetime import datetime, timedelta
from uuid import UUID

import psycopg

from almanac import credits, heard, instance, known, late, lend, live, people as faces, profile, readers, work
from almanac.jobs import Queue
from almanac.ledger import Ledger
from almanac.pipeline import Pipeline
from almanac.publish import scores, stacks
from almanac.similarity import raw
from almanac.source.direct import Direct
from almanac.quality import ask, score

MENDS = 600      # seconds between two looks whether every contact sheet is there
SORT_TURN = 600  # seconds of sorting while a run stands still
RULES = "10:"  # another number sorts every library once more: what a photo needs to count has changed, or what is noted of a trip
NIGHT = timedelta(hours=3)  # the first look after this time of day sorts everything once more
TURN = 5  # seconds until another choice of how often to look for RAW and finished pictures is noticed
REST = 120  # seconds after which libraries nobody needed are let go: between two sorts there is mostly nothing to do
LOOK, STEP = 60, 3  # seconds between looks at what waits for the worker and at new scores; and at what the page asks for


def people(pipe) -> list:
    """Those who have been through the setup page, or everybody if an admin said so. Otherwise nobody's library is worked on unasked."""
    return [u for u in pipe.db.user_names() if pipe.settings.everybody or profile.load(pipe.conn, u).done]


class Now:
    """What each library and each group of people looks like at this moment, in short. A sort does only what has another look than when it was sorted last, so
    everything that decides a result has to be in here. What is not, such as a file that went away or how much an occasion matters since it was written about,
    is seen by the sort of all things once a night."""

    def __init__(self, pipe):
        c, self.ours = pipe.conn, pipe.own_albums()
        self.photos, self.names, self.said, self.always = {}, {}, {}, f"{RULES}{pipe.settings.private_filter}:{(datetime.now() - NIGHT).date()}"
        said = {o: x for o, *x in c.execute(
            """SELECT u.o, concat_ws(',', r.x, l.x), n.x FROM unnest(%s::uuid[]) u(o)
               LEFT JOIN (SELECT owner_id, md5(string_agg(asset_id::text || fine, ',' ORDER BY asset_id)) x FROM almanac.reviewed_asset GROUP BY 1) r ON r.owner_id = u.o
               LEFT JOIN (SELECT owner_id, md5(string_agg(concat(asset_id, how, told, waits), ',' ORDER BY asset_id)) x FROM almanac.late_photo GROUP BY 1) l ON l.owner_id = u.o
               LEFT JOIN (SELECT owner_id, md5(string_agg(concat(person, name), ',' ORDER BY person)) x FROM almanac.face_name GROUP BY 1) n ON n.owner_id = u.o""", (pipe.db.owners(),))}
        for o, (photos, people_) in pipe.db.states(pipe.settings.date_floor).items():
            mine, called = said.get(o, ("", ""))
            self.photos[o], self.names[o], self.said[o] = f"{self.always}|{photos}|{mine}", f"{people_}|{called}", mine
        self.trips_too = f"near{pipe.settings.near}:{','.join(sorted(str(u)[:8] for u in lend.adding(c, pipe.settings)))}:{pipe.db.partners()}"
        self.albums, self.seen_by = pipe.db.album_states(), {a: set(who) for a, _, who, _ in pipe.db.albums()}
        self.lent = c.execute("SELECT owner_id, members, md5(concat(id, state = 'back', photos)) FROM almanac.lent WHERE state <> 'here' ORDER BY id").fetchall()
        self.pools = {}
        self.pipe = pipe

    def moments(self, owner) -> str:
        return hashlib.md5(self.photos.get(owner, "").encode()).hexdigest()

    def trips(self, g) -> str:
        if g not in self.pools:
            self.pools[g] = self.pipe.deciders(g)
        whose, who = {*g.contributors, *self.pools[g]}, set(g.members)
        some = {*g.shared_albums, *g.pool, *(a for a, by in self.seen_by.items() if who <= by and a not in self.ours)}
        # Trips of an album come from its photos alone, whatever else those people took.
        photos = [self.always, *(self.said.get(o, "") for o in sorted(whose)), *(self.albums.get(a, ("", ""))[1] for a in sorted(g.pool))] if g.pool else [self.photos.get(o, "") for o in sorted(whose)]
        return hashlib.md5("|".join([self.trips_too, *photos, *(self.names.get(o, "") for o in sorted(whose | who)), *(f"{a}{self.albums.get(a, (None,))[0]}" for a in sorted(some)),
                                     *(x for o, by, x in self.lent if o in whose | who or who & set(by))]).encode()).hexdigest()


def _key(g) -> str:
    return "|".join((g.source, ",".join(map(str, g.members)), hashlib.md5(",".join(map(str, sorted(g.pool))).encode()).hexdigest()[:8] if g.pool else ""))


def _names(pipe) -> None:
    """Who is who, worked out again when a face, a person or a word about one changed. Between two of those it always comes out the same,
    so apart from once a night it is left alone."""
    c, s = pipe.conn, pipe.settings
    now = ((datetime.now() - NIGHT).date(), pipe.db.counted("person", "asset_face", "face_search", "user"), s.same_people, s.join_faces, c.execute(
        "SELECT sum(n_tup_ins + n_tup_upd + n_tup_del) FROM pg_stat_all_tables WHERE schemaname='almanac' AND relname = ANY(%s)", (["person_name", "same_face", "not_same", "somebody", "photo_person", "contact", "user_setting"],)).fetchone())
    if getattr(pipe.files, "named", None) != now:
        faces.refresh(pipe)
        pipe.files.named = now


def build(pipe, report=print, who=None, since=None, step=lambda n, of, name: True) -> int | None:
    """Bring the trips of these people up to date (default: of everybody) if photos of theirs, or of those they share with, changed since,
    or if they were not sorted that far back yet. Free, and nothing leaves the server. step: told before each group; False ends it (None).
    Returns how many groups were sorted."""
    _names(pipe)
    late.look(pipe)
    since = min(since or pipe.settings.date_floor, pipe.settings.date_floor)
    try:
        with pipe.db.once():
            n = _sort(pipe, report, people(pipe) if who is None else who, who is not None, since, step)
    except ask.GiveWay:
        return None
    finally:
        pipe.between = None  # what comes after the sort is finished, whoever waits
    if not n:
        return n
    groups_, changed = n
    for g in pipe.groups():  # when everybody's occasions are known, also those of the others who were there
        if not (_key(g) in groups_ or changed & lend.adding(pipe.conn, pipe.settings)):
            continue
        if not step(len(groups_), len(groups_), "trips taken together"):
            return None
        if lend.auto(pipe, g):
            for x in pipe.groups():
                if (x.source, x.members) == (g.source, g.members):
                    pipe.build_trips(x)
    return len(groups_)


def giving_way(pipe, writes: bool):
    """For a sort that nobody waits for: says how far it is, and ends when a run has something to do. An old library can take an hour."""
    at, began = {}, time.monotonic()

    def going() -> bool:
        work.alive(pipe.conn, "runner", {"writes": writes, "sorting": at})
        mended(pipe)
        # A run that stands still may be waiting for the runner itself, so it gets a turn every now and then.
        return not work.busy(pipe.conn) or time.monotonic() - began < SORT_TURN and work.stuck(pipe.conn)

    def step(n, of, _):
        at.update(n=n, of=of, photo=0, photos=0)
        return going()

    def between(n, of):
        at.update(photo=n, photos=of)
        if not going():
            raise ask.GiveWay
    pipe.between = between
    return step


def _sort(pipe, report, who, asked: bool, since, step):
    """(the groups that were sorted, whose photos changed); 0 if nothing was to do, None if it was ended."""
    now, every, due, state, stale = Now(pipe), pipe.groups(), {}, {}, set()
    had = {u: (s, far) for u, s, far in pipe.conn.execute("SELECT user_id, state, since FROM almanac.watched WHERE user_id = ANY(%s)", (list(who),))}
    for u in who:
        ours, (was, far) = pipe.groups_of(u, every), had.get(u, ("", None))
        was = json.loads(was) if was.startswith("{") and not (asked and (far is None or far > since)) else {}
        want = {_key(g): now.trips(g) for g in ours} | {f"moments {o}": now.moments(o) for g in ours if not g.pool for o in g.contributors}
        if want != was:
            state[u] = want, {_key(g) for g in ours if was.get(_key(g)) != want[_key(g)]}
            due |= {_key(g): g for g in ours if _key(g) in state[u][1]}
            stale |= {o for g in ours if not g.pool for o in g.contributors if was.get(f"moments {o}") != want[f"moments {o}"]}
    names, left, changed = pipe.db.user_names(), set(due), set(stale)

    def noted():
        for u in [u for u, (_, keys) in state.items() if not left & keys]:  # a run that is broken off goes on from here
            want, _ = state.pop(u)
            pipe.withdraw_unlisted(u)
            pipe.conn.execute("INSERT INTO almanac.watched (user_id, state, since) VALUES (%s,%s,%s) ON CONFLICT (user_id) DO UPDATE SET state=excluded.state, since=excluded.since, at=now()", (u, json.dumps(want), pipe.settings.date_floor))
    noted()
    for n, (key, g) in enumerate(due.items()):
        if not step(n, len(due), " and ".join(names.get(m, "?") for m in g.members) if g.source != "album" else "a shared album"):
            return None
        report(g.source, len(g.members), pipe.build(g, 0, changed=stale))
        left.remove(key)
        noted()
    return (set(due), changed) if due else 0


def mended(pipe) -> None:
    """Also between two libraries of a long sort: what is written meanwhile needs its sheets."""
    if time.monotonic() - getattr(pipe.files, "mended", -MENDS) >= MENDS:
        pipe.files.mended = time.monotonic()
        if n := pipe.mend():
            print("sheets drawn again", n)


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
    work.tell(c)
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
    stop, built, worked, looked, gets, grew, news = threading.Event(), None, None, 0.0, None, None, 0
    if threading.current_thread() is threading.main_thread():
        for s in (signal.SIGTERM, signal.SIGINT):
            signal.signal(s, lambda *_: stop.set())
    pipe, dsn = Pipeline(settings, db, conn), os.environ.get("IMMICH_WRITE_DSN")
    if connect and not once:
        threading.Thread(target=soon, args=(settings, connect, stop), daemon=True).start()
    while not stop.is_set():
        work.alive(conn, "runner", {"writes": bool(dsn)})
        pipe.settings = instance.over(settings, conn)
        mended(pipe)
        if time.monotonic() - getattr(pipe.files, "settled", -LOOK) >= LOOK:
            pipe.files.settled = time.monotonic()
            score.settle(pipe)
        busy = work.tick(pipe, print) or straight(pipe, dsn)
        over = lambda last, seconds: last is None or time.monotonic() - last > (every or seconds)
        pay = bool(pipe.settings.auto) and over(worked, pipe.settings.every_hours * 3600) and not any(r["asked_by"] is None for r in work.opened(conn))
        # Sorting is free and does not wait for the paid work, nor for a run that waits for a person or stands still.
        if (not work.busy(conn) or work.stuck(conn)) and (over(built, pipe.settings.look_every * 60) or pay):
            pipe, built = pipe.anew(), time.monotonic()  # a new one each time: it remembers libraries
            if (n := build(pipe, step=giving_way(pipe, bool(dsn)))) is None:
                built = None  # a run goes first, and then this goes on from here
            news += bool(n)
            if pay and n is not None:
                worked = time.monotonic()
                busy = work.by_itself(pipe, people(pipe)) is not None
        if grew != (now := (news, conn.execute("SELECT max(ended_at) FROM almanac.work").fetchone()[0])):  # after new photos, scores or words
            live.follow(pipe)
            grew = now
        if gets != (now := (pipe.settings.gets, news, conn.execute("SELECT md5(string_agg(id, ',' ORDER BY id)) FROM almanac.trip WHERE status='published'").fetchone()[0])):  # after new photos, names or albums, or another choice: who was there and has no album yet
            readers.all_follow(pipe)
            gets = now
        if time.monotonic() - looked > LOOK:
            look(pipe)
            money(pipe)
            looked = time.monotonic()
        if once and not busy:
            return
        if not busy:
            pipe.rest(REST)
            stop.wait(STEP)
