"""Many at once: nobody waits for a long question of somebody else, and while somebody only reads, a question is asked once."""
import gzip
import http.client
import json
import threading
import time

import httpx
import pytest

from almanac import people
from almanac.lines import Lines
from almanac.pipeline import Pipeline
from almanac.source.db import ImmichDB
from almanac.web import SAID, People, only_asks
from almanac.web.access import Access
from almanac.web.app import server
from test_pipeline import world  # noqa: F401


@pytest.fixture
def lines(world):  # noqa: F811
    lines = Lines(world.dsn, 4)
    yield lines
    lines.close()


@pytest.fixture
def pages(world, lines):  # noqa: F811
    db = ImmichDB(world.dsn, many=True)
    pipe = Pipeline(world.settings, db, lines, world.pipe.index)
    yield People(pipe, Access(world.pipe.db, world.conn, world.a, "http://immich", httpx.MockTransport(lambda r: httpx.Response(500))))
    db.close()


def test_a_question_is_asked_once_until_something_changes(lines):
    ask = lambda: lines.execute("SELECT clock_timestamp(), ARRAY[1,2], %s::int", (5,)).fetchone()
    with lines.turn(reading=True):
        one = ask()
        one[1].append(3)  # what somebody does with it is their business
        assert ask()[0] == one[0] and ask()[1] == [1, 2]
        rows = lines.execute("SELECT n, clock_timestamp() FROM generate_series(1, 3) n")
        assert [n for n, _ in rows] == [1, 2, 3] and rows.fetchone() is None and rows.fetchall() == []
        lines.execute("CREATE TEMP TABLE x (n int)")
        assert ask()[0] != one[0]
    with lines.turn():
        assert ask()[0] != ask()[0]
    assert ask()[0] != ask()[0] and lines.memo is None
    with pytest.raises(RuntimeError):
        lines.cursor()


def test_a_broken_connection_is_replaced(lines):
    pid = lines.execute("SELECT pg_backend_pid()").fetchone()[0]
    with lines.turn():  # another one, as the first is waiting
        lines.execute("SELECT 1")
    Lines(lines._pool.conninfo, 1).execute("SELECT pg_terminate_backend(%s)", (pid,))
    time.sleep(0.2)
    assert lines.execute("SELECT 1").fetchone() == (1,)


def test_a_transaction_is_taken_back_as_a_whole(lines):
    lines.execute("INSERT INTO almanac.notice (key) VALUES ('here')")
    with pytest.raises(ZeroDivisionError), lines.transaction():
        lines.execute("DELETE FROM almanac.notice")
        raise ZeroDivisionError
    assert lines.execute("SELECT key FROM almanac.notice").fetchall() == [("here",)]


def test_who_looks_does_not_wait_for_who_changes(world, pages):  # noqa: F811
    first = pages.get(world.a, "trips")
    with pages.lock:  # somebody else's change takes its time
        got = []
        t = threading.Thread(target=lambda: got.append((pages.get(world.a, "trips"), pages.get(world.a, "progress"))))
        t.start()
        t.join(20)
    assert got and got[0][0] == first


def test_an_answer_is_given_again_only_while_nothing_has_changed(world, pages, monkeypatch):  # noqa: F811
    from almanac.web import Site
    n = []
    monkeypatch.setattr(Site, "listed", lambda self, ask: n.append(1) or [])
    for _ in range(3):
        pages.get(world.a, "trips")
    assert len(n) == 1
    pages.post(world.a, "views", {"views": []})  # their own change counts at once
    pages.get(world.a, "trips")
    assert len(n) == 2
    pages.get(world.b, "trips")  # and nobody gets the answer of somebody else
    assert len(n) == 3
    pages.get(world.b, "trips", {"skip": "24"})  # nor another page of it
    assert len(n) == 4


def test_what_a_program_wrote_shows_a_few_seconds_later_and_what_happens_in_immich_at_once(world, pages, monkeypatch):  # noqa: F811
    import almanac.web
    from almanac.web import Site
    n, stamp = [], [("said", 1), (1,)]
    monkeypatch.setattr(Site, "listed", lambda self, ask: n.append(1) or [])
    monkeypatch.setattr(pages, "_stamp", lambda: tuple(stamp))
    pages.get(world.a, "trips")
    stamp[1] = (2,)
    pages.get(world.a, "trips")
    assert len(n) == 1
    monkeypatch.setattr(almanac.web, "LATE", 0)
    pages.get(world.a, "trips")
    assert len(n) == 2
    monkeypatch.setattr(almanac.web, "LATE", 8)
    stamp[0] = ("said", 2)
    pages.get(world.a, "trips")
    assert len(n) == 3


def test_many_who_ask_the_same_at_once_wait_for_one_answer(world, pages, monkeypatch):  # noqa: F811
    from almanac.web import Site
    n, got = [], []
    monkeypatch.setattr(Site, "listed", lambda self, ask: n.append(1) or time.sleep(0.3) or ["here"])
    some = [threading.Thread(target=lambda: got.append(pages.get(world.a, "trips"))) for _ in range(6)]  # more than there are connections
    for t in some:
        t.start()
    for t in some:
        t.join(20)
    assert got == [["here"]] * 6 and len(n) == 1 and not pages._busy
    monkeypatch.setattr(Site, "listed", lambda self, ask: 1 / 0)
    pages.post(world.a, "views", {"views": []})
    with pytest.raises(ZeroDivisionError):
        pages.get(world.a, "trips")
    assert not pages._busy  # nobody waits for one that failed


def test_what_changes_something_waits_its_turn():
    for path in SAID:
        assert not only_asks(path, {"id": 1, "face": 1, "faces": 1, "user": 1, "end": 1, "owner": 1, "album": 1, "name": "x", "person": 1, "do": "go"}) or path in ("tags", "picks", "queued", "why", "costs", "words", "person", "photos", "spots", "held")
    assert only_asks("company", {"maybe": True}) and not only_asks("company", {"faces": [1], "with": 1}) and not only_asks("who", {"photo": 1, "name": "x"})
    assert only_asks("writing", {"trip": 1}) and not only_asks("writing", {"trip": 1, "do": "price"}) and not only_asks("profile", {})


def test_a_person_keeps_their_credits_apart_from_whoever_is_there_too(world):  # noqa: F811
    world.pipe.payer, seen = world.a, []
    t = threading.Thread(target=lambda: seen.append(world.pipe.payer))
    t.start()
    t.join()
    assert seen == [None] and world.pipe.payer == world.a


def test_joining_on_the_page_goes_by_faces_of_a_moment_ago_and_names_of_now(world, monkeypatch):  # noqa: F811
    pipe, n, real = world.pipe, [], world.pipe.db.average_faces
    monkeypatch.setattr(pipe.db, "average_faces", lambda k: n.append(1) or real(k))
    pipe.look_again = 60
    people.refresh(pipe)
    people.refresh(pipe)
    assert len(n) == 1


def test_the_browser_keeps_what_has_not_changed(world, pages, tmp_path):  # noqa: F811
    (tmp_path / "_next/static").mkdir(parents=True)
    (tmp_path / "index.html").write_text("the console")
    (tmp_path / "signin.html").write_text("sign in here")
    (tmp_path / "_next/static/a.js").write_text("a" * 5000)
    page, listens = server(pages, port=0, token="secret", web=tmp_path)
    runs = threading.Thread(target=page.run, kwargs={"sockets": [listens]}, daemon=True)
    runs.start()
    c = http.client.HTTPConnection("127.0.0.1", listens.getsockname()[1], timeout=30)

    def ask(path, **head):
        c.request("GET", path, headers={k.replace("_", "-"): v for k, v in head.items()})
        r = c.getresponse()
        return r.status, r.read(), r.headers
    try:
        me = ask("/secret/")[2]["Set-Cookie"].split(";")[0]
        kept = c.sock
        status, data, head = ask("/_next/static/a.js", Accept_Encoding="gzip")
        assert status == 200 and gzip.decompress(data) == b"a" * 5000 and "immutable" in head["Cache-Control"] and head["Content-Type"].startswith("text/javascript")
        status, data, head = ask("/", Cookie=me)
        assert data == b"the console" and "no-cache" in head["Cache-Control"] and "default-src 'self'" in head["Content-Security-Policy"]
        assert ask("/", Cookie=me, If_None_Match=head["ETag"])[:2] == (304, b"") and ask("/", If_None_Match=head["ETag"])[1] == b"sign in here"
        status, data, head = ask("/api/state", Cookie=me)
        assert json.loads(data)["user"] == str(world.a) and head["Cache-Control"] == "private, no-cache" and "Cookie" in head["Vary"] and head["X-Frame-Options"] == "DENY"
        assert ask("/api/state", Cookie=me, If_None_Match=head["ETag"])[0] == 304 and ask("/api/state", If_None_Match=head["ETag"])[0] == 401
        assert ask("/%00.js")[0] == ask("/%2e%2e/x.js")[0] == 404
        assert c.sock is kept  # all of it over one connection
    finally:
        c.close()
        page.should_exit = True
        runs.join(10)
