"""A trip that goes on: open until everybody is home, cheap steps as it goes, words at the end, and an album that grows with it."""
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from psycopg.types.json import Jsonb

import test_pipeline
from almanac import choose, instance, live, watch, where, work
from almanac.moments import trips
from almanac.publish import albums
from almanac.quality import ask
from almanac.web import Site
from test_pipeline import FAR, HOME, world  # noqa: F401
from test_work import All, admin, turn  # noqa: F401


@pytest.fixture(autouse=True)
def lately(monkeypatch):
    """The trip of these two (days 30 to 32) ended yesterday."""
    monkeypatch.setattr(test_pipeline, "START", (datetime.now(timezone.utc) - timedelta(days=33)).replace(hour=12, minute=0, second=0, microsecond=0))


def build(world):  # noqa: F811
    world.pipe._libraries.clear()
    world.pipe.build(world.group(), 0)
    return next(t for t in world.pipe.trips(world.group().members, "partners") if t["kind"] == "trip")


def columns(world, tid, what):  # noqa: F811
    return world.conn.execute(f"SELECT {what} FROM almanac.trip WHERE id=%s", (tid,)).fetchone()


def over(world, tid):  # noqa: F811
    world.conn.execute("UPDATE almanac.trip SET open_until=current_date - 1 WHERE id=%s", (tid,))


def made(world, tid, by):  # noqa: F811
    """As when the worker has made the album in Immich."""
    c, album = world.conn, uuid4()
    c.execute('INSERT INTO public.album (id, "albumName") VALUES (%s,\'T\')', (album,))
    title, text, ids = albums.wanted(c, tid)
    run = c.execute("INSERT INTO almanac.run (stage, dry_run) VALUES ('albums',false) RETURNING id").fetchone()[0]
    c.execute("INSERT INTO almanac.change (run_id, owner_id, op, target, after, status) VALUES (%s,%s,'create_album',%s,%s,'applied')",
              (run, by, Jsonb({"trip": tid, "asset_ids": ids, "wanted": ids, "album_id": str(album), "made": {"users": []}}), Jsonb({"title": title, "description": text, "members": []})))
    c.execute("UPDATE almanac.job SET state='done' WHERE kind='publish'")
    c.execute("UPDATE almanac.trip SET status='published' WHERE id=%s", (tid,))
    return set(ids)


def published(world):  # noqa: F811
    """What Immich would be told now; and as if it had been."""
    (tid, payload), = world.conn.execute("SELECT payload->>'trip', payload FROM almanac.job WHERE kind='publish' AND state='queued'").fetchall()
    title, text, ids = albums.wanted(world.conn, tid)
    world.conn.execute("UPDATE almanac.job SET state='done' WHERE kind='publish'")
    world.conn.execute("UPDATE almanac.change SET target = target || %s, after = after || %s WHERE target->>'trip'=%s", (Jsonb({"wanted": ids, "asset_ids": ids}), Jsonb({"title": title, "description": text}), tid))
    assert payload["update"]
    return title, set(ids)


def test_a_trip_is_open_until_all_are_home_or_nothing_came_for_three_days(world):  # noqa: F811
    t = build(world)
    last = columns(world, t["id"], "last_day")[0]
    assert t["open"] and columns(world, t["id"], "open_until")[0] == last + timedelta(days=trips.QUIET)
    world.photo(world.a, 33, HOME, "Hometown", "Home")
    assert build(world)["open"], "the other one may still be on the way"
    world.photo(world.b, 33, HOME, "Hometown", "Home")
    now = build(world)
    assert now["id"] == t["id"] and not now["open"] and columns(world, t["id"], "open_until")[0] is None


def test_quiet_days_end_a_trip_without_another_look(world):  # noqa: F811
    t = build(world)
    over(world, t["id"])
    assert not world.pipe.trip(t["id"])["open"]


def test_home_on_the_last_evening_is_home(world):  # noqa: F811
    for who in (world.a, world.b):
        world.photo(who, 32, HOME, "Hometown", "Home", minutes=600)
    assert not build(world)["open"]


def test_a_trip_that_goes_on_stays_the_one_somebody_decided_on(world):  # noqa: F811
    small, large = {"t": {"1", "2", "3"}}, [{str(n) for n in range(1, 20)}]
    assert not trips.same(small, large) and trips.same(small, large, {"t"}) == {0: "t"}
    assert not trips.same({"t": {"1", "2", "x", "y"}}, large, {"t"}), "most of it is somewhere else"
    t = build(world)
    assert world.pipe.decide(t["id"], world.group().members, "approve", "Ours", "", by=world.a)
    for d in (33, 34):
        for n in range(30):
            world.photo(world.a, d, FAR, "Faraway", "Beyond", minutes=n * 3)
    build(world)
    (tid, status, title, last), = world.conn.execute("SELECT id, status, title, last_day FROM almanac.trip WHERE source='partners' AND kind='trip' UNION SELECT id, status, title, last_day FROM almanac.trip WHERE status='approved'").fetchall()
    assert (tid, status, title) == (t["id"], "approved", "Ours") and last > columns(world, tid, "first_day")[0] + timedelta(days=2), "its days follow, its words do not"


# --- the steps of a run by itself -----------------------------------------------------------------------------

def automatic(world, admin, **some):  # noqa: F811
    admin.post("spending", {"budget": 50, "auto": {"usd": 20, "to": ["p"], "unseen": True, "since": "2020-01-01"}})
    instance.put(world.conn, world.a, least=1, **some)
    world.pipe.settings = world.settings = instance.over(world.settings, world.conn)
    watch.build(world.pipe)
    who = watch.people(world.pipe)

    def go():
        model = All()
        if (wid := work.by_itself(world.pipe, who)) is None:
            return None, None
        turn(world, model)
        assert work.shown(world.pipe)[0]["state"] == "done", work.shown(world.pipe)[0]["problem"]
        return world.conn.execute("SELECT steps FROM almanac.work WHERE id=%s", (wid,)).fetchone()[0], {r.tier for _, r in model.asked}
    return go


def test_words_wait_until_the_trip_is_over(world, admin):  # noqa: F811
    go = automatic(world, admin)
    steps, asked = go()
    tid = world.conn.execute("SELECT id FROM almanac.trip WHERE open_until >= current_date AND parent IS NULL AND source='partners'").fetchone()[0]
    assert steps == ["score", "label", "write"] and asked >= {"score", "detect"} and not world.conn.execute("SELECT 1 FROM almanac.caption WHERE trip_id=%s", (tid,)).fetchone()
    assert go() == (None, None), "nothing new, and it still goes on"
    over(world, tid)
    steps, asked = go()
    assert steps == ["write"] and asked >= {"occasion", "photo", "album"}, "over is reason enough"
    assert go() == (None, None), "once"


def test_occasions_can_be_written_about_on_the_way(world, admin):  # noqa: F811
    go = automatic(world, admin, write_every="run")
    kinds = lambda: {k for k, in world.conn.execute("SELECT DISTINCT c.kind FROM almanac.caption c JOIN almanac.trip t ON t.id = c.trip_id JOIN almanac.caption_text x ON x.caption_id = c.id WHERE t.open_until IS NOT NULL")}
    go()
    assert kinds() == {"occasion"}, "what is to be said of the whole trip comes at its end"
    assert go() == (None, None)
    world.conn.execute("UPDATE almanac.trip SET open_until=current_date - 1 WHERE open_until IS NOT NULL")
    assert go()[0] == ["write"] and kinds() == {"occasion", "photo", "album"}


@pytest.mark.parametrize("often, hours", [("day", 25), ("week", 200)])
def test_writing_can_come_less_often_than_the_cheap_steps(world, admin, often, hours):  # noqa: F811
    go = automatic(world, admin, write_every=often)
    assert "write" in go()[0]
    world.conn.execute("UPDATE almanac.trip SET open_until=current_date - 1 WHERE open_until IS NOT NULL")
    assert go() == (None, None), "too soon"
    world.conn.execute("UPDATE almanac.work SET asked_at = asked_at - %s * interval '1 hour'", (hours,))
    assert go()[0] == ["write"]


def test_only_on_request_nothing_is_written(world, admin):  # noqa: F811
    go = automatic(world, admin, write_every="asked")
    assert go()[0] == ["score", "label"]
    world.conn.execute("UPDATE almanac.trip SET open_until=NULL")
    assert go() == (None, None)


def test_a_run_somebody_starts_leaves_the_end_of_an_open_trip_for_later(world, admin):  # noqa: F811
    automatic(world, admin)
    wid = work.new(world.pipe, world.a, {"since": "2020-01-01", "until": None, "people": [str(world.a), str(world.b)], "steps": ["label", "write"], "way": "now", "look": False})
    turn(world, All())
    p = work.shown(world.pipe)[0]["price"]
    assert p["under_way"] and "occasion" in {r["key"] for r in p["rows"]}
    work.go(world.pipe, wid, 5.0, p["to"])
    model = All()
    turn(world, model)
    tid = world.conn.execute("SELECT id FROM almanac.trip WHERE open_until >= current_date AND parent IS NULL AND source='partners'").fetchone()[0]
    wrote = {k for k, in world.conn.execute("SELECT DISTINCT kind FROM almanac.caption c JOIN almanac.caption_text x ON x.caption_id = c.id WHERE trip_id=%s", (tid,))}
    assert wrote == {"occasion"} and columns(world, tid, "wrote_open")[0]


def test_somebody_who_wants_the_words_now_gets_them(world, admin):  # noqa: F811
    go = automatic(world, admin, write_every="asked")
    site = Site(world.pipe, world.a)
    tid = world.conn.execute("SELECT id FROM almanac.trip WHERE open_until >= current_date AND parent IS NULL AND source='partners'").fetchone()[0]
    before = site.post("writing", {"trip": tid, "do": "price"})
    assert not before["missing"] and before["unlabelled"], "labels first"
    go()
    q = site.post("writing", {"trip": tid, "do": "price"})
    assert q["missing"] and q["usd"] > 0 and not q["unlabelled"] and not q["waits"] and q["at"] is None
    assert not world.conn.execute("SELECT 1 FROM almanac.job WHERE kind='caption'").fetchone(), "a price is only a price"
    assert site.post("writing", {"trip": tid, "do": "go"})["waits"] == q["missing"]
    turn(world, All())
    now = site.post("writing", {"trip": tid})
    assert not now["waits"] and now["at"] and now["early"] and "Tents at the lake" in world.pipe.trip(tid)["title"]
    for who, bad in ((world.stranger, {}), (world.c, {}), (world.a, {"do": "all"})):
        with pytest.raises(ValueError):
            Site(world.pipe, who).post("writing", {"trip": tid, **bad})


# --- an album that grows ---------------------------------------------------------------------------------------

def test_an_album_grows_and_loses_nothing_until_the_end(world):  # noqa: F811
    pipe, c = world.pipe, world.conn
    t = build(world)
    assert pipe.decide(t["id"], world.group().members, "approve", t["title"], t["description"], by=world.a, live=True)
    assert columns(world, t["id"], "live")[0] and not live.follow(pipe), "there is no album yet"
    there = made(world, t["id"], world.a)
    assert not live.follow(pipe), "nothing is new"
    for n in range(8):
        world.photo(world.a, 33, FAR, "Faraway", "Beyond", minutes=n * 20)
    build(world)
    assert live.follow(pipe) == 1 and not live.follow(pipe), "one at a time"
    title, now = published(world)
    assert now > there and title == pipe.trip(t["id"])["title"] != t["title"], "its dates follow the trip"
    out = sorted(there)[0]
    choose.pick(pipe, world.a, pipe.db.owner_of([out])[UUID(out)], UUID(out), None)
    assert live.follow(pipe) == 1
    after = published(world)[1]
    assert out not in after and after >= now - {out}, "but what somebody takes out goes at once"
    c.execute("UPDATE almanac.trip SET size=5 WHERE id=%s", (t["id"],))
    assert not live.follow(pipe), "nobody loses a photo while it goes on"
    over(world, t["id"])
    assert live.follow(pipe) == 1 and not columns(world, t["id"], "live")[0]
    assert len(published(world)[1]) == 5, "chosen once more as a whole"
    world.photo(world.a, 33, FAR, "Faraway", "Beyond", minutes=300)
    build(world)
    assert not live.follow(pipe)


def test_words_somebody_typed_stay_and_a_deleted_album_ends_it(world):  # noqa: F811
    pipe, c = world.pipe, world.conn
    t = build(world)
    pipe.decide(t["id"], world.group().members, "approve", "Ours", "By hand", by=world.a, live=True)
    made(world, t["id"], world.a)
    for n in range(8):
        world.photo(world.b, 33, FAR, "Faraway", "Beyond", minutes=n * 20)
    build(world)
    assert live.follow(pipe) == 1 and published(world)[0] == "Ours"
    c.execute("INSERT INTO almanac.job (kind, key, payload, state, last_error) VALUES ('publish','x',%s,'dead','Changed: the album is no longer in Immich')", (Jsonb({"trip": t["id"], "update": True}),))
    assert not live.follow(pipe) and not columns(world, t["id"], "live")[0]


def test_the_last_choice_waits_for_the_words(world):  # noqa: F811
    from dataclasses import replace
    pipe, c = world.pipe, world.conn
    t = build(world)
    pipe.settings = replace(pipe.settings, writers={"album": ["x"]}, auto={"usd": 1})
    pipe.decide(t["id"], world.group().members, "approve", t["title"], t["description"], by=world.a, live=True)
    made(world, t["id"], world.a)
    over(world, t["id"])
    on = lambda: (live.follow(pipe), columns(world, t["id"], "live")[0])[1]
    assert on(), "nobody has written yet"
    c.execute("UPDATE almanac.trip SET wrote_at=now()")
    c.execute("INSERT INTO almanac.job (kind, key, payload) VALUES ('weigh','w',%s)", (Jsonb({"trip": t["id"]}),))
    assert on(), "still being written"
    c.execute("UPDATE almanac.job SET state='done'")
    assert not on()
    c.execute("UPDATE almanac.trip SET live=true, wrote_at=NULL, open_until=current_date - %s", (live.WAIT + 1,))
    assert not on(), "not for ever"


def test_who_may_let_an_album_grow(world):  # noqa: F811
    t = build(world)
    site = Site(world.pipe, world.b)
    with pytest.raises(ValueError):
        site.post("live", {"trip": t["id"], "on": True})  # no album yet
    site.post("trip", {"id": t["id"], "action": "approve", "title": t["title"], "description": t["description"]})
    assert not world.pipe.trip(t["id"])["live"] and site.post("live", {"trip": t["id"], "on": True})["trip"]["live"]
    for who in (world.c, world.stranger):
        with pytest.raises(ValueError):
            Site(world.pipe, who).post("live", {"trip": t["id"], "on": False})
    assert not site.post("live", {"trip": t["id"], "on": False})["trip"]["live"]
    over(world, t["id"])
    with pytest.raises(ValueError):
        site.post("live", {"trip": t["id"], "on": True})
    site.post("trip", {"id": t["id"], "action": "reopen"})
    site.post("trip", {"id": t["id"], "action": "approve", "title": t["title"], "description": t["description"], "live": True})
    assert not world.pipe.trip(t["id"])["live"], "a trip that is over has nothing to wait for"


def test_nothing_is_counted_again_while_nothing_changed(world, admin, monkeypatch):  # noqa: F811
    n, real = [], where.counted
    monkeypatch.setattr(where, "counted", lambda *a: n.append(1) or real(*a))
    monkeypatch.setattr(where, "COUNTED", -1)
    assert admin.counted() == admin.counted() and len(n) == 1
    world.pipe.build_moments(world.a)
    world.conn.execute("INSERT INTO almanac.watched (user_id, state, since) VALUES (%s,'x','2022-01-01') ON CONFLICT (user_id) DO UPDATE SET at=clock_timestamp()", (world.a,))
    admin.counted()
    assert len(n) == 2
    monkeypatch.setattr(where, "KEPT", -1)
    admin.counted()
    assert len(n) == 3, "new photos in Immich leave no trace here"


def test_every_photo_is_counted_once(world, admin):  # noqa: F811
    automatic(world, admin)
    r = admin.reach()
    assert sum(r["n"].values()) == r["images"] and r["n"].get("to_send") and not r["n"].get("sent") and r["usd"] > 0
    work.by_itself(world.pipe, watch.people(world.pipe))
    turn(world, All())
    admin._facts = None
    now = admin.reach()
    assert sum(now["n"].values()) == now["images"] == r["images"] and now["n"]["sent"] == r["n"]["to_send"] and not now["n"].get("to_send") and now["usd"] < r["usd"]
    assert now["at"] == admin.reach()["at"], "counted again only now and then"
    by = admin.counted()["n"]
    for x in by.values():
        assert sum(x["all"].values()) == sum(n for k in where.FATE for n in x.get(k, {}).values()), "one fate for each photo"
    assert sum(sum(x.get("sent", {}).values()) for x in by.values()) == now["n"]["sent"]


def test_what_a_run_passes_over_is_not_counted_as_still_to_send(world, admin):  # noqa: F811
    from almanac.quality import score
    automatic(world, admin)
    c, pipe = world.conn, world.pipe
    run = {"since": world.settings.date_floor, "until": None, "people": watch.people(pipe), "steps": list(work.STEPS)}
    real, was = score.choose.alike, len(work.due(pipe, run))
    try:
        score.choose.alike = lambda a, b: True  # every photo of an occasion looks like the first one
        assert score.settle(pipe) and not score.settle(pipe), "worked out once, not at every look"
        sent = {a for u in run["people"] for a, _ in score.waiting(pipe, u, owners={u})}
        assert sent and set(work.due(pipe, run)) == sent and len(sent) < was, "the page counts what the run sends, and nothing else"
        one = next(iter(sent))
        owner = c.execute("SELECT m.owner_id FROM almanac.moment_asset a JOIN almanac.moment m ON m.id = a.moment_id WHERE a.asset_id=%s", (one,)).fetchone()[0]
        c.execute("INSERT INTO almanac.photo_mark (asset_id, said, said_by, said_at) VALUES (%s,%s,%s,now())", (one, Jsonb({"score": 5}), owner))
        assert score.settle(pipe) and c.execute("SELECT why FROM almanac.passed_over WHERE asset_id=%s", (one,)).fetchone() == ("people",)
    finally:
        score.choose.alike = real
    c.execute("UPDATE public.asset SET visibility='archive' WHERE id=%s", (one,))
    c.execute("DELETE FROM almanac.moment_asset WHERE asset_id=%s", (one,))
    admin._facts = None
    r = admin.reach()
    assert r["n"]["archived"] == 1 and r["n"].get("repeat") and not r["n"].get("rest") and sum(r["n"].values()) == r["images"], "what is archived does not wait to be sorted"
    assert r["todo"]["score"]["n"] == r["n"]["to_send"] and abs(sum(x["usd"] for x in r["todo"].values()) - r["usd"]) < 1e-6


# --- the free look ----------------------------------------------------------------------------------------------

def test_the_free_look_has_its_own_clock(world, admin, monkeypatch):  # noqa: F811
    clock, did = [1000.0], []

    class Stop:
        def __init__(self): self.n = 0
        def is_set(self): return self.n > 8 * 60
        def set(self): self.n = 1e9
        def wait(self, seconds):
            self.n, clock[0] = self.n + 1, clock[0] + 60
    monkeypatch.setattr(watch.threading, "Event", Stop)
    monkeypatch.setattr(watch.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(watch, "Pipeline", lambda *_: world.pipe)
    monkeypatch.setattr(world.pipe, "anew", lambda: world.pipe)
    monkeypatch.setattr(watch, "look", lambda pipe: None)
    monkeypatch.setattr(watch, "build", lambda pipe, **_: did.append(("look", clock[0])) or 0)
    monkeypatch.setattr(work, "by_itself", lambda pipe, who: did.append(("run", clock[0])))
    count = lambda: {k: sum(x == k for x, _ in did) for k in ("look", "run")}
    watch.run(world.settings, world.pipe.db, world.conn)
    assert count() == {"look": 8, "run": 0}, "free, whether or not anything may cost money"  # 61 minutes apart: a turn a minute here
    did.clear()
    instance.put(world.conn, world.a, look_every=1440, every_hours=6, auto={"usd": 5, "to": ["p"], "unseen": True, "since": "2020-01-01"})
    watch.run(world.settings, world.pipe.db, world.conn)
    assert count() == {"look": 2, "run": 2}, "a run always sees what is new"
    did.clear()
    instance.put(world.conn, world.a, look_every=15)
    world.conn.execute("INSERT INTO almanac.work (since, people, steps, state, look) VALUES ('2020-01-01', %s, '{score}', 'paused', false)", ([world.a],))
    watch.run(world.settings, world.pipe.db, world.conn)
    assert count()["look"] > 25 and not count()["run"], "one that waits for a person stops only the paid work"
    did.clear()
    world.conn.execute("UPDATE almanac.work SET state='sending', told='{p}', limit_usd=1")
    monkeypatch.setattr(work, "tick", lambda *_: False)
    watch.run(world.settings, world.pipe.db, world.conn)
    assert not did, "while something is sent nothing is sorted anew"


def test_the_choices_are_checked(world, admin):  # noqa: F811
    site = Site(world.pipe, world.a)
    world.conn.execute('UPDATE public."user" SET "isAdmin"=true WHERE id=%s', (world.a,))
    now = {**site.state()["everyone"], "score": {"to": ["p"], "what": ask.WHAT}}
    assert now["look_every"] == 60 and now["write_every"] == "over" and now["choices"]["looks"] and "asked" in now["choices"]["writes"]
    for bad in ({"look_every": 1}, {"look_every": True}, {"look_every": "60"}, {"write_every": "often"}, {"write_every": None}):
        with pytest.raises(ValueError):
            site.post("everyone", {**now, **bad})
    after = site.post("everyone", {**now, "look_every": 15, "write_every": "week"})["everyone"]
    assert (after["look_every"], after["write_every"]) == (15, "week")
    with pytest.raises(ValueError):
        site.post("everyone", {**after, "score": now["score"], "private_filter": "off"})
    assert site.post("everyone", {**after, "score": now["score"], "private_filter": "balanced"})["everyone"]["private_filter"] == "balanced"
    world.conn.execute('UPDATE public."user" SET "isAdmin"=false WHERE id=%s', (world.a,))
    with pytest.raises(ValueError, match="admin of Immich"):
        site.post("everyone", {**after, "score": now["score"], "private_filter": "careful"})


# --- what somebody misses, and does not want to wait for ------------------------------------------------------

def test_what_is_held_back_is_shown_where_it_is_missed(world, monkeypatch):  # noqa: F811
    t = build(world)
    c, site = world.conn, Site(world.pipe, world.a)
    inside = lambda n: c.execute("SELECT a.asset_id FROM almanac.moment_asset a JOIN almanac.moment m ON m.id = a.moment_id JOIN almanac.trip t ON m.starts_at::date BETWEEN t.first_day AND t.last_day WHERE t.id=%s AND m.owner_id=%s "
                                 "AND a.left_out IS NULL ORDER BY 1 LIMIT %s", (t["id"], world.a, n)).fetchall()
    private, paper = [a for a, in inside(3)][:2], inside(3)[2][0]
    c.execute("UPDATE almanac.moment_asset SET left_out='maybe private', why='In the bath', score=.1 WHERE asset_id = ANY(%s)", (private,))
    c.execute("UPDATE almanac.moment_asset SET left_out='document' WHERE asset_id=%s", (paper,))
    ids = lambda s, **b: {x["id"] for x in s.post("held", b)["photos"]}
    want = set(map(str, private))
    assert ids(site, trip=t["id"]) == want and ids(site, pile="Probably fine") == want
    for state in ("approved", "published"):  # an update of the album can still take them in
        c.execute("UPDATE almanac.trip SET status=%s WHERE id=%s", (state, t["id"]))
        assert ids(site, trip=t["id"]) == want == ids(site, pile="Probably fine")
    c.execute("UPDATE almanac.trip SET status='refused' WHERE id=%s", (t["id"],))
    assert not ids(site, pile="Probably fine")
    c.execute("UPDATE almanac.trip SET status='published' WHERE id=%s", (t["id"],))
    for who in (world.c, world.stranger):
        with pytest.raises(ValueError):
            Site(world.pipe, who).post("held", {"trip": t["id"]})
    assert site.post("review", {"fine": [str(private[0])], "keep": [str(private[1])]})["done"] and ids(site, trip=t["id"]) == {str(private[1])} == ids(site, pile="Kept private")
    # What somebody kept private stays in sight for them, and only they take it back.
    other = Site(world.pipe, world.b)
    assert not ids(other, trip=t["id"]) and other.picture(f"held/{private[1]}") is None
    assert not other.post("review", {"fine": [str(private[1])], "keep": []})["done"]
    assert site.post("review", {"fine": [str(private[1])], "keep": []})["done"] and not ids(site, trip=t["id"])


def hold(world, tid, n, why="In the bath"):  # noqa: F811
    """As if the check had held back the last n photos of this trip that are the first person's; and what was chosen of them is forgotten."""
    c = world.conn
    some = [a for a, in c.execute("SELECT x.asset_id FROM almanac.trip_asset x JOIN almanac.moment_asset a USING (asset_id) JOIN almanac.moment m ON m.id = a.moment_id WHERE x.trip_id=%s AND m.owner_id=%s ORDER BY x.position DESC LIMIT %s", (tid, world.a, n))]
    c.execute("INSERT INTO almanac.held_asset SELECT unnest(%s::uuid[]), %s, %s", (some, world.a, why))
    c.execute("DELETE FROM almanac.trip_asset WHERE asset_id = ANY(%s)", (some,))
    world.pipe._libraries.clear()
    world.pipe.build(world.group(), 0)
    return some


@pytest.mark.parametrize("state", ["proposed", "published"])
def test_a_photo_that_was_held_back_goes_into_the_album_in_one_step(world, state):  # noqa: F811
    t = build(world)
    c, site = world.conn, Site(world.pipe, world.a)
    if state == "published":
        made(world, t["id"], world.a)
    into, fine, keep = hold(world, t["id"], 3)
    page = lambda s=site, **b: s.post("held", {"trip": t["id"], **b})
    assert page()["piles"] == {"In the bath": 3} and {x["why"] for x in page(pile="In the bath")["photos"]} == {"In the bath"} and not page(pile="Underwear")["photos"]
    assert len(page(skip=2)["photos"]) == 1
    said = {"trip": t["id"], "into": [str(into)], "fine": [str(fine)], "keep": [str(keep)]}
    with pytest.raises(ValueError):
        Site(world.pipe, world.stranger).post("review", said)
    with pytest.raises(ValueError):
        site.post("review", {**said, "trip": "nothing"})
    assert page()["piles"] == {"In the bath": 3}, "a no leaves everything as it was"
    assert site.post("review", said) == {"done": 3, "into": 1}
    assert page()["piles"] == {"Kept private": 1} and page(Site(world.pipe, world.b))["piles"] == {}
    for _ in range(2):  # and it stays so with every sort
        world.pipe._libraries.clear()
        world.pipe.build(world.group(), 0)
        now = dict(c.execute("SELECT asset_id, chosen IS NOT NULL AND short FROM almanac.trip_asset WHERE trip_id=%s", (t["id"],)).fetchall())
        assert now[into] and fine in now and keep not in now
    assert str(into) in albums.wanted(c, t["id"])[2] and str(keep) not in albums.wanted(c, t["id"])[2]
    assert (str(fine) in albums.wanted(c, t["id"])[2]) == (state == "proposed"), "in an album that is made it waits beside it"


def test_what_somebody_else_keeps_private_cannot_be_let_into_an_album(world):  # noqa: F811
    world.consent(world.a, world.b)
    t = build(world)
    c, (one, two) = world.conn, hold(world, t["id"], 2)
    assert Site(world.pipe, world.a).post("review", {"fine": [], "keep": [str(one)]})["done"]
    # Of two at once, the one that may be let in is, and the other stays where it is.
    assert Site(world.pipe, world.b).post("review", {"trip": t["id"], "into": [str(one), str(two)]})["into"] == 1
    assert c.execute("SELECT left_out FROM almanac.moment_asset WHERE asset_id=%s", (one,)).fetchone() == ("kept private",)
    assert [a for a, in c.execute("SELECT asset_id FROM almanac.photo_mark")] == [two]


def test_photos_that_look_the_same_are_judged_as_one(world, monkeypatch):  # noqa: F811
    import numpy as np
    a, b, c, d = (uuid4() for _ in range(4))
    look = np.zeros((2, 512)); look[0, 0] = look[1, 1] = 1
    monkeypatch.setattr(type(world.pipe.db), "vectors_of", lambda self, ids: {str(a): look[0], str(b): look[0], str(c): look[1]})
    page = world.pipe._one_view([(a, "x", "all", "m1", False), (b, "x", "all", "m1", False), (c, "x", "all", "m1", False), (d, "x", "all", "m1", False)])
    assert [x["under"] for x in page] == [None, str(a), None, None]
    assert world.pipe._one_view([(a, "x", "all", "m1", False), (b, "x", "all", "m2", False)])[1]["under"] is None, "another occasion"
    assert world.pipe._one_view([(a, "x", "all", "m1", False), (b, "x", "all", "m1", True)])[1]["under"] is None, "one of them has an answer"


def test_a_day_whose_photos_are_all_held_back_is_seen_too(world):  # noqa: F811
    t = build(world)
    world.photo(world.a, 33, FAR, "Faraway", "Beyond")
    world.pipe._libraries.clear()
    world.pipe.build_moments(world.a)
    new = world.conn.execute("UPDATE almanac.moment_asset a SET left_out='maybe private', why='Underwear', score=.1 FROM almanac.moment m, almanac.trip t WHERE m.id = a.moment_id AND t.id=%s AND m.starts_at::date > t.last_day AND m.owner_id=%s RETURNING asset_id", (t["id"], world.a)).fetchall()
    assert new and {x["id"] for x in Site(world.pipe, world.a).post("held", {"trip": t["id"]})["photos"]} == {str(a) for a, in new}


def test_one_trip_is_looked_at_again_when_somebody_asks(world, monkeypatch):  # noqa: F811
    t, before = build(world), None
    before = t["photos"]
    for n in range(4):
        world.photo(world.b, 33, FAR, "Faraway", "Beyond", minutes=n * 30)
    world.pipe._libraries.clear()
    assert world.pipe.refresh(t["id"], world.a, [world.a, world.b]) and world.pipe.trip(t["id"])["photos"] == before + 4
    assert world.pipe.refresh(t["id"], world.stranger) is None and world.pipe.refresh("nothing", world.a) is None
    ran, state = [], [None]

    class Going:
        def __init__(self, command, **_): ran.append(command)
        def poll(self): return state[0]
    monkeypatch.setattr("almanac.web.subprocess.Popen", Going)
    site = Site(world.pipe, world.a, ["almanac", "build"])
    assert site.post("build", {"trip": t["id"]})["build"] == "running" and ran == [["almanac", "build", "--trip", t["id"]]]
    with pytest.raises(ValueError):
        site.post("build", {"trip": t["id"]})
    state[0] = 0
    assert site.post("build", {})["build"] == "" and ran[1] == ["almanac", "build"]
    for who in (world.c, world.stranger):
        with pytest.raises(ValueError):
            Site(world.pipe, who, ["almanac"]).post("build", {"trip": t["id"]})


def test_a_trip_of_one_and_of_a_shared_album_are_looked_at_too(world):  # noqa: F811
    build(world)
    for g in world.pipe.groups_of(world.a):
        world.pipe.build(g, 0)
    own = world.conn.execute("SELECT id FROM almanac.trip WHERE source <> 'partners' AND %s = ANY(members)", (world.a,)).fetchall()
    for tid, in own:
        assert world.pipe.refresh(tid, world.a, [world.a]) is not None


def test_only_photos_of_the_days_of_a_trip_are_let_into_its_album(world):  # noqa: F811
    t = build(world)
    c, (one, _) = world.conn, hold(world, t["id"], 2)
    far = world.photo(world.a, 200, FAR, "Faraway", "Beyond")
    world.pipe._libraries.clear()
    world.pipe.build_moments(world.a)
    c.execute("UPDATE almanac.moment_asset SET left_out='maybe private', why='Underwear', score=.1 WHERE asset_id=%s", (far,))
    assert Site(world.pipe, world.a).post("review", {"trip": t["id"], "into": [str(one), str(far)]}) == {"done": 1, "into": 1}
    assert [a for a, in c.execute("SELECT asset_id FROM almanac.photo_mark")] == [one]
    assert c.execute("SELECT left_out FROM almanac.moment_asset WHERE asset_id=%s", (far,)).fetchone() == ("maybe private",)
