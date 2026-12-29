"""A sort does, asks and writes only what is needed, and it comes out as if everything had been done anew."""
import threading
import time
from datetime import timedelta

import psycopg
import pytest

from almanac import profile, sheets, watch, worker
from almanac.jobs import Queue
from almanac.pipeline import Pipeline
from test_pipeline import FAR, HOME, world  # noqa: F401

TABLES = ("moment", "moment_asset", "trip", "trip_asset", "trip_moment", "watched", "held_asset")


def rows(world):  # noqa: F811
    """{table: {row: its version}}. Postgres gives a row another version with each write, also with one that changes nothing."""
    return {t: {tuple(map(str, r[1:])): str(r[0]) for r in world.conn.execute(f"SELECT xmin, * FROM almanac.{t}")} for t in TABLES}


def result(world):  # noqa: F811
    q = lambda sql: sorted(map(str, world.conn.execute(sql).fetchall()))
    return [q("SELECT id, owner_id, starts_at, ends_at, context FROM almanac.moment"), q("SELECT moment_id, asset_id, position, left_out FROM almanac.moment_asset"),
            q("SELECT id, members, source, first_day, last_day, kind, parent, facts, status, cover FROM almanac.trip"),
            q("SELECT trip_id, asset_id, position, short, chosen, value FROM almanac.trip_asset"), q("SELECT * FROM almanac.trip_moment")]


@pytest.fixture
def sorted_(world, monkeypatch):  # noqa: F811
    """Everybody is sorted. did: what the sorts after that worked on."""
    for u in (world.a, world.b, world.c):
        profile.save(world.conn, u, profile.Profile(consent=True, done=True))
    world.did = {"groups": [], "moments": []}
    group, moments = Pipeline.build, Pipeline.build_moments
    monkeypatch.setattr(Pipeline, "build", lambda self, g, *a, **k: world.did["groups"].append((g.source, g.members)) or group(self, g, *a, **k))
    monkeypatch.setattr(Pipeline, "build_moments", lambda self, u, *a, **k: world.did["moments"].append(u) or moments(self, u, *a, **k))

    def go():
        world.did["groups"].clear()
        world.did["moments"].clear()
        world.pipe = world.pipe.anew()
        return watch.build(world.pipe, lambda *_: None)
    world.go = go
    assert go() > 0
    return world


def test_nothing_new_writes_nothing_and_asks_little(sorted_, monkeypatch):
    w, before, asked, execute = sorted_, rows(sorted_), [], psycopg.Cursor.execute
    monkeypatch.setattr(psycopg.Cursor, "execute", lambda self, q, *a, **k: asked.append(str(q)) or execute(self, q, *a, **k))
    assert w.go() == 0 and w.did == {"groups": [], "moments": []}
    n = len(asked)
    assert n < 60 and not [q for q in asked if "extract(epoch" in q and "latitude" in q], "no library is read"
    monkeypatch.undo()
    assert rows(w) == before


def test_one_photo_touches_only_its_trip(sorted_):
    w = sorted_
    w.photo(w.stranger, 3, HOME, "Hometown", "Home")
    assert w.go() == 0, "somebody who never set anything up is nobody's business"
    before = rows(w)
    w.photo(w.b, 32, FAR, "Faraway", "Beyond", minutes=50)
    assert w.go() > 0
    assert w.did["moments"] == [w.b], "the moments of the others stay as they are"
    after = rows(w)
    new = {t: len(after[t].items() - before[t].items()) for t in TABLES}
    assert 0 < new["moment_asset"] <= 12 and new["moment"] <= 2 and 0 < new["trip"] <= 4, new
    kept = {t: len(after[t].items() & before[t].items()) for t in TABLES}
    assert kept["moment_asset"] >= len(before["moment_asset"]) - 11 and kept["trip_moment"] == len(before["trip_moment"]), kept


def test_what_was_left_alone_comes_out_as_if_it_had_been_done(sorted_):
    w = sorted_
    c = w.conn
    w.photo(w.a, 31, FAR, "Faraway", "Beyond", minutes=90)
    w.go()
    c.execute('UPDATE public.asset SET "deletedAt"=now() WHERE id=%s', (w.theirs[0],))
    w.go()
    c.execute('UPDATE public.asset_exif SET latitude=%s WHERE "assetId"=%s', (FAR[0] + 0.5, w.theirs[1]))
    assert w.go() > 0 and w.did["moments"] == [w.b], "a place that somebody corrected"
    c.execute('UPDATE public.asset_exif SET rating=4 WHERE "assetId"=%s', (w.theirs[1],))
    assert w.go() == 0, "stars change no trip"
    w.photo(w.b, 60, FAR, "Faraway", "Beyond")
    w.photo(w.b, 61, FAR, "Faraway", "Beyond")
    w.go()
    now = result(w)
    c.execute("DELETE FROM almanac.watched")
    assert w.go() > 0 and result(w) == now
    for t in ("trip", "moment"):
        c.execute(f"DELETE FROM almanac.{t}")
    c.execute("DELETE FROM almanac.watched")
    assert w.go() > 0 and result(w) == now, "also from nothing"


def test_one_album_is_looked_at_for_its_own_photos_only(sorted_):
    w, c = sorted_, sorted_.conn

    def album(name, photos):
        a = c.execute('INSERT INTO public.album ("albumName") VALUES (%s) RETURNING id', (name,)).fetchone()[0]
        for u, role in ((w.a, "owner"), (w.b, "editor"), (w.stranger, "viewer")):
            c.execute('INSERT INTO public.album_user ("albumId", "userId", role) VALUES (%s,%s,%s)', (a, u, role))
        for p in photos:
            c.execute('INSERT INTO public.album_asset ("albumId", "assetId") VALUES (%s,%s)', (a, p))
        return a
    trip = [w.photo(u, d, FAR, "Faraway", "Beyond", minutes=n + 40) for u in (w.a, w.b) for d in (30, 31, 32) for n in range(5)]
    one = album("One", trip + [w.photo(w.b, n % 25, HOME, "Hometown", "Home", minutes=n + 5) for n in range(40)])  # so that a home is known here
    w.go()
    pools = [g for g in w.pipe.groups_of(w.a) if g.pool]
    assert pools and ("album", pools[0].members) in w.did["groups"]
    w.photo(w.a, 5, HOME, "Hometown", "Home", minutes=7)
    w.go()
    assert not [g for g in w.did["groups"] if g[0] == "album"], "it is not in the album"
    late = w.photo(w.a, 31, FAR, "Faraway", "Beyond", minutes=55)
    w.go()
    c.execute('INSERT INTO public.album_asset ("albumId", "assetId") VALUES (%s,%s)', (one, late))
    w.go()
    assert ("album", pools[0].members) in w.did["groups"] and not w.did["moments"], "no library changed"
    assert c.execute("SELECT 1 FROM almanac.trip_asset a JOIN almanac.trip t ON t.id = a.trip_id WHERE t.source='album' AND a.asset_id=%s", (late,)).fetchone()
    c.execute('UPDATE public.asset SET "deletedAt"=now() WHERE id=%s', (late,))
    w.go()
    assert ("album", pools[0].members) in w.did["groups"], "one of its photos went away"


def test_a_night_sorts_everything_and_finds_nothing_to_write(sorted_, monkeypatch):
    w = sorted_
    before = rows(w)
    monkeypatch.setattr(watch, "NIGHT", watch.NIGHT - timedelta(days=1))
    assert w.go() > 0 and set(w.did["moments"]) >= {w.a, w.b}
    after = rows(w)
    assert {t: sorted(after[t].items() - before[t].items())[:2] for t in TABLES if t != "watched"} == {t: [] for t in TABLES if t != "watched"}
    assert w.go() == 0


def test_a_sort_that_was_ended_goes_on_where_it_stopped(sorted_):
    w = sorted_
    w.photo(w.a, 32, FAR, "Faraway", "Beyond", minutes=55)
    w.photo(w.b, 32, FAR, "Faraway", "Beyond", minutes=56)
    turns = []
    w.pipe = w.pipe.anew()
    assert watch.build(w.pipe, lambda *_: None, step=lambda n, of, name: turns.append(of) or n < 1) is None
    assert w.go() > 0
    now = result(w)
    w.conn.execute("DELETE FROM almanac.watched")
    w.go()
    assert result(w) == now and w.go() == 0


def test_what_somebody_decided_stays_when_photos_come(sorted_):
    w, c = sorted_, sorted_.conn
    trip, = c.execute("SELECT id FROM almanac.trip WHERE source='partners' AND kind='trip' LIMIT 1").fetchone()
    c.execute("UPDATE almanac.trip SET status='approved', title='Lake', open_until=NULL WHERE id=%s", (trip,))
    had = c.execute("SELECT asset_id, chosen FROM almanac.trip_asset WHERE trip_id=%s ORDER BY asset_id", (trip,)).fetchall()
    new = w.photo(w.a, 31, FAR, "Faraway", "Beyond", minutes=95)
    w.go()
    now = dict(c.execute("SELECT asset_id, chosen FROM almanac.trip_asset WHERE trip_id=%s", (trip,)).fetchall())
    assert {a: now.get(a) for a, _ in had} == dict(had)
    assert now.get(new) is not True, "it waits beside them"
    assert c.execute("SELECT status, title FROM almanac.trip WHERE id=%s", (trip,)).fetchone() == ("approved", "Lake")


def test_files_are_looked_for_once_a_day_but_a_folder_that_went_away_is_noticed(tmp_path, monkeypatch):
    clock, looked, real = [0.0], [], sheets.readable
    monkeypatch.setattr(sheets.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(sheets, "readable", lambda paths: looked.append(len(paths)) or real(paths))
    paths = [str(tmp_path / "in" / f"{n}.jpg") for n in range(200)]
    (tmp_path / "in").mkdir()
    for p in paths[:-1]:
        open(p, "w").write("x")
    files = sheets.Files()
    assert files.readable([*paths, None]) == [True] * 199 + [False, False]
    looked.clear()
    assert files.readable(paths) == [True] * 199 + [False] and sum(looked) <= 60
    open(paths[-1], "w").write("x")
    assert files.readable(paths) == [True] * 200, "one that came back"
    (tmp_path / "in").rename(tmp_path / "away")
    assert files.readable(paths) == [False] * 200
    (tmp_path / "away").rename(tmp_path / "in")
    assert files.readable(paths) == [True] * 200
    (tmp_path / "in" / "7.jpg").unlink()
    clock[0] += sheets.Files.AGAIN + 1
    assert files.readable(paths) == [n != 7 for n in range(200)]


def test_only_one_of_the_idle_workers_looks_and_all_wake_for_work(world, dsn, monkeypatch):  # noqa: F811
    asked, stop, look = [], threading.Event(), Queue.waiting
    monkeypatch.setattr(worker.Door, "EVERY", 0.1)
    monkeypatch.setattr(Queue, "waiting", lambda self, kinds: asked.append(1) or look(self, kinds))
    door, woke = worker.Door(["score", "detect"], stop), []

    def idle(n):
        with psycopg.connect(dsn, autocommit=True) as c:
            door.wait(Queue(c))
            woke.append(n)
    threads = [threading.Thread(target=idle, args=(n,)) for n in range(6)]
    for t in threads:
        t.start()
    time.sleep(0.6)
    quiet = len(asked)
    assert not woke and 3 <= quiet <= 7, "once each time, not once for each worker"
    Queue(world.conn).enqueue("detect", "x", {})
    for t in threads:
        t.join(timeout=5)
    assert sorted(woke) == list(range(6))
    stop.set()
    door.wait(Queue(world.conn))  # ends at once


def test_waiting_sees_what_a_claim_would_get(world):  # noqa: F811
    q, c = Queue(world.conn), world.conn
    assert q.waiting(["a", "b"]) == []
    q.enqueue("b", "1")
    q.enqueue("a", "1")
    assert q.waiting(["a", "b"]) == ["a", "b"] and q.waiting(["b"]) == ["b"]
    q.release(q.claim("a"), "no key", 600)
    assert q.waiting(["a", "b"]) == ["b"]
    q.claim("b", lease_seconds=0)
    assert q.waiting(["b"]) == ["b"], "whoever had it is gone"
    c.execute("UPDATE almanac.job SET attempts=max_attempts WHERE kind='b'")
    assert q.waiting(["b"]) == [] and q.claim("b") is None
    assert q.bury() == 1 and q.bury() == 0


def test_what_nobody_needs_is_let_go(world, monkeypatch):  # noqa: F811
    pipe = world.pipe
    pipe.build(world.group(), 10)
    before = result(world)
    assert pipe._libraries and not pipe.rest(60), "somebody just needed them"
    now, freed = time.monotonic(), []
    monkeypatch.setattr("almanac.pipeline.give_back", lambda: freed.append(1))
    monkeypatch.setattr(pipe, "_used", now - 61)
    pipe.looks = now, [("a", "face")]
    assert not pipe.rest(60), "nor while somebody looks at faces"
    pipe.looks = now - 61, [("a", "face")]
    assert pipe.rest(60) and not pipe._libraries and pipe.looks == (0.0, None) and freed == [1]
    assert not pipe.rest(0) and freed == [1], "nothing is left to let go of"
    pipe.build(world.group(), 10)
    assert result(world) == before and pipe._libraries, "read again, with the same result"


def test_the_runner_rests_between_two_sorts(world, monkeypatch):  # noqa: F811
    rested = []
    monkeypatch.setattr(Pipeline, "rest", lambda self, after: rested.append(after))
    stop = threading.Event()
    monkeypatch.setattr(watch.threading, "Event", lambda: stop)
    monkeypatch.setattr(stop, "wait", lambda seconds: stop.set())
    watch.run(world.settings, world.pipe.db, world.conn)
    assert rested == [watch.REST]
