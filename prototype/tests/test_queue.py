"""The queue as people see it, and what is written straight into Immich's database where a key is missing."""
import json
from dataclasses import replace
from uuid import UUID, uuid4

import pytest

from almanac import waiting, watch
from almanac.jobs import NotReady, Queue
from almanac.publish import scores
from almanac.source import direct
from almanac.web import Site
from almanac.web.admin import Admin

from test_pipeline import FAR, world  # noqa: F401


def test_what_waits_says_for_whom_and_can_be_tried_again(world):  # noqa: F811
    c, q = world.conn, Queue(world.conn)
    q.enqueue("note", "a", {"owner": str(world.a)})
    q.release(q.claim("note"), scores.NO_KEY, 600)
    q.enqueue("detect", "b"), q.enqueue("detect", "c")
    c.execute("UPDATE almanac.job SET state='dead', last_error='OSError: /secret/path' WHERE key='b'")
    c.execute("UPDATE almanac.job SET state='dead', last_error=%s WHERE key='c'", (waiting.ENDED[1],))
    see = lambda: {(g["kind"], g["state"]): g for g in Admin(world.pipe, world.a).queue()["groups"]}
    note, failed = see()["note", "waiting"], see()["detect", "failed"]
    assert note["needs"] == "key" and note["who"] == ["Test User"] and note["again"], note
    assert failed["n"] == 1 and failed["error"] is None and not failed["again"], "only admins read errors, and what costs money waits for a run"
    assert q.claim("note") is None and waiting.again(world.pipe, "note", "waiting") == 1 and q.claim("note").key == "a"
    assert waiting.again(world.pipe, "detect", "failed") == 0
    with pytest.raises(ValueError):
        waiting.again(world.pipe, "everything", "failed")
    c.execute('UPDATE public."user" SET "isAdmin"=true WHERE id=%s', (world.a,))
    assert see()["detect", "failed"]["error"].startswith("OSError")


def test_each_photo_of_a_trip_says_what_it_waits_for(world):  # noqa: F811
    c, pipe, q = world.conn, world.pipe, Queue(world.conn)
    pipe.build(world.group(), 0)
    t = next(t["id"] for t in pipe.trips(world.group().members, "partners") if t["kind"] == "trip")
    see = lambda who=world.a: Site(pipe, who).post("queued", {"trip": t})
    assert see() == {"new": 0, "every": pipe.settings.look_every, "photos": {}}
    for day in (31, 31, 5):  # two on a day of the trip, one long before
        world.photo(world.b, day, FAR, "Faraway", "Beyond", minutes=300 + day)
    c.execute('UPDATE public.asset SET visibility=\'hidden\' WHERE id=%s', (world.photo(world.b, 31, FAR, "Faraway", "Beyond", minutes=500),))
    assert see()["new"] == 2, "only counted: nobody checked them yet"
    rows = c.execute("SELECT x.asset_id, a.moment_id FROM almanac.trip_asset x JOIN almanac.moment_asset a USING (asset_id) WHERE x.trip_id=%s ORDER BY x.position", (t,)).fetchall()
    (one, moment), other = rows[0], next(r for r in rows if r[1] != rows[0][1])
    q.enqueue("score", "s", {"photo": str(one)}), q.enqueue("detect", "d", {"moment": moment})
    q.enqueue("score", "o", {"photo": str(uuid4())}), q.enqueue("score", "l", {"photo": str(other[0])})
    c.execute("UPDATE almanac.job SET last_error='the budget is used up' WHERE key='l'")
    got = see()["photos"]
    assert got[str(one)] == [("label", None), ("score", None)] and got[str(other[0])] == [("score", "The budget is used up.")]
    assert set(got) == {str(a) for a, m in rows if m == moment} | {str(other[0])}
    # The words about an occasion belong to its best picture that is in the album.
    c.execute("DELETE FROM almanac.job")
    best = c.execute("SELECT x.asset_id FROM almanac.trip_asset x JOIN almanac.moment_asset a USING (asset_id) WHERE x.trip_id=%s AND a.moment_id=%s ORDER BY x.asset_id LIMIT 1", (t, other[1])).fetchone()[0]
    c.execute("UPDATE almanac.trip_asset SET chosen='album', short=true, value=CASE WHEN asset_id=%s THEN 9 ELSE 1 END WHERE trip_id=%s", (best, t))
    c.execute("INSERT INTO almanac.caption (id, trip_id, part_id, kind, position, moments, owners, photos, card, people, builds_on) VALUES ('0123456789abcdef',%s,%s,'occasion',1,%s,%s,'{}','{}','{}','{}')", (t, t, [other[1]], [world.a]))
    q.enqueue("caption", "c", {"caption": "0123456789abcdef"})
    assert see()["photos"] == {str(best): [("caption", None)]}
    q.complete(q.claim("caption"))
    assert see()["photos"] == {}
    with pytest.raises(ValueError):
        see(world.stranger)


def test_only_what_waits_for_a_key_goes_straight_into_the_database(world, monkeypatch):  # noqa: F811
    c, q, wrote = world.conn, Queue(world.conn), []
    person = uuid4()

    class Straight:
        def __init__(self, conn, owner): self.owner = owner
        def name_person(self, person, name): wrote.append((self.owner, UUID(person), name))
    monkeypatch.setattr(watch, "Direct", Straight)
    monkeypatch.setattr(watch.psycopg, "connect", lambda *a, **k: __import__("contextlib").nullcontext())
    monkeypatch.setattr(watch.scores, "write", lambda conn, api, owner, on, going: wrote.append(("scores", owner, on)))
    q.enqueue("note", str(world.a), {"owner": str(world.a)})
    c.execute("INSERT INTO almanac.person_name (owner_id, person, name, state) VALUES (%s,%s,'Kim','here')", (world.a, person))
    assert not watch.straight(world.pipe, "dsn"), "the setting is off"
    world.pipe.settings = replace(world.pipe.settings, db_write=True, write_back=True)
    assert not watch.straight(world.pipe, None) and watch.straight(world.pipe, "dsn") and wrote == [(world.a, person, "Kim")], "a job nobody tried is the worker's"
    q.release(q.claim("note"), scores.MAY_NOT, 600)
    assert watch.straight(world.pipe, "dsn") and wrote[1:] == [("scores", world.a, world.pipe.settings)] and not watch.straight(world.pipe, "dsn")


def test_only_tags_of_ours():
    with pytest.raises(ValueError):
        direct.Direct(None, uuid4()).tags(["Holidays"])


def test_what_is_asked_for_while_it_is_done_is_done_once_more(world):  # noqa: F811
    q = Queue(world.conn)
    ask = lambda **more: q.enqueue("mail", "x", {"n": 2}, again=True, **more)
    q.enqueue("mail", "x", {"n": 1})
    job = q.claim("mail")
    assert not ask(), "only for those that may be done twice"
    assert ask(rerun=True) and q.claim("mail") is None, "but not at the same time"
    assert q.complete(job)
    job = q.claim("mail")
    assert job.payload == {"n": 2} and job.attempts == 1 and q.complete(job) and q.claim("mail") is None
    # The last attempt failed, but somebody asked again meanwhile.
    ask()
    world.conn.execute("UPDATE almanac.job SET max_attempts=1")
    job = q.claim("mail")
    assert ask(rerun=True) and q.fail(job, "x", 0) and q.counts("mail") == {"queued": 1}
    # The same when the worker died with it.
    job = q.claim("mail")
    assert job.attempts == 1 and ask(rerun=True)
    world.conn.execute("UPDATE almanac.job SET lease_until=now() - interval '1 second'")
    assert q.bury() == 0 and not q.complete(job), "it is no longer that worker's"
    job = q.claim("mail")
    world.conn.execute("UPDATE almanac.job SET lease_until=now() - interval '1 second'")
    assert job and q.bury() == 1 and q.counts("mail") == {"dead": 1}, "nobody asked again"
