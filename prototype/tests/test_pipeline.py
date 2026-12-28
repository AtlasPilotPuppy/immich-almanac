"""The stages against a real (schema-only) Immich database, with synthetic people and pictures."""
import hashlib
import json
from uuid import uuid4
from collections import Counter
import uuid
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from uuid import UUID

import numpy as np
import pytest
from PIL import Image
from psycopg.types.json import Jsonb

from almanac import choose, places, profile, work as runs, worker
from almanac.config import ModelSpec, ProviderSpec, Route, Settings
from almanac.jobs import Queue
from almanac.models import Reply
from almanac.moments import origin
from almanac.pipeline import OFTEN, Pipeline
from almanac.source.db import ImmichDB
from almanac.web import Site

HOME, FAR = (40.0, -100.0), (44.0, -100.0)
START = datetime(2023, 5, 1, 12, tzinfo=timezone.utc)
ANSWER = ('{"activity": ["trail/camping"], "scene": ["lake"], "subject": ["group"], "light": [], "matters": "nice", "seen": "Tents.", "best": [1]}')


class World:
    """Two partners who share both ways, a third person who receives but does not give, and a stranger."""

    def __init__(self, conn, dsn, make, folder):
        self.conn, self.make, self.folder = conn, make, folder
        self.a, self.b, self.c, self.stranger = (make.user() for _ in range(4))
        for x, y in ((self.a, self.b), (self.b, self.a), (self.a, self.c)):
            conn.execute('INSERT INTO public.partner ("sharedById","sharedWithId","inTimeline") VALUES (%s,%s,true)', (x, y))
        for u in (self.a, self.b, self.c, self.stranger):  # money is the matter of test_credits
            conn.execute("INSERT INTO almanac.money (user_id, manages) VALUES (%s, true)", (u,))
        Image.new("RGB", (250, 250), "green").save(folder / "small.jpg")
        for owner, state in ((self.a, "Home"), (self.b, "Home")):
            for d in range(30):
                self.photo(owner, d, HOME, "Hometown", state)
        for d in (30, 31, 32):
            for n in range(6):
                self.photo(self.a, d, FAR, "Faraway", "Beyond", minutes=n)
        self.theirs = [self.photo(self.b, d, FAR, "Faraway", "Beyond", minutes=n + 30) for d in (31, 32) for n in range(5)]
        self.settings = Settings(budget_usd=1.0, data_dir=folder / "data", path_map={"/up": str(folder)}, places_level="off",
                                 providers={"p": ProviderSpec("u", "K")}, models={m: ModelSpec(m, 1, 1, 100, "p") for m in "xy"},
                                 routes={"both": Route(("x", "y"))}, default_route="both")
        self.dsn = dsn
        self.pipe = Pipeline(self.settings, ImmichDB(dsn), conn, places.Index([], []))
        self.pipe.tagger.closer = lambda vecs: (["Underwear"] * len(vecs), np.full(len(vecs), 0.9), np.ones(len(vecs), bool))
        self.pipe.tagger.private = lambda vecs: (np.zeros(len(vecs), bool), ["Underwear"] * len(vecs), np.zeros(len(vecs)))
        self.pipe.tagger.not_a_memory = lambda vecs, text, camera: (["document" if n >= 100 else None for n in text], np.minimum(text / 200, 1))
        self.pipe.tagger.showing = lambda vecs, when: (np.zeros(len(vecs), bool), np.zeros(len(vecs)))
        self.pipe.tagger.tags = lambda mean, names: "camping 0.9"
        self.pipe.tagger.prints = lambda vecs: np.zeros(len(vecs), bool)

    def photo(self, owner, day, place, city, state, minutes=0):
        i = self.make.asset(owner, taken=START + timedelta(days=day, minutes=minutes))
        self.conn.execute('UPDATE public.asset_exif SET latitude=%s, longitude=%s, city=%s, state=%s, country=\'X\', make=\'Cam\' '
                          'WHERE "assetId"=%s', (*place, city, state, i))
        self.conn.execute('INSERT INTO public.asset_file ("assetId", type, path) VALUES (%s,\'thumbnail\',\'/up/small.jpg\'), '
                          "(%s,'preview','/up/small.jpg')", (i, i))
        return i

    def pictures(self, site, trip):
        """What shows of a trip: small copies of its photos, one by one."""
        cover = self.conn.execute("SELECT cover FROM almanac.trip WHERE id=%s", (trip,)).fetchone()[0]
        return {a for a in cover if site.picture(f"cover/{trip}-{a}.jpg")}

    def group(self, source="partners"):
        return next(g for g in self.pipe.groups_of(self.a) if g.source == source)

    def consent(self, *people):
        for x in people:
            profile.save(self.conn, x, profile.Profile(consent=True))


@pytest.fixture
def world(conn, dsn, make, tmp_path):
    return World(conn, dsn, make, tmp_path)


class Provider:
    def __init__(self):
        self.images = []

    def complete(self, model, request):
        self.images.append(request.images[0])
        return Reply(ANSWER, 1000, 10)


def work(world, dsn, provider=None):
    provider = provider or Provider()
    queue, conn = Queue(world.conn), world.conn
    while job := queue.claim("detect"):
        worker.handle(conn, world.settings, {"p": provider}, queue, job)
    return provider


def test_partners_get_one_trip_from_both_libraries(world):
    pipe, group = world.pipe, world.group()
    assert set(group.members) == {world.a, world.b}
    assert pipe.build(group, 10)["trips"] == 1
    trip, = pipe.trips(group.members, "partners")
    assert trip["title"] == "Faraway, 31 May to 2 Jun 2023" and trip["photos"] == 28
    assert trip["by"] == {str(world.a): 18, str(world.b): 10}
    assert pipe.unseen(trip["id"], group.members) == []
    # The one who only receives has a library of their own, without the others' trips.
    assert [g.members for g in pipe.groups_of(world.c)] == [(world.c,)]
    assert not Site(pipe, world.c).trips()


def test_nothing_is_sent_without_consent_a_look_and_the_same_picture(world, dsn):
    pipe, group = world.pipe, world.group()
    world.consent(world.a)
    pipe.build(group, 10)
    site = Site(pipe, world.a)
    sets = site.sets()
    assert sets and {s["owner"] for s in sets} == {str(world.a)}  # the partner has not agreed
    everything = dict(world.conn.execute("SELECT id, sheet_sha FROM almanac.moment WHERE sheet_sha IS NOT NULL").fetchall())
    assert len(everything) > len(sets)
    assert not work(world, dsn).images                              # nobody has looked yet
    first, second = sets[0], sets[1]
    assert site.post("look", {"to": ["p"], "allow": {first["id"]: "0" * 64}, "refuse": []})["queued"] == 0  # not the picture shown
    assert site.post("look", {"to": ["p"], "allow": {m: s for m, s in everything.items() if m != second["id"]}, "refuse": [second["id"]]})["queued"] == len(sets) - 1
    next(pipe.sheets.glob(f"{first['id']}-*")).write_bytes(b"swapped")    # changed after the look
    sent = work(world, dsn)
    assert len(sent.images) == 2 * (len(sets) - 2) and b"swapped" not in sent.images
    assert not {second["id"]} & {s["id"] for s in site.sets()}
    assert site.post("look", {"to": ["p"], "allow": {second["id"]: second["sha"]}, "refuse": []})["queued"] == 0  # a refusal stays


def test_withdrawing_consent_stops_what_is_already_queued(world, dsn):
    world.consent(world.a, world.b)
    world.pipe.build(world.group(), 10)
    site = Site(world.pipe, world.a)
    assert site.post("look", {"to": ["p"], "allow": {s["id"]: s["sha"] for s in site.sets()}, "refuse": []})["queued"]
    for x in (world.a, world.b):
        profile.save(world.conn, x, profile.Profile(consent=False))
    assert not work(world, dsn).images


def test_a_spent_budget_leaves_jobs_waiting_without_using_up_their_tries(world, dsn):
    world.consent(world.a, world.b)
    world.pipe.build(world.group(), 10)
    site = Site(world.pipe, world.a)
    site.post("look", {"to": ["p"], "allow": {s["id"]: s["sha"] for s in site.sets()}, "refuse": []})
    world.settings = replace(world.settings, budget_usd=0.0)
    assert not work(world, dsn).images
    assert world.conn.execute("SELECT DISTINCT state, attempts FROM almanac.job").fetchall() == [("queued", 0)]


def test_answers_change_the_words_and_a_person_has_the_last_one(world, dsn):
    world.consent(world.a, world.b)
    pipe, group = world.pipe, world.group()
    pipe.build(group, 10)
    site = Site(pipe, world.a)
    site.post("look", {"to": ["p"], "allow": {s["id"]: s["sha"] for s in site.sets()}, "refuse": []})
    work(world, dsn)
    trip, = site.trips()
    assert trip["activities"] == ["camping"] and trip["description"].startswith("Camping.")
    site.post("trip", {"id": trip["id"], "action": "save", "title": "Our lake", "description": "Best days."})
    world.photo(world.a, 30, FAR, "Faraway", "Beyond", minutes=-20)  # an earlier photo arrives: still the same trip
    fresh = Pipeline(world.settings, pipe.db, world.conn, pipe.index)
    fresh.tagger = pipe.tagger
    fresh.build(group, 10)
    again, = fresh.trips(group.members, "partners")
    assert (again["id"], again["title"], again["photos"]) == (trip["id"], "Our lake", 29)
    assert Site(pipe, world.b).post("trip", {"id": trip["id"], "action": "approve", "title": "Our lake", "description": ""})["trip"]["status"] == "approved"
    for outsider in (world.c, world.stranger):
        with pytest.raises(ValueError):
            Site(pipe, outsider).post("trip", {"id": trip["id"], "action": "reopen"})
        assert not world.pictures(Site(pipe, outsider), trip["id"])


def test_approval_drops_photos_that_are_no_longer_shared(world):
    pipe, group = world.pipe, world.group()
    pipe.build(group, 0)
    trip, = pipe.trips(group.members, "partners")
    world.conn.execute('DELETE FROM public.partner WHERE "sharedById"=%s', (world.b,))
    assert set(pipe.unseen(trip["id"], group.members)) == set(world.theirs)
    pipe.decide(trip["id"], group.members, "approve", "T", "")
    left = {r[0] for r in world.conn.execute("SELECT asset_id FROM almanac.trip_asset")}
    assert left and not left & set(world.theirs)


def test_sorting_writes_only_what_changed(world):
    """Rows that stay as they are keep their version (xmin): each write would make every page be worked out again."""
    from almanac import people
    world.pipe.build(world.group(), 0)
    people.refresh(world.pipe)
    tables = ("trip", "trip_asset", "trip_moment", "moment", "moment_asset", "face_name")
    rows = lambda: {t: {str(r) for r in world.conn.execute(f"SELECT xmin::text, x.* FROM almanac.{t} x")} for t in tables}
    before = rows()
    assert before["trip_asset"] and before["trip"]
    world.pipe.build_trips(world.group())
    people.refresh(world.pipe)
    assert rows() == before
    photo, trip = world.conn.execute("SELECT asset_id, trip_id FROM almanac.trip_asset WHERE value IS NOT NULL OR short LIMIT 1").fetchone()
    world.conn.execute("UPDATE almanac.trip_asset SET short = NOT short WHERE asset_id=%s AND trip_id=%s", (photo, trip))
    world.pipe.build_trips(world.group())
    assert len(rows()["trip_asset"] - before["trip_asset"]) == 1, "what is wrong is put right, and nothing else is touched"


def test_a_page_of_trips_asks_no_more_for_many_than_for_a_few(world):
    world.pipe.build(world.group(), 0)
    group, asked = world.group(), []
    first = world.conn.execute("SELECT id FROM almanac.trip WHERE members=%s AND source=%s LIMIT 1", (sorted(group.members), group.source)).fetchone()[0]

    class Counts:
        def __init__(self, conn):
            self.conn = conn

        def execute(self, *a, **k):
            asked.append(a[0])
            return self.conn.execute(*a, **k)

        def __getattr__(self, name):
            return getattr(self.conn, name)

    def count():
        asked.clear()
        real, world.pipe.conn = world.pipe.conn, Counts(world.pipe.conn)
        try:
            return len(world.pipe.trips(group.members, group.source, world.a)), len(asked)
        finally:
            world.pipe.conn = real
    few, questions = count()
    for n in range(12):
        world.conn.execute("INSERT INTO almanac.trip (id, members, source, first_day, last_day, facts, kind) SELECT id || %s, members, source, first_day, last_day, facts, kind FROM almanac.trip WHERE id=%s", (f"-{n}", first))
    assert count() == (few + 12, questions)


def test_photos_in_a_shared_album_join_the_trip_only_when_everyone_is_in_the_album(world):
    guest = world.photo(world.stranger, 31, FAR, "Faraway", "Beyond", minutes=90)
    album = uuid.uuid4()
    world.conn.execute('INSERT INTO public.album (id, "albumName", description) VALUES (%s,\'Friends\',\'\')', (album,))
    world.conn.execute('INSERT INTO public.album_asset ("albumId","assetId") VALUES (%s,%s)', (album, guest))
    join = lambda u, role: world.conn.execute('INSERT INTO public.album_user ("albumId","userId",role) VALUES (%s,%s,%s)', (album, u, role))
    join(world.stranger, "owner")
    join(world.a, "editor")
    world.pipe.build_trips(world.group())
    in_trip = lambda: {r[0] for r in world.conn.execute("SELECT asset_id FROM almanac.trip_asset")}
    assert guest not in in_trip()
    join(world.b, "editor")
    world.pipe.build_trips(world.group())
    assert guest in in_trip()


def test_what_a_guest_shared_is_worked_on_only_where_the_server_says_so_and_never_the_rest(world):
    from dataclasses import replace
    from almanac.quality import score
    guest = world.stranger
    photos = [world.photo(guest, 31, FAR, "Faraway", "Beyond", minutes=90 + 3 * n) for n in range(6)]
    given, own = photos[:5], photos[5]
    album = uuid.uuid4()
    world.conn.execute('INSERT INTO public.album (id, "albumName", description) VALUES (%s,\'Friends\',\'\')', (album,))
    for p in given:
        world.conn.execute('INSERT INTO public.album_asset ("albumId","assetId") VALUES (%s,%s)', (album, p))
    for u, role in ((guest, "owner"), (world.a, "editor"), (world.b, "editor")):
        world.conn.execute('INSERT INTO public.album_user ("albumId","userId",role) VALUES (%s,%s,%s)', (album, u, role))
    world.consent(world.a)
    world.consent(guest)
    pipe, group = world.pipe, world.group()
    pipe.build_moments(guest)
    pipe.build(group, 0)
    theirs = lambda: [r[0] for r in world.conn.execute("SELECT DISTINCT m.id FROM almanac.moment m JOIN almanac.trip_moment x ON x.moment_id = m.id JOIN almanac.trip t ON t.id = x.trip_id WHERE m.owner_id=%s AND t.members=%s", (guest, list(group.members)))]
    trips = [t for t, in world.conn.execute("SELECT id FROM almanac.trip WHERE members=%s AND parent IS NULL AND source <> 'album'", (list(group.members),))]
    sent = lambda: {a for a, o in score.waiting(pipe, world.a, trips) if o == guest}
    assert not theirs() and not sent()
    pipe.settings = replace(pipe.settings, send_shared=True)
    pipe.build_trips(group)
    ids = theirs()
    assert ids and sent() and sent() <= set(given)
    pipe.prepare(ids)
    tiles = {a for t, in world.conn.execute("SELECT tiles FROM almanac.moment WHERE id = ANY(%s)", (ids,)) for a in t}
    assert tiles and tiles <= set(given) and own not in tiles, "what they did not share is on no sheet"
    assert pipe.viewable(world.a, ids) == set(ids)
    world.conn.execute('DELETE FROM public.album_asset WHERE "assetId"=%s', (next(iter(tiles)),))
    assert not pipe.viewable(world.a, ids), "taken out of the album again: nothing about it is shown"


def test_kept_here_stays_so_when_an_earlier_photo_gives_the_moment_a_new_id(world, dsn):
    world.consent(world.a)
    pipe, group = world.pipe, world.group()
    pipe.build(group, 10)
    site = Site(pipe, world.a)
    before = {s["id"] for s in site.sets()}
    first = world.conn.execute("SELECT id FROM almanac.moment WHERE id = ANY(%s) ORDER BY starts_at LIMIT 1", (list(before),)).fetchone()[0]
    site.post("look", {"to": ["p"], "allow": {}, "refuse": [first]})
    world.photo(world.a, 30, FAR, "Faraway", "Beyond", minutes=-5)
    fresh = Pipeline(world.settings, pipe.db, world.conn, pipe.index)
    fresh.tagger = pipe.tagger
    fresh.build(group, 10)
    assert {s["id"] for s in Site(fresh, world.a).sets()} == before - {first}


def test_a_photo_added_later_needs_a_new_look(world, dsn):
    world.consent(world.a)
    pipe, group = world.pipe, world.group()
    pipe.build(group, 10)
    site = Site(pipe, world.a)
    site.post("look", {"to": ["p"], "allow": {s["id"]: s["sha"] for s in site.sets()}, "refuse": []})
    world.photo(world.a, 30, FAR, "Faraway", "Beyond", minutes=20)
    fresh = Pipeline(world.settings, pipe.db, world.conn, pipe.index)
    fresh.tagger = pipe.tagger
    fresh.build_moments(world.a)
    assert len(work(world, dsn).images) == 2 * 2  # three days were allowed, one has changed


def test_a_labelled_set_that_changed_comes_back_for_a_look(world, dsn):
    world.consent(world.a)
    pipe, group = world.pipe, world.group()
    pipe.build(group, 10)
    site = Site(pipe, world.a)
    first = site.sets()[0]
    site.post("look", {"to": ["p"], "allow": {first["id"]: first["sha"]}, "refuse": []})
    asked = len(work(world, dsn).images)
    assert asked and first["id"] not in {s["id"] for s in site.sets()}      # labelled, and done with
    gone = world.conn.execute("SELECT asset_id FROM almanac.moment_asset WHERE moment_id=%s AND left_out IS NULL ORDER BY position LIMIT 1", (first["id"],)).fetchone()[0]
    pipe.review({world.a}, [], [str(gone)])                                 # "keep private": the go-ahead ends
    assert first["id"] not in {s["id"] for s in site.sets()} and site.picture(f"sheets/{first['id']}.jpg") is None
    pipe.build(group, 1)                                                    # the next update draws it without that photo
    again = next(s for s in site.sets() if s["id"] == first["id"])
    assert again["sha"] != first["sha"] and not again["allowed"]
    site.post("look", {"to": ["p"], "allow": {again["id"]: again["sha"]}, "refuse": []})
    from almanac import detect
    assert not detect.current(world.conn, first["id"])                      # what was said with that photo in it is not used
    assert len(work(world, dsn).images) == asked and detect.current(world.conn, first["id"])
    assert first["id"] not in {s["id"] for s in site.sets()}


def test_the_page_stops_showing_what_is_no_longer_shared(world):
    world.consent(world.a, world.b)
    pipe, group = world.pipe, world.group()
    pipe.build(group, 10)
    site = Site(pipe, world.a)
    theirs = [s["id"] for s in site.sets() if s["owner"] == str(world.b)]
    trip, = site.trips()
    assert theirs and all(site.picture(f"sheets/{m}.jpg") for m in theirs) and world.pictures(site, trip["id"]) & set(world.theirs)
    world.conn.execute('DELETE FROM public.partner WHERE "sharedById"=%s', (world.b,))
    assert not any(site.picture(f"sheets/{m}.jpg") for m in theirs) and not world.pictures(site, trip["id"]) & set(world.theirs)
    site._read = -1000.0  # half a minute later
    assert not site.trips() and {s["owner"] for s in site.sets()} == {str(world.a)}


def test_an_album_waits_for_a_fresh_look_at_sharing(world, dsn, monkeypatch):
    pipe, group = world.pipe, world.group()
    pipe.build(group, 0)
    trip, = pipe.trips(group.members, "partners")
    made = []
    monkeypatch.setattr(worker.albums, "make", lambda conn, api, tid, guest=None: made.append(tid))
    monkeypatch.setenv("KEY", "k")
    settings = replace(world.settings, immich_url="http://immich.test", immich_keys={str(world.a): "KEY"})

    def publish():
        world.conn.execute("UPDATE almanac.job SET run_after=now()")
        queue = Queue(world.conn)
        worker.handle(world.conn, settings, {}, queue, queue.claim("publish"))
    pipe.decide(trip["id"], group.members, "approve", "T", "")
    world.conn.execute("UPDATE almanac.trip SET checked_at=now() - interval '1 hour'")
    publish()
    assert not made and world.conn.execute("SELECT state, attempts FROM almanac.job").fetchall() == [("queued", 0)]
    Site(pipe, world.a).progress()  # the page is open: checked again
    publish()
    assert made == [trip["id"]]
    world.conn.execute("UPDATE almanac.trip SET checked_at=now() - interval '1 hour'")
    world.conn.execute('DELETE FROM public.partner WHERE "sharedById"=%s', (world.b,))
    pipe.recheck(world.a)
    assert world.conn.execute("SELECT status FROM almanac.trip").fetchone()[0] == "proposed"


def test_an_album_can_be_changed_after_it_was_asked_for_and_after_it_was_made(world, dsn, monkeypatch):
    pipe, group = world.pipe, world.group()
    pipe.build(group, 0)
    site = Site(pipe, world.a)
    trip, = site.trips()
    tid, act = trip["id"], lambda **more: site.post("trip", {"id": trip["id"], **more})["trip"]
    act(action="approve", title="T", description="")
    photo = world.conn.execute("SELECT asset_id FROM almanac.trip_asset WHERE trip_id=%s ORDER BY position LIMIT 1", (tid,)).fetchone()[0]
    now = lambda: world.conn.execute("SELECT title, status, (SELECT chosen FROM almanac.trip_asset WHERE trip_id=t.id AND asset_id=%s) FROM almanac.trip t", (photo,)).fetchone()
    choose.pick(pipe, world.a, world.a, photo, None)
    assert act(action="save", title="Better", description="")["status"] == "approved" and now() == ("Better", "approved", None)
    size = site.post("size", {"trip": tid, "n": 3})["trip"]
    assert size["size"]["wish"] == 3 and size["chosen"] == min(3, size["size"]["good"]) and size["wait"] == ""
    pipe.build(group, 0)
    assert now() == ("Better", "approved", None)                             # an update of the library leaves it as it is
    with pytest.raises(ValueError):
        act(action="update", title="Better", description="")                 # there is nothing in Immich yet
    ids = worker.albums.wanted(world.conn, tid)[2]
    run = world.conn.execute("INSERT INTO almanac.run (id, stage, dry_run) VALUES (gen_random_uuid(),'albums',false) RETURNING id").fetchone()[0]
    world.conn.execute("INSERT INTO almanac.change (run_id, owner_id, op, target, after, status) VALUES (%s,%s,'create_album',%s,%s,'applied')",
                       (run, world.a, json.dumps({"trip": tid, "asset_ids": ids}), json.dumps({"title": "Better", "description": ""})))
    world.conn.execute("UPDATE almanac.trip SET status='published'")
    world.conn.execute("UPDATE almanac.job SET state='done'")
    assert not site.trips()[0]["behind"]
    choose.pick(pipe, world.a, world.a, photo, "album")
    assert site.trips()[0]["behind"]
    assert act(action="update", title="Best", description="")["wait"] == "" and now() == ("Best", "published", "album")
    did = []
    monkeypatch.setattr(worker.albums, "update", lambda conn, api, t, guest=None: did.append(t))
    monkeypatch.setenv("KEY", "k")
    queue = Queue(world.conn)
    worker.handle(world.conn, replace(world.settings, immich_url="http://immich.test", immich_keys={str(world.a): "KEY"}), {}, queue, queue.claim("publish"))
    assert did == [tid]


def test_whose_an_album_is_follows_the_rule_and_everybody_on_the_trip_can_change_it(world):
    pipe, group = world.pipe, world.group()
    pipe.build(group, 0)
    trip, = pipe.trips(group.members, "partners")
    tid, n = trip["id"], Counter(pipe.db.owner_of([a for a, in world.conn.execute("SELECT asset_id FROM almanac.trip_asset WHERE short")]).values())
    most, least = sorted(group.members, key=lambda m: (-n[m], m != world.b))
    rule = lambda r: setattr(pipe, "settings", replace(pipe.settings, album_owner=r))
    has = lambda *who: runs.alive(world.conn, "worker", {"albums": [str(x) for x in who]})
    has(world.a, world.b)
    assert pipe.album_owner(tid, group.members, least) == most
    rule("asked")
    assert pipe.album_owner(tid, group.members, least) == least
    rule(str(least))
    assert pipe.album_owner(tid, group.members, most) == least
    pipe.settings = replace(pipe.settings, album_owner=str(uuid4()), album_else="asked")
    assert pipe.album_owner(tid, group.members, least) == least and pipe.album_owner(tid, group.members, most) == most, "the chosen person was not there"
    rule("taken")
    assert pipe.album_owner(tid, group.members, least) in group.members
    rule(str(least))
    has(most)
    assert pipe.album_owner(tid, group.members, most) == most, "somebody without a key cannot have an album made"
    has(world.a, world.b)
    stranger = uuid4()
    assert pipe.album_owner(tid, group.members, stranger) == stranger
    pipe.decide(tid, group.members, "approve", "T", "", by=most)
    assert world.conn.execute("SELECT approved_by, asked_by FROM almanac.trip").fetchone() == (least, most) and pipe.trip(tid)["owner"] == str(least)
    world.conn.execute("UPDATE almanac.trip SET status='published'"), world.conn.execute("UPDATE almanac.job SET state='done'")
    run = world.conn.execute("INSERT INTO almanac.run (stage, dry_run) VALUES ('albums',false) RETURNING id").fetchone()[0]
    world.conn.execute("INSERT INTO almanac.change (run_id, owner_id, op, target, after, status) VALUES (%s,%s,'create_album',%s,'{\"title\": \"T\", \"description\": \"\"}','applied')",
                       (run, least, json.dumps({"trip": tid, "asset_ids": worker.albums.wanted(world.conn, tid)[2]})))
    # A photo that comes later waits beside the album, and what is held back later leaves it.
    gone = world.conn.execute("DELETE FROM almanac.trip_asset WHERE asset_id = (SELECT asset_id FROM almanac.trip_asset ORDER BY position LIMIT 1) RETURNING asset_id").fetchone()[0]
    pipe.build(group, 0)
    assert world.conn.execute("SELECT short, chosen FROM almanac.trip_asset WHERE asset_id=%s", (gone,)).fetchone() == (False, None)
    assert next(x for x in choose.page(pipe, most, tid)["photos"] if x["id"] == str(gone))["chosen"] == "more"
    choose.pick(pipe, most, pipe.db.owner_of([gone])[gone], gone, "album")
    assert str(gone) in worker.albums.wanted(world.conn, tid)[2]
    assert pipe.decide(tid, group.members, "update", "T", "", by=most), "not only its owner"


def test_agreeing_again_sends_what_was_dropped(world, dsn):
    world.consent(world.a)
    pipe = world.pipe
    pipe.build(world.group(), 10)
    site = Site(pipe, world.a)
    allow = lambda: site.post("look", {"to": ["p"], "allow": {s["id"]: s["sha"] for s in site.sets()}, "refuse": []})["queued"]
    n = allow()
    profile.save(world.conn, world.a, profile.Profile(consent=False))
    assert not work(world, dsn).images
    world.consent(world.a)
    assert not any(s["allowed"] for s in site.sets()) and allow() == n
    assert len(work(world, dsn).images) == 2 * n


def test_words_of_a_partner_without_consent_are_not_sent(world):
    own = {"own_x": {"name": "Secret club", "activities": {"meet": "secret meeting"}}}
    profile.save(world.conn, world.b, profile.Profile(consent=False, own=own))
    world.consent(world.a)
    world.pipe.build(world.group(), 0)
    assert "own_x" not in worker.own_names(world.conn, world.settings, world.a)
    profile.save(world.conn, world.b, profile.Profile(consent=True, own=own))
    assert "own_x" in worker.own_names(world.conn, world.settings, world.a)


def test_a_person_decides_about_photos_the_filter_holds_back(world, dsn):
    world.consent(world.a)
    pipe, group = world.pipe, world.group()

    def first_three(vecs):  # of the last trip day of each person
        held = np.zeros(len(vecs), bool)
        held[-3:] = True
        return held, ["Underwear"] * len(vecs), np.array([0.1, *[0.9] * (len(vecs) - 1)][::-1])
    pipe.tagger.private = first_three
    pipe.tagger.closer = lambda vecs: (["Underwear"] * len(vecs), np.array([0.9, 0.9, 0.1]), np.array([True, True, False]))
    pipe.build(group, 10)
    site = Site(pipe, world.a)
    got = site.post("held", {"pile": "Probably fine"})
    assert got["piles"] == {"Probably fine": 1, "Underwear": 2}  # the partner has not agreed, so theirs are not listed
    ids = [x["id"] for pile in got["piles"] for x in site.post("held", {"pile": pile})["photos"]]
    first = site.post("held", {})
    assert first["pile"] == "Probably fine" and first["photos"] == got["photos"] and site.post("held", {"pile": "Nothing of the kind", "skip": 120})["photos"] == got["photos"], "one question is enough to begin"
    assert pipe.held_where(world.a, {world.a}) == {"trips": 3, "other": 0, "others": 3}
    assert site.picture(f"held/{ids[0]}.jpg") and not Site(pipe, world.stranger).picture(f"held/{ids[0]}.jpg")
    assert Site(pipe, world.stranger).post("review", {"fine": ids, "keep": []}) == {"done": 0}
    lock = lambda v: world.conn.execute("UPDATE public.asset SET visibility=%s WHERE id=%s", (v, ids[0]))
    lock("locked")
    assert sum(site.post("held", {})["piles"].values()) == 2 and site.post("review", {"fine": ids[:1], "keep": []}) == {"done": 0}
    lock("timeline")
    trip, = site.trips()
    before = trip["photos"]
    assert trip["held"] == 6
    assert site.post("review", {"fine": ids[:2], "keep": ids[2:]}) == {"done": 3}
    assert not site.picture(f"held/{ids[0]}.jpg") and site.post("held", {})["piles"] == {"Kept private": 1}  # in sight for its owner, who may think again
    fresh = Pipeline(world.settings, pipe.db, world.conn, pipe.index)
    fresh.tagger = pipe.tagger
    fresh.build(group, 10)  # the filter still says the same, but the person has spoken
    trip, = Site(fresh, world.a).trips()
    assert trip["photos"] == before + 2 and trip["held"] == 3
    chosen = {str(r[0]) for r in world.conn.execute("SELECT asset_id FROM almanac.trip_asset")}
    assert set(ids[:2]) <= chosen and ids[2] not in chosen


def test_a_picture_is_shown_only_as_drawn_and_only_while_its_photos_are_visible(world):
    world.consent(world.a, world.b)
    pipe, group = world.pipe, world.group()
    pipe.build(group, 10)
    site = Site(pipe, world.a)
    trip, = site.trips()
    shown = world.pictures(site, trip["id"])
    assert shown == {uuid.UUID(a) for a in trip["cover"]} and len(shown) == 12 and site.picture(f"hero/{trip['id']}-{min(shown)}.jpg")
    assert site.picture(f"cover/{trip['id']}-{uuid.uuid4()}.jpg") is None and site.picture(f"cover/{'0' * 16}-{min(shown)}.jpg") is None
    hidden = world.conn.execute("SELECT x FROM almanac.trip, unnest(cover) x WHERE x = ANY(%s)", (world.theirs,)).fetchone()[0]
    world.conn.execute("UPDATE public.asset SET visibility='locked' WHERE id=%s", (hidden,))
    assert world.pictures(site, trip["id"]) == shown - {hidden} and str(hidden) not in site.trips()[0]["cover"]  # the others stay
    one = site.sets()[0]
    next(pipe.sheets.glob(f"{one['id']}-*")).write_bytes(b"older")
    assert site.picture(f"sheets/{one['id']}.jpg") is None


def test_an_album_pool_tells_nothing_about_photos_outside_it(world):
    album = uuid.uuid4()
    world.conn.execute('INSERT INTO public.album (id, "albumName", description) VALUES (%s,\'Lake\',\'\')', (album,))
    for u, role in ((world.a, "owner"), (world.b, "editor"), (world.stranger, "viewer")):
        world.conn.execute('INSERT INTO public.album_user ("albumId","userId",role) VALUES (%s,%s,%s)', (album, u, role))
    # Shared: the last two days. Days 33 and 34 and the first day of the trip stay unshared.
    for d in (33, 34):
        world.photo(world.a, d, FAR, "Secret Town", "Beyond")
    world.conn.execute("""INSERT INTO public.album_asset ("albumId","assetId") SELECT %s, id FROM public.asset
        WHERE "ownerId" = ANY(%s) AND "localDateTime"::date IN ('2023-06-01','2023-06-02')""", (album, [world.a, world.b]))
    for n in range(40):  # so that the trip is not simply the whole album
        i = world.photo(world.b, n % 25, HOME, "Hometown", "Home", minutes=n + 5)
        world.conn.execute('INSERT INTO public.album_asset ("albumId","assetId") VALUES (%s,%s)', (album, i))
    pipe = world.pipe
    for g in pipe.groups_of(world.a):
        pipe.build(g, 0)
    group = world.group("album")
    trip, = pipe.trips(group.members, "album")
    assert trip["title"] == "Faraway, 1-2 Jun 2023" and trip["photos"] == 22 and "Secret" not in trip["description"]
    # An answer counts only while everyone in the album can open every photo it was made from.
    moment, inside = world.conn.execute("SELECT x.moment_id, array_agg(a.asset_id) FROM almanac.trip_moment x JOIN almanac.moment_asset a "
                                        "USING (moment_id) WHERE x.trip_id=%s GROUP BY 1 LIMIT 1", (trip["id"],)).fetchone()
    outside, = world.conn.execute("SELECT id FROM public.asset WHERE id NOT IN (SELECT \"assetId\" FROM public.album_asset) "
                                  "AND \"ownerId\"=%s LIMIT 1", (world.a,)).fetchone()
    world.conn.execute("INSERT INTO almanac.answer (moment_id, source, answer) VALUES (%s,'x','{\"activity\": [\"trail/camping\"]}')", (moment,))
    for photos, count in (([], 0), (inside, 1), ([*inside, outside], 0)):
        world.conn.execute("UPDATE almanac.answer SET photos=%s", (photos,))
        assert pipe.trips(group.members, "album")[0]["looked_at"] == count


def test_a_bad_key_is_never_repeated_in_an_error():
    from almanac.source.api import ImmichAPI
    with pytest.raises(ValueError) as e:
        ImmichAPI("http://immich.test", "se cret")
    assert "se cret" not in str(e.value)


def test_a_missing_file_does_not_spoil_a_sheet(tmp_path):
    import io

    from almanac.sheets import sheet
    Image.new("RGB", (250, 250), "red").save(tmp_path / "a.jpg")
    made = Image.open(io.BytesIO(sheet([tmp_path / "gone.jpg", tmp_path / "a.jpg"], 4, 256)))
    assert made.getpixel((128, 128)) == (0, 0, 0) and made.getpixel((384, 128))[0] > 200  # the second one is still the second one
    with pytest.raises(OSError):
        sheet([tmp_path / "gone.jpg"], 4, 256)


def test_a_photo_of_which_the_file_is_gone_is_in_no_album_until_it_is_back(world):
    c, pipe = world.conn, world.pipe
    pipe.build(world.group(), 10)
    trip = pipe.trips(world.group().members, "partners")[0]["id"]
    c.execute("INSERT INTO almanac.caption (id, trip_id, part_id, kind, position, moments, photos, owners, builds_on, card, people, sheets) VALUES ('c', %s, %s, 'album', 0, '{}', '{}', '{}', '{}', '{}', '{}', '{}')", (trip, trip))
    c.execute("INSERT INTO almanac.caption_text (caption_id, variant, answer) VALUES ('c', 'x', '{}')")
    album = lambda: {a for a, in c.execute("SELECT asset_id FROM almanac.trip_asset WHERE trip_id=%s", (trip,))}  # it stays the same trip, although its first photo is gone
    on_sheets = lambda: {a for t, in c.execute("SELECT tiles FROM almanac.moment WHERE tiles IS NOT NULL") for a in t}
    before, two = album(), [a for a, in c.execute("SELECT asset_id FROM almanac.trip_asset WHERE trip_id=%s ORDER BY position LIMIT 2", (trip,))]
    states = [pipe.db.states(pipe.settings.date_floor)[world.a]]

    def again():
        states.append(pipe.db.states(pipe.settings.date_floor)[world.a])
        pipe._libraries.clear()
        pipe.build(world.group(), 10)
    c.execute("UPDATE public.asset_file SET path='/up/gone.jpg', \"updateId\"=immich_uuid_v7() WHERE type='preview' AND \"assetId\" = ANY(%s)", (two,))
    again()
    assert album() == before - set(two) and not on_sheets() & set(two)
    assert {w for w, in c.execute("SELECT left_out FROM almanac.moment_asset WHERE asset_id = ANY(%s)", (two,))} == {"no file"}
    c.execute("UPDATE public.asset_file SET path='/up/small.jpg', \"updateId\"=immich_uuid_v7() WHERE type='preview' AND \"assetId\" = ANY(%s)", (two,))
    again()
    assert c.execute("SELECT trip_id FROM almanac.caption_text JOIN almanac.caption ON id = caption_id").fetchall() == [(trip,)]
    assert album() == before and len(set(states)) == 3  # and the runner sees by itself that something has changed


def test_a_folder_that_is_not_there_takes_nothing_out(world):
    world.pipe.build(world.group(), 10)
    kept = world.conn.execute("SELECT count(*) FROM almanac.moment_asset WHERE left_out IS NULL").fetchone()
    world.pipe._libraries.clear()
    (world.folder / "small.jpg").rename(world.folder / "away.jpg")
    with pytest.raises(OSError, match="folder"):
        world.pipe.build(world.group(), 10)
    assert world.conn.execute("SELECT count(*) FROM almanac.moment_asset WHERE left_out IS NULL").fetchone() == kept


def test_a_photo_locked_in_immich_takes_its_set_out_of_reach(world, dsn):
    world.consent(world.a)
    pipe = world.pipe
    pipe.build(world.group(), 10)
    site = Site(pipe, world.a)
    first, second, *rest = site.sets()
    lock = lambda m: world.conn.execute("UPDATE public.asset SET visibility='locked' WHERE id = (SELECT asset_id FROM almanac.moment_asset "
                                        "WHERE moment_id=%s LIMIT 1)", (m,))
    lock(first["id"])  # before the go-ahead: not offered, and not accepted either
    assert first["id"] not in {s["id"] for s in site.sets()}
    assert site.post("look", {"to": ["p"], "allow": {s["id"]: s["sha"] for s in (first, second, *rest)}, "refuse": []})["queued"] == 1 + len(rest)
    lock(second["id"])  # after it, while the job still waits
    site._recalled = -1000.0
    site.progress()
    assert len(work(world, dsn).images) == 2 * len(rest)


def test_a_go_ahead_ends_with_sharing_and_waits_for_a_fresh_check(world, dsn):
    world.consent(world.a, world.b)
    pipe = world.pipe
    pipe.build(world.group(), 10)
    site = Site(pipe, world.a)
    sets = site.sets()
    mine = [s for s in sets if s["owner"] == str(world.a)]
    assert site.post("look", {"to": ["p"], "allow": {s["id"]: s["sha"] for s in sets}, "refuse": []})["queued"] == len(sets) > len(mine) > 1
    world.conn.execute("UPDATE almanac.moment SET checked_at = now() - interval '1 hour'")
    assert not work(world, dsn).images  # nobody has checked lately
    world.conn.execute('DELETE FROM public.partner WHERE "sharedById"=%s', (world.b,))
    fresh = Site(pipe, world.a)
    fresh._recalled = -1000.0
    fresh.progress()
    world.conn.execute("UPDATE almanac.job SET run_after=now()")
    assert len(work(world, dsn).images) == 2 * len(mine)  # the partner's sets were withdrawn


def test_withdrawing_never_undoes_a_refusal(world):
    world.consent(world.a)
    pipe = world.pipe
    pipe.build(world.group(), 10)
    site = Site(pipe, world.a)
    one = site.sets()[0]
    site.post("look", {"to": ["p"], "allow": {one["id"]: one["sha"]}, "refuse": []})
    real = pipe.viewable
    pipe.viewable = lambda *a: (site.pipe.look({world.a}, {}, [one["id"]]), set())[1]  # refused while the check runs
    pipe.recall(world.a, {world.a})
    pipe.viewable = real
    assert world.conn.execute("SELECT upload FROM almanac.moment WHERE id=%s", (one["id"],)).fetchone()[0] == "refused"


def rebuilt(world):
    fresh = Pipeline(world.settings, world.pipe.db, world.conn, world.pipe.index)
    fresh.tagger = world.pipe.tagger
    fresh.build(world.group(), 10)
    return fresh


def test_screenshots_and_documents_are_never_memories_unless_a_person_says_so(world, dsn):
    world.consent(world.a)
    paper = world.photo(world.a, 31, FAR, "Faraway", "Beyond", minutes=3)
    world.conn.execute("""INSERT INTO public.asset_ocr ("assetId", x1, y1, x2, y2, x3, y3, x4, y4, "boxScore", "textScore", text)
        VALUES (%s,0,0,1,0,1,1,0,1,1,1,%s)""", (paper, "Total due " * 20))
    shot = world.photo(world.a, 45, HOME, "Hometown", "Home")  # alone, so the set is nothing but a screenshot
    world.conn.execute("""UPDATE public.asset SET "originalFileName"='Screenshot_1.png' WHERE id=%s""", (shot,))
    pipe = rebuilt(world)
    out = dict(world.conn.execute("SELECT asset_id, left_out FROM almanac.moment_asset WHERE left_out IS NOT NULL").fetchall())
    assert out == {paper: "document", shot: "screenshot"}
    in_trip = lambda: {r[0] for r in world.conn.execute("SELECT asset_id FROM almanac.trip_asset")}
    assert paper not in in_trip()
    site = Site(pipe, world.a)
    got = site.post("held", {"pile": "Screenshots and documents"})
    assert got["piles"] == {"Screenshots and documents": 1} and got["photos"][0]["id"] == str(paper)  # trip days only
    assert site.post("review", {"fine": [str(paper)], "keep": []}) == {"done": 1}
    rebuilt(world)
    assert paper in in_trip()


def test_answers_follow_their_photos_to_a_moment_with_a_new_id(world):
    world.pipe.build(world.group(), 10)
    old, first = world.conn.execute("SELECT m.id, a.asset_id FROM almanac.moment m JOIN almanac.moment_asset a ON a.moment_id = m.id "
                                    "WHERE m.owner_id=%s AND a.position=0 ORDER BY m.starts_at DESC LIMIT 1", (world.a,)).fetchone()
    world.conn.execute("INSERT INTO almanac.answer (moment_id, source, answer) VALUES (%s,'person','{\"activity\": [\"trail/camping\"]}')", (old,))
    world.photo(world.a, 32, FAR, "Faraway", "Beyond", minutes=-5)  # an earlier photo arrives
    rebuilt(world)
    new, = world.conn.execute("SELECT moment_id FROM almanac.answer").fetchone()
    assert new != old and world.conn.execute("SELECT count(*) FROM almanac.moment WHERE id=%s", (new,)).fetchone()[0] == 1


def test_a_camera_photo_is_no_screenshot_and_no_text_means_no_document():
    from almanac.tagger import PAPERS, SCENES, SCREENS, Tagger
    t = Tagger(None, None)
    t.text = lambda phrases: np.eye(len(phrases), dtype=np.float32)
    like = np.eye(len(SCREENS) + len(PAPERS) + len(SCENES), dtype=np.float32)
    vecs = like[[0, 0, 0, len(SCREENS), len(SCREENS), -1]]
    kinds, _ = t.not_a_memory(vecs, np.array([50, 50, 0, 500, 30, 500]), np.array([False, True, False, True, True, True]))
    assert kinds == ["screenshot", None, None, "document", None, None]


def test_photos_of_screens_and_film_are_no_memories(world):
    from almanac.tagger import NOT_SHOWING, SHOWING, Tagger
    t = Tagger(None, None)
    t.text = lambda phrases: np.eye(len(phrases), dtype=np.float32)
    n = len(t.text([*SHOWING, *NOT_SHOWING])) + 100
    t.text = lambda phrases: np.eye(len(phrases), n, dtype=np.float32)
    a, b = np.eye(n, dtype=np.float32)[[0, len(SHOWING)]]
    half = a * 0.5 + b * 0.507  # about one third
    found, sure = t.showing(np.stack([a, b, half, half, 0 * a]), np.array([0.0, 10, 200, 900, 20]))
    assert found.tolist() == [True, False, True, False, False] and 0.3 < sure[2] < 0.5 and sure[4] == 0

    world.consent(world.a)
    pipe, group = world.pipe, world.group()
    pipe.build(group, 10)
    before = {r[0] for r in world.conn.execute("SELECT id FROM almanac.moment")}
    one = UUID(pipe.library(world.a).rows["id"][-1])
    pipe._libraries.clear()
    pipe.tagger.showing = lambda vecs, when: (np.arange(len(vecs)) == len(vecs) - 1, np.ones(len(vecs)))
    pipe.build(group, 10)
    assert world.conn.execute("SELECT left_out, why FROM almanac.moment_asset WHERE asset_id=%s", (one,)).fetchone() == ("document", "A photo of a screen or of film")
    assert not world.conn.execute("SELECT 1 FROM almanac.trip_asset WHERE asset_id=%s", (one,)).fetchone()
    assert before == {r[0] for r in world.conn.execute("SELECT id FROM almanac.moment")}
    site = Site(pipe, world.a)
    assert str(one) in str(site.post("held", {"pile": "Screenshots and documents"})["photos"])
    site.post("review", {"fine": [str(one)], "keep": []})  # whoever wants it, has the last word
    pipe._libraries.clear()
    pipe.build(group, 10)
    assert world.conn.execute("SELECT left_out FROM almanac.moment_asset WHERE asset_id=%s", (one,)).fetchone() == (None,)


def test_who_lives_here_is_asked_and_the_answer_is_used_at_once(world):
    world.conn.execute("UPDATE public.\"user\" SET name = CASE id WHEN %s THEN 'Ada' WHEN %s THEN 'Bo' ELSE 'Cy' END", (world.a, world.b))
    pipe = world.pipe
    pipe.build(world.group(), 0)
    site = Site(pipe, world.a)
    q, = site.health(again=True)["lives"]  # the partner both ways, not the one who only receives
    assert q["name"] == "Bo" and q["ids"] == [str(world.b)] and q["partner"]
    world.conn.execute("UPDATE almanac.trip SET facts = jsonb_set(facts, '{people}', '[\"Bo\", \"Dee\"]')")
    assert site.trips()[0]["people"] == ["Bo", "Dee"]
    pipe.db.names_of = lambda ids: {i: {"bo"} if i == str(world.b) else set() for i in ids}
    state = site.post("profile", {"household": q["ids"], "apart": [str(world.c)]})
    assert state["profile"]["household"] == q["ids"] and state["profile"]["apart"] == [str(world.c)]
    assert state["profile"]["household"] and site.trips()[0]["people"] == ["Dee"]


def test_relationships_are_kept_per_person_and_survive_an_older_page(world):
    site = Site(world.pipe, world.a)
    b, c = str(world.b), str(world.c)
    said = site.post("profile", {"relations": {b: "  Mother ", c: ""}, "household": [b], "apart": [c]})["profile"]
    assert said["relations"] == {b: "mother"}
    later = site.post("profile", {"hobbies": ["air/paragliding"]})["profile"]  # a page from before these questions existed
    assert later["relations"] == {b: "mother"} and later["apart"] == [c]
    assert Site(world.pipe, world.b).state()["profile"]["relations"] == {}  # what one person says is not shown to another
    with pytest.raises(ValueError):
        site.post("profile", {"relations": {"not an id": "aunt"}})


def test_undoing_an_approval_lets_the_trip_be_corrected_or_dropped(world):
    pipe = world.pipe
    pipe.build(world.group(), 0)
    site = Site(pipe, world.a)
    trip, = site.trips()
    words = {"id": trip["id"], "title": trip["title"], "description": trip["description"]}
    assert site.post("trip", {**words, "action": "approve"})["trip"]["typed"]  # frozen while the album is made
    assert not site.post("trip", {"id": trip["id"], "action": "reopen"})["trip"]["typed"]
    world.conn.execute("UPDATE public.asset_exif SET latitude=%s, longitude=%s", HOME)  # it was no trip after all
    rebuilt(world)
    assert site.trips() == []


def test_undoing_an_approval_keeps_words_a_person_wrote(world):
    pipe = world.pipe
    pipe.build(world.group(), 0)
    site = Site(pipe, world.a)
    tid = site.trips()[0]["id"]
    site.post("trip", {"id": tid, "action": "approve", "title": "Our lake", "description": ""})
    assert site.post("trip", {"id": tid, "action": "reopen"})["trip"]["title"] == "Our lake"


def test_a_home_is_hidden_from_models_also_when_received_pictures_show_it_is_one(world):
    cabin = (47.0, -100.0)
    for d in range(40, 40 + OFTEN - 1):
        world.photo(world.a, d, cabin, "Woods", "Beyond")
    for n in range(5):
        world.photo(world.a, 41, cabin, "Woods", "Beyond", minutes=n + 1)
    sent = world.photo(world.a, 80, cabin, "Woods", "Beyond")  # by itself it says nothing about where this person was
    world.photo(world.a, 80, HOME, "Hometown", "Home", minutes=300)
    world.conn.execute("""UPDATE public.asset_exif SET model='Phone' """)
    world.conn.execute("""UPDATE public.asset SET "originalFileName"='IMG-1-WA0001.jpg' WHERE id=%s""", (sent,))
    fresh = rebuilt(world)
    assert (fresh.library(world.a).guest == origin.ELSEWHERE).sum() == 1
    spots = [c for c, in world.conn.execute("SELECT context FROM almanac.moment WHERE owner_id=%s AND context->'towns' ? 'Woods, X'", (world.a,))]
    assert spots and all(c["spot"] is None and c["places"] == [] for c in spots)


def test_a_trip_belongs_to_who_was_on_it(world):
    alone = [world.photo(world.b, d, (50.0, -100.0), "Lonely", "North", minutes=n) for d in (40, 41, 42) for n in range(5)]
    for d in (40, 41, 42):
        world.photo(world.a, d, HOME, "Hometown", "Home")
    for who in (world.a, world.b):
        for g in world.pipe.groups_of(who):
            world.pipe.build(g, 10)
    a, b = (Site(world.pipe, who) for who in (world.a, world.b))
    mine, both = b.trips()
    assert mine["title"].startswith("Lonely") and mine["members"] == [str(world.b)] and mine["photos"] == len(alone)
    assert both["source"] == "partners"
    # The partner sees it too, because they share both ways. The album they ask for is made in their own account.
    assert [t["id"] for t in a.trips()] == [mine["id"], both["id"]] and world.pictures(a, mine["id"])
    a.post("trip", {"id": mine["id"], "action": "approve", "title": "T", "description": ""})
    assert world.conn.execute("SELECT members, approved_by FROM almanac.trip WHERE id=%s", (mine["id"],)).fetchone() == ([world.b], world.a)
    b.post("trip", {"id": mine["id"], "action": "reopen"})
    world.conn.execute('UPDATE public.asset SET visibility=\'locked\' WHERE id=%s', (alone[0],))
    assert [t["id"] for t in Site(world.pipe, world.a).trips()] == [both["id"]]  # not every photo of it is theirs to see
    world.conn.execute('DELETE FROM public.partner WHERE "sharedById"=%s', (world.b,))
    assert mine["id"] not in [t["id"] for t in Site(world.pipe, world.a).trips()]


def test_the_album_is_made_with_the_key_of_whoever_said_yes(world, monkeypatch):
    group = world.group()
    world.pipe.settings = replace(world.pipe.settings, album_owner="asked")
    world.pipe.build(group, 0)
    trip, = world.pipe.trips(group.members, "partners")
    used = []
    monkeypatch.setattr(worker, "ImmichAPI", lambda url, key: key)
    monkeypatch.setattr(worker.albums, "make", lambda conn, api, tid, guest=None: used.append(api))
    monkeypatch.setattr(worker.albums, "take_back", lambda conn, api, tid, guest=None: used.append(api))
    monkeypatch.setenv("IMMICH_API_KEYS", json.dumps({str(world.a): "of-a", str(world.b): "of-b"}))
    for who, key in ((world.a, "of-a"), (world.b, "of-b")):
        world.pipe.decide(trip["id"], group.members, "approve", "T", "", by=who)
        worker.do_publish(world.conn, world.settings, {"trip": trip["id"]})
        assert used.pop() == key
        world.pipe.decide(trip["id"], group.members, "reopen")
    world.conn.execute("INSERT INTO almanac.change (run_id, owner_id, op, target, status) SELECT id, %s, 'create_album', %s, 'applied' FROM almanac.run LIMIT 1",
                       (world.a, json.dumps({"trip": trip["id"]}))) if world.conn.execute("SELECT 1 FROM almanac.run").fetchone() else None
    monkeypatch.setenv("IMMICH_API_KEYS", "not json, but maybe a key")
    with pytest.raises(RuntimeError, match="^IMMICH_API_KEYS is not JSON$"):
        worker.do_publish(world.conn, world.settings, {"trip": trip["id"]})


def test_a_smaller_pool_of_the_same_trip_is_shown_inside_the_larger_one(world):
    t = lambda i, first, last, status="proposed", parent=None: {"id": i, "first": first, "last": last, "status": status, "parent": parent}
    for i, n in (("big", 8), ("small", 4), ("other", 3)):
        world.conn.execute("INSERT INTO almanac.trip (id, members, source, first_day, last_day, facts) VALUES (%s,%s,'own','2026-01-01','2026-01-09','{}')", (i, [world.a]))
    ids = [world.photo(world.a, 50, FAR, "F", "B", minutes=n) for n in range(12)]
    for i, photos in (("big", ids[:8]), ("small", ids[5:9]), ("other", ids[9:])):
        world.conn.execute("INSERT INTO almanac.trip_asset SELECT %s, a, n FROM unnest(%s::uuid[]) WITH ORDINALITY x(a, n)", (i, photos))
    big, small, other = t("big", "2026-01-01", "2026-01-09"), t("small", "2026-01-02", "2026-01-03"), t("other", "2026-01-02", "2026-01-03")
    assert world.pipe.repeats([big, small, other]) == {"small": "big"}
    assert world.pipe.repeats([{**big, "status": "refused"}, small]) == {} and world.pipe.repeats([big, {**small, "status": "approved"}]) == {}
    assert world.pipe.repeats([big, {**small, "last": "2026-01-10"}]) == {}


def test_a_journey_has_parts_that_are_decided_one_by_one(world):
    city, hills = (48.0, 10.0), (51.0, 10.0)
    for first, last, spot, town in ((40, 42, city, "City"), (43, 46, hills, "Hills"), (47, 49, city, "City")):
        for d in range(first, last + 1):
            for who in (world.a, world.b):
                for n in range(4):
                    world.photo(who, d, spot, town, town + " State", minutes=n * 9)
    group = world.group()
    world.pipe.build(group, 10)
    T = Site(world.pipe, world.a).trips()
    journey, = (t for t in T if t["kind"] == "journey")
    parts = sorted((t for t in T if t["parent"] == journey["id"]), key=lambda t: t["first"])
    assert [t["title"].split(",")[0] for t in parts] == ["City", "Hills", "City"] and {t["kind"] for t in parts} == {"chapter"}
    hills = parts[1]
    assert world.pipe.decide(hills["id"], group.members, "approve", "In the hills", "")
    rebuilt(world)
    again = {t["id"]: t for t in Site(world.pipe, world.a).trips()}
    assert again[hills["id"]]["title"] == "In the hills" and again[hills["id"]]["parent"] == journey["id"]
    assert len([t for t in again.values() if t["parent"] == journey["id"]]) == 3 and again[journey["id"]]["status"] == "proposed"


def test_a_go_ahead_ends_when_the_moment_is_in_no_trip_any_more(world):
    pipe, group = world.pipe, world.group()
    world.consent(world.a, world.b)
    pipe.build(group, 10)
    site = Site(pipe, world.a)
    site.post("look", {"to": ["p"], "allow": {s["id"]: s["sha"] for s in site.sets()}, "refuse": []})
    assert pipe.withdraw_unlisted(world.a) == 0
    world.conn.execute("DELETE FROM almanac.trip")
    assert pipe.withdraw_unlisted(world.a) > 0
    assert not world.conn.execute("SELECT 1 FROM almanac.moment WHERE upload='allowed'").fetchone()


def test_who_lived_here_depends_on_the_date():
    x, y = str(uuid.uuid4()), str(uuid.uuid4())
    p = profile.Profile(household=[x, y], periods={x: ["2024-07", None]})
    assert profile.lived_with(p, "2024-06") == {y} and profile.lived_with(p, "2024-07") == {x, y}
    for bad in (["2024-13", None], ["2024-07", "2024-01"], ["soon", None]):
        with pytest.raises(ValueError):
            profile._months(bad)


def test_two_partners_who_do_not_share_with_each_other_stay_apart(world):
    world.conn.execute('INSERT INTO public.partner ("sharedById","sharedWithId","inTimeline") VALUES (%s,%s,true)', (world.c, world.a))
    for d in range(30):
        world.photo(world.c, d, HOME, "Hometown", "Home")
    for d in (50, 51, 52):  # a and c, without b
        for who in (world.a, world.c):
            for n in range(5):
                world.photo(who, d, (50.0, -100.0), "Lonely", "North", minutes=n * 3 + (who == world.c))
    pairs = [g for g in world.pipe.groups_of(world.a) if g.source == "partners"]
    assert {frozenset(g.members) for g in pairs} == {frozenset((world.a, world.b)), frozenset((world.a, world.c))}
    for who in (world.a, world.b, world.c):
        for g in world.pipe.groups_of(who):
            world.pipe.build(g, 10)
    seen = {who: {(t["title"].split(",")[0], frozenset(t["by"])) for t in Site(world.pipe, who).trips()} for who in (world.a, world.b, world.c)}
    a, b, c = map(str, (world.a, world.b, world.c))
    assert seen[world.b] == {("Faraway", frozenset((a, b)))} and seen[world.c] == {("Lonely", frozenset((a, c)))}
    assert seen[world.a] == seen[world.b] | seen[world.c]
    # Nor do one partner's own tags reach the other, through a request or an answer given before.
    own = {"own_x": {"name": "Secret club", "activities": {"meet": "secret meeting"}}}
    profile.save(world.conn, world.b, profile.Profile(consent=True, own=own))
    assert world.pipe.word_givers(world.a) == {world.a}
    assert "own_x" not in worker.own_names(world.conn, world.settings, world.a)
    for m, in world.conn.execute("SELECT DISTINCT moment_id FROM almanac.trip_moment").fetchall():
        for model in "xy":
            world.conn.execute("INSERT INTO almanac.answer (moment_id, photos, source, answer) SELECT %s, array_agg(asset_id), %s, %s FROM almanac.moment_asset WHERE moment_id=%s AND left_out IS NULL",
                               (m, model, Jsonb({"activity": ["own_x/meet", "trail/camping"], "scene": [], "subject": [], "light": []}), m))
    shown = {who: Site(world.pipe, who).trips()[0] for who in (world.b, world.c)}
    assert "secret meeting" in str(shown[world.b]) and "camping" in str(shown[world.c]).lower()
    assert "secret" not in str(shown[world.c]) and "own_x" not in str(shown[world.c])


def test_a_partners_own_trip_shows_nothing_only_its_owner_has_and_is_closed_when_a_photo_is(world, monkeypatch):
    alone = [world.photo(world.b, d, (50.0, -100.0), "Lonely", "North", minutes=n) for d in (40, 41, 42) for n in range(5)]
    for g in world.pipe.groups_of(world.b):
        world.pipe.build(g, 0)
    a, b = Site(world.pipe, world.a), Site(world.pipe, world.b)
    mine = b.trips()[0]
    secret = {"people": ["Zelda Q"], "maybe": ["Yorick"], "titled": ["Private album"], "album": {"name": "Private album", "share": 0.9}}
    world.conn.execute("UPDATE almanac.trip SET facts = facts || %s WHERE id=%s", (Jsonb(secret), mine["id"]))
    assert "Zelda" in json.dumps(b.trips()) and "Private album" in json.dumps(b.trips())
    b.post("trip", {"id": mine["id"], "action": "save", "title": "Dear diary", "description": "x"})
    text = json.dumps(a.trips())
    assert mine["id"] in text and not any(x in text for x in ("Zelda", "Yorick", "Private album", "diary"))
    ask = lambda action: a.post("trip", {"id": mine["id"], "action": action, "title": "Up north", "description": ""})["trip"]
    for action in ("save", "refuse", "reopen", "approve"):  # the owner has begun: nothing of theirs is written over
        with pytest.raises(ValueError):
            ask(action)
    world.conn.execute("UPDATE almanac.trip SET title=NULL, description=NULL, typed=false, typed_by=NULL WHERE id=%s", (mine["id"],))
    said = ask("approve")
    assert said["title"] == "Up north" and said["status"] == "approved" and "Zelda" not in json.dumps(said)
    monkeypatch.setenv("IMMICH_API_KEYS", json.dumps({str(world.b): "of-b"}))
    with pytest.raises(worker.NotReady, match="whoever asked"):  # the owner's key is not used for somebody else's album
        worker.do_publish(world.conn, world.settings, {"trip": mine["id"]})
    assert ask("reopen")["status"] == "proposed"
    # A yes that ended leaves nothing behind that opens the trip again, and hiding one photo closes it without taking it from its owner.
    with pytest.raises(ValueError):
        ask("reopen")
    ask("approve")
    n = world.conn.execute("SELECT count(*) FROM almanac.trip_asset WHERE trip_id=%s", (mine["id"],)).fetchone()[0]
    world.conn.execute("UPDATE public.asset SET visibility='archive' WHERE id=%s", (alone[1],))
    world.conn.execute("UPDATE almanac.trip SET checked_at=NULL WHERE id=%s", (mine["id"],))
    world.pipe.recheck(world.a)
    assert world.conn.execute("SELECT status, approved_by, (SELECT count(*) FROM almanac.trip_asset WHERE trip_id=id) FROM almanac.trip WHERE id=%s",
                              (mine["id"],)).fetchone() == ("proposed", None, n)
    assert mine["id"] not in [t["id"] for t in a.trips()]
    world.conn.execute("DELETE FROM almanac.trip_asset WHERE trip_id=%s AND asset_id=%s", (mine["id"], alone[1]))
    assert not world.pipe.open_to(world.a, mine["id"])  # left out of the album since, but its moment still tells of it
    world.conn.execute("UPDATE public.asset SET visibility='timeline' WHERE id=%s", (alone[1],))
    assert world.pipe.open_to(world.a, mine["id"])
    world.conn.execute("DELETE FROM almanac.trip_asset WHERE trip_id=%s", (mine["id"],))
    assert not world.pipe.open_to(world.a, mine["id"])
    world.conn.execute("INSERT INTO almanac.trip_asset SELECT %s, a, n FROM unnest(%s::uuid[]) WITH ORDINALITY x(a, n)", (mine["id"], alone))
    world.conn.execute("UPDATE public.asset SET visibility='locked' WHERE id=%s", (alone[0],))
    for action in ("approve", "refuse", "save"):
        with pytest.raises(ValueError):
            a.post("trip", {"id": mine["id"], "action": action, "title": "T", "description": ""})
    assert b.trips()[0]["status"] == "proposed"


def test_a_second_sort_writes_only_what_is_different(world):
    rows = lambda: dict(world.conn.execute("SELECT asset_id, xmin::text FROM almanac.moment_asset").fetchall())
    group = world.group()
    world.pipe.build(group, 0)
    first = rows()
    world.pipe._libraries.clear()
    world.pipe.build(group, 0)
    assert first and rows() == first
    a = next(iter(first))
    world.conn.execute("UPDATE almanac.moment_asset SET left_out='document' WHERE asset_id=%s", (a,))
    changed = rows()
    world.pipe._libraries.clear()
    world.pipe.build(group, 0)
    now = rows()
    assert now[a] != changed[a] and {k: v for k, v in now.items() if k != a} == {k: v for k, v in changed.items() if k != a}


def test_sheets_that_are_gone_or_wrong_are_drawn_again_by_themselves(world):  # noqa: F811
    c, pipe = world.conn, world.pipe
    world.consent(world.a, world.b)
    pipe.build(world.group(), 20)
    trip, = c.execute("SELECT id FROM almanac.trip LIMIT 1").fetchone()
    rows = c.execute("SELECT id, sheet_sha FROM almanac.moment WHERE sheet_sha IS NOT NULL AND cardinality(tiles) > 0 ORDER BY id LIMIT 4").fetchall()
    ids = [m for m, _ in rows]
    c.execute("UPDATE almanac.moment SET upload='allowed', allowed_sha=sheet_sha, looked_by=NULL WHERE id = ANY(%s)", (ids,))
    look = lambda m: c.execute("SELECT upload, sheet_sha, allowed_sha FROM almanac.moment WHERE id=%s", (m,)).fetchone()
    assert len(ids) == 4 and pipe.mend() == 0
    # Gone, and overwritten: the same picture comes out, so nothing else changes.
    next(pipe.sheets.glob(f"{ids[0]}-*")).unlink()
    next(pipe.sheets.glob(f"{ids[1]}-*")).write_bytes(b"swapped")
    assert pipe.mend() == 2 and pipe.mend() == 0
    assert [look(m) for m in ids[:2]] == [("allowed", sha, sha) for _, sha in rows[:2]]
    # Another picture comes out than was allowed.
    c.execute("UPDATE almanac.moment SET sheet_sha='old', allowed_sha='old' WHERE id = ANY(%s)", (ids[2:],))
    c.execute("UPDATE almanac.moment SET looked_by=%s WHERE id=%s", (world.a, ids[3]))
    for n, m in enumerate(ids[2:]):
        c.execute("INSERT INTO almanac.caption (id, trip_id, part_id, kind, position, moments, photos, owners, builds_on, card, people, sha, sheets, stopped) "
                  "VALUES (%s,%s,%s,'occasion',%s,%s,'{}','{}','{}','{}','{}','old',jsonb_build_object(%s::text,'old'),'redrawn')", (f"{n:016x}", trip, trip, n, [m], m))
    c.execute("UPDATE almanac.trip SET wrote_at=now()")
    assert pipe.mend() == 2
    assert look(ids[2]) == ("allowed", rows[2][1], rows[2][1]), "nobody looked at the sheet: the go-ahead was for the photos"
    assert look(ids[3]) == ("waiting", rows[3][1], None), "whoever looked is asked again"
    said = c.execute("SELECT sha, sheets FROM almanac.caption ORDER BY position").fetchall()
    assert said[0] == (rows[2][1], {ids[2]: rows[2][1]}) and said[1][0] == "old", "a text goes with the sheet whose go-ahead stays"
    assert c.execute("SELECT wrote_at < now() - interval '23 hours' FROM almanac.trip WHERE id=%s", (trip,)).fetchone()[0], "what was missing is written with the next run"
    # One of its photos is held back since: what is drawn now is another set, so nobody has said yes to it.
    c.execute("UPDATE almanac.moment SET sheet_sha='old', allowed_sha='old' WHERE id=%s", (ids[0],))
    c.execute("UPDATE almanac.moment_asset SET left_out='maybe private' WHERE moment_id=%s AND asset_id = (SELECT tiles[1] FROM almanac.moment WHERE id=%s)", (ids[0], ids[0]))
    assert pipe.mend() == 1 and look(ids[0])[0] == "waiting" and look(ids[0])[2] is None


def test_another_database_with_the_same_folder_overwrites_nothing(world):  # noqa: F811
    from almanac.sheets import keep, kept
    old = hashlib.sha256(b"allowed").hexdigest()
    (world.pipe.sheets / "0123.jpg").write_bytes(b"allowed")  # from before the hash was in the name
    assert kept(world.pipe.sheets, "0123", old) == b"allowed"
    new = keep(world.pipe.sheets, "0123", b"another")
    (world.pipe.sheets / "0123.jpg").write_bytes(b"another")
    assert kept(world.pipe.sheets, "0123", old) == b"allowed" and kept(world.pipe.sheets, "0123", new) == b"another"
    assert kept(world.pipe.sheets, "0123", "0" * 64) is None and kept(world.pipe.sheets, "0123", None) is None


def test_the_balanced_filter_holds_back_only_what_a_closer_look_does_too(world):  # noqa: F811
    from dataclasses import replace
    world.consent(world.a, world.b)
    pipe, c = world.pipe, world.conn
    few = lambda vecs: (np.arange(len(vecs)) < 3, ["Identity papers", "Breastfeeding", "Breastfeeding", *["Underwear"] * len(vecs)], np.full(len(vecs), 0.9))
    pipe.tagger.private, pipe.tagger.closer = few, lambda vecs: (["Unclear", "Unclear", "Breastfeeding"], np.array([0.1, 0.1, 0.9]), np.array([False, False, True]))
    held = lambda: c.execute("SELECT a.left_out, a.why, count(*) FROM almanac.moment_asset a JOIN almanac.moment m ON m.id = a.moment_id WHERE m.owner_id=%s AND a.left_out IS NOT NULL GROUP BY 1, 2 ORDER BY 1, 2", (world.a,)).fetchall()
    pipe.build(world.group(), 0)
    careful = held()
    assert [x[0] for x in careful] == ["document", "maybe private", "maybe private"], "what is called unclear is held back all the same"
    where = pipe.held_where(world.a, {world.a})
    assert where["trips"] + where["other"] == 2 and where["others"] == 2
    every = pipe.held(world.a, {world.a}, everywhere=True)["piles"]
    assert sum(n for k, n in every.items() if k != "Screenshots and documents") == 2 and sum(pipe.held(world.a, {world.a})["piles"].values()) <= sum(every.values())
    other = pipe.anew()
    other.settings = replace(pipe.settings, private_filter="balanced")
    other.build(world.group(), 0)
    assert [x[0] for x in held()] == ["document", "maybe private"], "papers stay out for good with either"


def test_a_closer_look_names_only_what_it_is_sure_of(world):  # noqa: F811
    from almanac import tagger
    names = [*tagger.PRIVATE, *tagger.ORDINARY, *tagger.EVERYDAY, *tagger.BESIDE]
    assert len(set(names)) == len(names)
    t = tagger.Tagger(None, world.folder)
    t.text = lambda phrases: np.eye(len(phrases), dtype=np.float32) * 0.1
    n, feeding, bath, soldiers = len(names), names.index("a woman breastfeeding"), names.index("a baby or child in the bath"), names.index("soldiers in camouflage uniforms")
    vecs = np.zeros((5, n), np.float32)
    vecs[0, feeding] = vecs[1, soldiers] = 1
    vecs[2, [feeding, soldiers]] = .7, .75
    vecs[3, [bath, soldiers]] = .5, .75
    called, score, still = t.closer(vecs)
    assert called[0] == "Breastfeeding" and called[1] == called[2] == called[3] == "Unclear" and called[4] == "Not checked yet"
    assert score[1] < .05 and still.tolist() == [True, False, True, True, True], "a small sign of bare skin is enough, and so is a photo nobody could check"


def test_the_versions_of_a_shot_are_found_without_reading_a_library(world):  # noqa: F811
    c = world.conn
    some = [a for a, in c.execute('SELECT id FROM public.asset WHERE "ownerId"=%s AND type=\'IMAGE\' AND visibility=\'timeline\' ORDER BY "localDateTime", id LIMIT 6', (world.a,))]
    for a, name in zip(some, ("PXL_20260101_101112123.RAW-02.ORIGINAL.dng", "PXL_20260101_101112123.RAW-01.COVER.jpg", "IMG_0001.DNG", "img_0001~2.jpg", "IMG_0002.dng", "IMG_0003.jpg")):
        c.execute('UPDATE public.asset SET "originalFileName"=%s WHERE id=%s', (name, a))
    c.execute('UPDATE public.asset SET "localDateTime" = (SELECT "localDateTime" FROM public.asset WHERE id=%s) WHERE id=%s', (some[2], some[3]))
    pipe = world.pipe.anew()
    whole = {frozenset(s) for s in pipe.library(world.a, vectors=False).shots()}
    since = pipe.settings.date_floor
    assert len(whole) == 2 and {frozenset(s) for s in pipe.db.versions([world.a], some, since)} == whole
    assert {frozenset(s) for s in pipe.db.versions([world.a], some[1:2], since)} == {frozenset(map(str, some[:2]))} and not pipe.db.versions([world.b], some, since)
