"""The queue as people see it, and what is written straight into Immich's database where a key is missing."""
import json
from dataclasses import replace
from uuid import UUID, uuid4

import pytest

from almanac import waiting, watch
from almanac.jobs import NotReady, Queue
from almanac.publish import scores
from almanac.source import direct
from almanac.web.admin import Admin

from test_pipeline import world  # noqa: F401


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
