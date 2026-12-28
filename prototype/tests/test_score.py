"""Scoring trip photos as a step of the pipeline: once each, only after a yes, and only while it still holds."""
import json
from dataclasses import replace
from uuid import UUID

import pytest
from test_frames import burst
from test_pipeline import world  # noqa: F401

from almanac import choose, profile, tags, watch, worker
from almanac.config import ConsentMode
from almanac.jobs import Queue
from almanac.models import ConsentDenied, Gateway, Reply, Request
from almanac.quality import ask, score
from almanac.web import Site


class Critic:
    def __init__(self, meanwhile=lambda: None, says=6, feeling=3):
        self.asked, self.meanwhile, self.says, self.feeling = [], meanwhile, says, feeling

    def complete(self, model, request):
        self.asked.append((model.id, request.text + request.about, request.images[0]))
        self.meanwhile()
        return Reply(json.dumps({"kind": "candid", "expresses": ["nothing"], "feeling": self.feeling, "score": self.says}), 1000, 10)


@pytest.fixture(autouse=True)
def all_worth_it(monkeypatch):
    """The made-up photos here are poor ones; whether a photo is worth a look has its own test."""
    monkeypatch.setitem(choose.RULES, "send", 0)


def an_admin(world, user):  # noqa: F811
    world.conn.execute('UPDATE public."user" SET "isAdmin"=true WHERE id=%s', (user,))


def ready(world):  # noqa: F811
    an_admin(world, world.a)
    world.settings = world.pipe.settings = replace(world.settings, critics=["x", "y"])
    frames = burst(world)
    world.consent(world.a, world.b)
    world.pipe.build(world.group(), 0)
    trip = world.pipe.trips(world.group().members, "partners")[0]["id"]
    return Site(world.pipe, world.a), trip, frames


def send(world, critic):  # noqa: F811
    queue = Queue(world.conn)
    world.conn.execute("UPDATE almanac.job SET run_after=now()")
    while job := queue.claim("score"):
        worker.handle(world.conn, world.settings, {"p": critic}, queue, job)
    return critic


def test_a_trip_is_scored_once_after_a_yes_and_the_album_follows(world):  # noqa: F811
    site, trip, _ = ready(world)
    seen = site.post("picks", {"trip": trip})
    assert seen["unscored"] > 5 and not seen["scoring"] and not send(world, Critic()).asked
    for to, what in ((["q"], ask.NAMED), (["p"], "less"), ([], ask.WHAT)):
        with pytest.raises(ValueError):
            site.post("score", {"trip": trip, "to": to, "what": what})
    with pytest.raises(ValueError):
        Site(world.pipe, world.stranger).post("score", {"trip": trip, "to": ["p"], "what": ask.WHAT})
    assert site.post("score", {"trip": trip, "to": ["p"], "what": ask.WHAT})["queued"] == seen["unscored"]
    folder = world.settings.data_dir / "score"
    assert len(list(folder.glob("*.jpg"))) == seen["unscored"]
    asked = send(world, Critic()).asked
    assert len(asked) >= 2 and {m for m, *_ in asked} == {"x", "y"} and not list(folder.glob("*.jpg"))  # the copies are gone
    assert world.conn.execute("SELECT count(*) FROM almanac.photo_score WHERE (draft->>'score')::real = 6").fetchone()[0] == seen["unscored"]
    # Used once, for free; and nothing is asked twice.
    assert score.use(world.pipe, world.a) == 1 and score.use(world.pipe, world.a) == 0
    after = site.post("picks", {"trip": trip})
    assert not after["unscored"] and not after["scoring"] and any(x["chosen"] for x in after["photos"])
    assert world.conn.execute("SELECT count(*) FROM almanac.trip_asset WHERE value >= 6").fetchone()[0] >= seen["unscored"]
    world.pipe.build(world.group(), 0)
    assert not score.waiting(world.pipe, world.a, [trip]) and not send(world, Critic()).asked


def test_nothing_goes_once_the_yes_or_the_sharing_ended(world):  # noqa: F811
    site, trip, (raw, first, (sharp, last), others) = ready(world)
    conn = world.conn
    go = lambda: site.post("score", {"trip": trip, "to": ["p"], "what": ask.WHAT})["queued"]
    left = lambda: {a for a, in conn.execute("SELECT asset_id FROM almanac.photo_score WHERE draft IS NULL")}
    n = go()
    conn.execute("UPDATE almanac.photo_score SET checked_at = now() - interval '1 hour'")
    assert not send(world, Critic()).asked and len(left()) == n  # it waits for a fresh look
    conn.execute("UPDATE almanac.moment_asset SET left_out='kept private' WHERE asset_id=%s", (others[0],))
    conn.execute("INSERT INTO almanac.refused_asset (asset_id, owner_id) VALUES (%s,%s)", (raw, world.a))
    conn.execute("UPDATE almanac.photo_score SET versions = versions || %s WHERE asset_id=%s", (raw, others[2]))  # another version of the same shot
    conn.execute('DELETE FROM public.partner WHERE "sharedById"=%s', (world.b,))
    score.recheck(world.pipe, world.a)
    assert not left() & {others[0], *map(UUID, map(str, world.theirs))}
    conn.execute("UPDATE almanac.moment_asset SET left_out='maybe private' WHERE asset_id=%s", (others[1],))  # after that look
    send(world, Critic())
    assert {others[1], others[2]} <= left()
    done = conn.execute("SELECT count(*) FROM almanac.photo_score WHERE draft IS NOT NULL").fetchone()[0]
    assert done
    # Stopped by hand, or with the consent.
    n = len(left())
    assert site.post("score", {"trip": trip, "stop": True})["stopped"] == n and not send(world, Critic()).asked
    assert not score.update(world.pipe, world.a) and len(score.waiting(world.pipe, world.a, [trip])) >= 1  # only a new yes of theirs brings it back
    assert not {a for a, _ in score.waiting(world.pipe, world.a, owners={world.a})} & left()
    conn.execute("DELETE FROM almanac.photo_score")
    go()
    profile.save(conn, world.a, profile.Profile(consent=False))
    assert not send(world, Critic()).asked
    profile.save(conn, world.a, profile.Profile(consent=True))
    # Taken back while the first of two models has it: the second is not asked.
    conn.execute("DELETE FROM almanac.model_call")
    conn.execute("DELETE FROM almanac.photo_score")
    conn.execute("DELETE FROM almanac.job")
    go()
    c = send(world, Critic(lambda: score.drop(world.pipe, list(left()))))
    assert len(c.asked) == 1 and not conn.execute("SELECT count(*) FROM almanac.photo_score").fetchone()[0]


def test_new_trip_photos_are_scored_by_themselves_only_for_who_wants_it(world, capsys):  # noqa: F811
    site, trip, _ = ready(world)
    conn = world.conn
    for bad in ({"to": ["zzz"], "what": ask.WHAT}, {"to": "p", "what": ask.WHAT}, True):
        with pytest.raises(ValueError):
            site.post("profile", {"consent": True, "score": bad})
    site.post("profile", {"consent": True, "score": {"to": ["p"], "what": ask.WHAT}})
    site.post("profile", {"consent": True})  # an older page does not know it
    assert profile.load(conn, world.a).score
    world.pipe.build(world.group(), 0)
    assert not score.enough(world.pipe, [world.a, world.b]) and conn.execute("SELECT count(*) FROM almanac.gathering").fetchone()[0] == 1  # too few to be worth a run
    conn.execute("UPDATE almanac.gathering SET since = now() - interval '15 days'")
    assert score.enough(world.pipe, [world.a, world.b])  # but nobody waits for ever
    assert sum(score.update(world.pipe, o) for o in (world.a, world.b))
    owners = lambda: {o for o, in conn.execute("SELECT DISTINCT owner_id FROM almanac.photo_score")}
    assert owners() == {world.a}  # not those of the partner, who did not say so
    n = conn.execute("SELECT count(*) FROM almanac.photo_score").fetchone()[0]
    site.post("profile", {"consent": True, "score": None})
    assert not send(world, Critic()).asked  # the setting must still hold when it is sent
    assert conn.execute("SELECT count(*) FROM almanac.photo_score WHERE draft IS NULL").fetchone()[0] == n
    # Never more than the budget allows.
    conn.execute("DELETE FROM almanac.photo_score")
    site.post("profile", {"consent": True, "score": {"to": ["p"], "what": ask.WHAT}})
    world.pipe.settings = replace(world.settings, budget_usd=2.6 * score.usd(world.settings))
    assert score.update(world.pipe, world.a) == 2


def test_watch_builds_only_when_something_changed(world, monkeypatch):  # noqa: F811
    ready(world)
    built = []
    monkeypatch.setattr(type(world.pipe), "build", lambda self, g, sets, changed: built.append((g.source, g.members)) or changed.clear() or {})
    assert not watch.build(world.pipe, lambda *_: None) and not built  # nobody has been through the setup page
    for who in (world.a, world.b):
        profile.save(world.conn, who, profile.Profile(consent=True, done=True))
    assert watch.build(world.pipe, lambda *_: None) == len(built) == len(set(built)) > 0  # a group both are in is built once
    assert watch.build(world.pipe, lambda *_: None) == 0
    world.make.asset(world.b)
    assert watch.build(world.pipe, lambda *_: None) > 0
    # What a person says here counts as well, though Immich does not change: a held-back photo let in, or photos lent to a trip.
    world.conn.execute("INSERT INTO almanac.reviewed_asset SELECT asset_id, %s, true FROM almanac.moment_asset LIMIT 1", (world.a,))
    assert watch.build(world.pipe, lambda *_: None) > 0 == watch.build(world.pipe, lambda *_: None)
    world.conn.execute("INSERT INTO almanac.lent (owner_id, members, title, photos, asked_by) VALUES (%s, %s, 'Lake', '{}', %s)", (world.b, [world.a], world.a))
    assert watch.build(world.pipe, lambda *_: None) > 0 == watch.build(world.pipe, lambda *_: None)
    world.conn.execute("UPDATE almanac.lent SET state='made'")
    assert watch.build(world.pipe, lambda *_: None) == 0
    watch.look(world.pipe)


def test_a_partner_does_not_replace_what_the_owner_said(world):  # noqa: F811
    site, trip, (_, _, (sharp, _), _) = ready(world)
    theirs = world.conn.execute("SELECT a.asset_id FROM almanac.trip_asset a JOIN almanac.moment_asset x USING (asset_id) JOIN almanac.moment m ON m.id = x.moment_id WHERE a.trip_id=%s AND m.owner_id=%s LIMIT 1",
                                (trip, world.b)).fetchone()[0]
    word = lambda who, source="own": choose.words(world.conn, who, source, [theirs]).get(str(theirs), {}).get("keep")
    tags.mark(world.pipe, world.b, world.b, theirs, {"keep": "out", "kind": "group"})
    site.post("pick", {"photo": str(theirs), "chosen": "album"})
    assert word([world.b]) == "out" and word([world.a, world.b], "partners") == "album"  # the last word on the trip they share, the owner's elsewhere
    assert world.pipe._marks(world.b)[str(theirs)] == {"keep": "out", "kind": "group"}
    site.post("mark", {"photo": str(theirs), "said": None})
    assert word([world.b]) == word([world.a, world.b], "partners") == "out"
    # Of the frames of one picture the owner's choice stands, whoever chose last.
    tags.mark(world.pipe, world.a, world.a, sharp, {"top": True})
    assert world.pipe._marks(world.a)[str(sharp)] == {"top": True}


def test_photos_others_put_into_a_shared_album_are_not_sent_but_can_be_taken_out(world):  # noqa: F811
    site, trip, _ = ready(world)
    foreign = world.make.asset(world.c)
    world.conn.execute('INSERT INTO public.partner ("sharedById","sharedWithId","inTimeline") VALUES (%s,%s,true)', (world.c, world.a))
    world.conn.execute("INSERT INTO almanac.trip_asset (trip_id, asset_id, position) VALUES (%s,%s,999)", (trip, foreign))
    assert foreign not in {a for a, _ in score.waiting(world.pipe, world.a, [trip])}
    site.post("pick", {"photo": str(foreign), "chosen": None})
    assert world.conn.execute("SELECT chosen, value FROM almanac.trip_asset WHERE asset_id=%s", (foreign,)).fetchone() == (None, 0)
    assert choose.words(world.conn, world.group().members, "partners", [foreign])[str(foreign)]["keep"] == "keep"
    with pytest.raises(ValueError):
        Site(world.pipe, world.stranger).post("pick", {"photo": str(foreign), "chosen": "album"})


def test_the_owner_can_stop_what_a_partner_allowed_and_only_they_bring_it_back(world):  # noqa: F811
    site, trip, _ = ready(world)
    owner, conn = Site(world.pipe, world.b), world.conn
    go = lambda s: s.post("score", {"trip": trip, "to": ["p"], "what": ask.WHAT})["queued"]
    n = go(site)
    theirs = conn.execute("SELECT count(*) FROM almanac.photo_score WHERE owner_id=%s", (world.b,)).fetchone()[0]
    assert 0 < theirs < n and owner.post("picks", {"trip": trip})["scoring"] == theirs
    assert owner.post("score", {"trip": trip, "stop": True})["stopped"] == theirs
    profile.save(conn, world.b, profile.Profile(consent=True, score={"to": ["p"], "what": ask.WHAT}))
    assert go(site) == 0 and score.update(world.pipe, world.b) == 0
    send(world, Critic())
    assert conn.execute("SELECT count(*) FROM almanac.photo_score WHERE draft IS NULL AND owner_id=%s", (world.b,)).fetchone()[0] == theirs
    assert go(owner) == theirs
    # A partner who no longer shares both ways, though this person still sees the photos.
    conn.execute('DELETE FROM public.partner WHERE "sharedById"=%s AND "sharedWithId"=%s', (world.a, world.b))
    conn.execute("UPDATE almanac.photo_score SET user_id=%s, checked_at=now() - interval '1 hour'", (world.a,))
    world.pipe._groups = None
    score.recheck(world.pipe, world.a)
    assert conn.execute("SELECT count(*) FROM almanac.photo_score WHERE draft IS NULL").fetchone()[0] == 0


def test_a_photo_is_not_offered_while_another_version_of_it_is_held_back(world):  # noqa: F811
    site, trip, (raw, first, (sharp, last), others) = ready(world)
    world.conn.execute("UPDATE almanac.trip_asset SET asset_id=%s WHERE trip_id=%s AND asset_id=%s", (first, trip, sharp))
    there = lambda: first in {a for a, _ in score.waiting(world.pipe, world.a, [trip])}
    assert there() and site.post("score", {"trip": trip, "to": ["p"], "what": ask.WHAT})["queued"]
    world.conn.execute("UPDATE almanac.moment_asset SET left_out='maybe private' WHERE asset_id=%s", (raw,))
    world.conn.execute("UPDATE almanac.photo_score SET checked_at=now() - interval '5 minutes'")
    score.recheck(world.pipe, world.a)
    assert not there() and not world.conn.execute("SELECT 1 FROM almanac.photo_score WHERE asset_id=%s", (first,)).fetchone()


def test_a_stop_is_the_owners_once_they_say_so_and_covers_the_whole_shot(world):  # noqa: F811
    site, trip, (raw, first, (sharp, last), _) = ready(world)
    owner, conn = Site(world.pipe, world.b), world.conn
    go = lambda s: s.post("score", {"trip": trip, "to": ["p"], "what": ask.WHAT})["queued"]
    go(site)
    site.post("score", {"trip": trip, "stop": True})  # by the partner first
    theirs = owner.post("picks", {"trip": trip})["paused"]
    assert theirs and owner.post("score", {"trip": trip, "stop": True})["stopped"] == theirs
    assert not owner.post("picks", {"trip": trip})["paused"]
    assert go(site) and not conn.execute("SELECT 1 FROM almanac.photo_score WHERE owner_id=%s AND stopped_by IS NULL", (world.b,)).fetchone()

    # The JPEG was stopped; now the RAW of the same shot stands in the album.
    conn.execute("DELETE FROM almanac.photo_score")
    conn.execute("DELETE FROM almanac.job")
    conn.execute("UPDATE almanac.trip_asset SET asset_id=%s WHERE trip_id=%s AND asset_id=%s", (first, trip, sharp))
    go(site)
    conn.execute("UPDATE almanac.photo_score SET stopped_by=%s WHERE asset_id=%s", (world.b, first))  # by somebody else than who asks
    conn.execute("UPDATE almanac.trip_asset SET asset_id=%s WHERE trip_id=%s AND asset_id=%s", (raw, trip, first))
    photo = [(raw, world.a)]
    offered = lambda **more: raw in {a for a, _ in score.waiting(world.pipe, world.b, [trip], **more)}
    conn.execute("UPDATE almanac.photo_score SET stopped_by=%s WHERE asset_id=%s", (world.a, first))
    assert not offered() and not score.lay_out(world.pipe, world.b, photo, ["p"], ask.WHAT)  # the partner may not
    assert not score.lay_out(world.pipe, world.a, photo, ["p"], ask.WHAT, standing=True)  # nor the setting
    # Laid out before the stop: the worker looks too.
    conn.execute("INSERT INTO almanac.photo_score (asset_id, owner_id, user_id, standing, allowed_to, allowed_what, ask, names, versions, sha) "
                 "SELECT %s, owner_id, user_id, false, allowed_to, allowed_what, ask, names, versions, 'x' FROM almanac.photo_score WHERE asset_id=%s", (raw, first))
    assert not conn.execute(score.MAY, ("10 minutes", raw, "x")).fetchone()
    conn.execute("DELETE FROM almanac.photo_score WHERE asset_id=%s", (raw,))
    assert score.lay_out(world.pipe, world.a, photo, ["p"], ask.WHAT) == 1  # the owner says yes again: for the shot
    assert not conn.execute("SELECT 1 FROM almanac.photo_score WHERE stopped_by IS NOT NULL AND asset_id=%s", (first,)).fetchone()


def test_one_frame_of_each_view_goes_and_only_what_is_worth_it(world, monkeypatch):  # noqa: F811
    site, trip, _ = ready(world)
    conn, pipe = world.conn, world.pipe
    wait = lambda: [a for a, _ in score.waiting(pipe, world.a, [trip])]
    first = wait()
    lib = pipe.library(world.a)
    of = dict(conn.execute("SELECT asset_id, moment_id FROM almanac.moment_asset").fetchall())
    one, two = next((a, b) for a in first for b in first if a != b and of[a] == of[b] and {str(a), str(b)} <= set(lib.rows["id"]))
    at = {a: i for i, a in enumerate(lib.rows["id"])}
    lib.vecs[at[str(two)]] = lib.vecs[at[str(one)]]
    monkeypatch.setattr(pipe.db, "vectors_of", lambda ids: {i: v for o in (world.a, world.b) for i, v in zip(pipe.library(o).rows["id"], pipe.library(o).vecs) if UUID(i) in set(ids)})
    conn.execute("UPDATE almanac.trip_asset SET value=5.5 WHERE asset_id=%s", (one,))
    conn.execute("UPDATE almanac.trip_asset SET value=5.9 WHERE asset_id=%s", (two,))
    assert two in wait() and one not in wait()  # the better of the two
    low = next(a for a in first if a not in (one, two))
    conn.execute("UPDATE almanac.trip_asset SET value=4.9 WHERE asset_id=%s", (low,))
    assert low in wait()
    monkeypatch.setitem(choose.RULES, "send", 5)
    assert low not in wait()
    monkeypatch.setitem(choose.RULES, "send", 0)
    site.post("score", {"trip": trip, "to": ["p"], "what": ask.WHAT})
    assert one not in wait()  # its twin went, or was stopped: it does not take its place
    send(world, Critic(says=5))
    known = choose.look(pipe, tuple(sorted((world.a, world.b))), "partners", [str(one), str(two)])
    assert known[str(one)].by == "models" and known[str(one)].quality < known[str(two)].quality


def test_a_second_model_is_asked_only_where_it_could_change_something(world):  # noqa: F811
    site, trip, _ = ready(world)
    for says, feeling, both in ((3, 1, False), (9, 3, False), (6, 1, True), (3, 7, True)):
        world.conn.execute("DELETE FROM almanac.photo_score")
        world.conn.execute("DELETE FROM almanac.model_call")
        world.conn.execute("DELETE FROM almanac.job")
        site.post("score", {"trip": trip, "to": ["p"], "what": ask.WHAT})
        world.conn.execute("UPDATE almanac.photo_score SET ask = ask || '{\"why\": []}'")
        assert {m for m, *_ in send(world, Critic(says=says, feeling=feeling)).asked} == ({"x", "y"} if both else {"x"}), (says, feeling)


def test_an_admin_switches_it_on_for_everybody_and_a_person_can_say_no(world):  # noqa: F811
    site, trip, _ = ready(world)
    conn = world.conn
    conn.execute("DELETE FROM almanac.user_setting")
    yes = {"cloud": True, "everybody": True, "every_hours": 6, "score": {"to": ["p"], "what": ask.WHAT}}
    for bad in ({**yes, "every_hours": 0.1}, {**yes, "cloud": None}, {**yes, "score": {"to": ["q"], "what": ask.WHAT}}, {**yes, "score": {"to": ["p"], "what": "less"}}):
        with pytest.raises(ValueError):
            site.post("everyone", bad)
    assert not score.update(world.pipe, world.a) and not watch.people(world.pipe)
    assert site.post("everyone", yes)["everyone"]["every_hours"] == 6
    assert {world.a, world.b} <= set(watch.people(world.pipe)) and world.pipe.cloud_allowed(world.b)
    assert score.update(world.pipe, world.a) and send(world, Critic()).asked  # the worker looks it up by itself
    profile.save(conn, world.b, profile.Profile(consent=False))
    assert not score.update(world.pipe, world.b)
    profile.save(conn, world.b, profile.Profile(score=False))
    assert not score.update(world.pipe, world.b)
    profile.save(conn, world.b, profile.Profile())
    assert score.update(world.pipe, world.b)
    assert site.post("everyone", {**yes, "score": None}) and not send(world, Critic()).asked  # switched off before they went


def test_costs_count_what_is_sent_and_not_the_whole_library(world):  # noqa: F811
    site, trip, _ = ready(world)
    site.post("everyone", {"cloud": True, "everybody": True, "every_hours": 12, "score": None})
    said = site.post("costs", {})
    row = next(r for r in said["rows"] if r["step"] == "Score")
    assert 0 < row["n"] < said["images"] and row["per_million_images"] < row["per_million_sent"] and row["done"] == 0
    assert said["rows"][0]["each"] == 0 and abs(said["usd"] - sum(r["n"] * r["each"] for r in said["rows"])) < 1e-9


def test_a_run_waits_for_enough_photos_of_all_people(world):  # noqa: F811
    site, _, _ = ready(world)
    yes = {"cloud": True, "everybody": True, "every_hours": 12, "least": None, "longest": 14, "score": {"to": ["p"], "what": ask.WHAT}}
    for bad in ({**yes, "near": 4}, {**yes, "near": True}, {**yes, "least": 3}, {**yes, "least": True}, {**yes, "longest": 0}):
        with pytest.raises(ValueError):
            site.post("everyone", bad)
    site.post("everyone", yes)
    pipe, them = world.pipe, [world.a, world.b]
    n = [len(score.waiting(pipe, o, owners={o})) for o in them]
    assert score.least(pipe.settings) == 25 and all(n)
    pipe.settings = replace(pipe.settings, least=sum(n) + 1)
    assert not score.enough(pipe, them)
    pipe.settings = replace(pipe.settings, least=sum(n))  # neither has so many alone
    assert score.enough(pipe, them)


def test_the_gateway_knows_when_an_admin_ends_the_cloud_default(world):  # noqa: F811
    site, _, _ = ready(world)
    world.conn.execute("DELETE FROM almanac.user_setting")
    gate = Gateway(replace(world.settings, consent_mode=ConsentMode.OPT_OUT), world.conn, {"p": Critic()})  # started with an older setting
    ask_ = lambda: gate.run(world.settings.models["x"], Request("score", "q", {"type": "object"}, (b"x",)), [world.a])
    assert ask_()
    site.post("everyone", {"cloud": False, "everybody": False, "every_hours": 12, "score": None})
    with pytest.raises(ConsentDenied):
        ask_()
