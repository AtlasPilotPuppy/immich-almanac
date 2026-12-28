import threading
from uuid import uuid4

import httpx
import numpy as np
import pytest
from test_pipeline import FAR, World, world  # noqa: F401

from almanac import profile, watch, worker
from almanac.jobs import Queue
from almanac.publish import stacks
from almanac.similarity import raw
from almanac.web import Site


def test_one_shot_saved_twice_is_found_and_a_number_used_again_is_not():
    files = ["PXL_20260101_101112123.RAW-02.ORIGINAL.dng", "PXL_20260101_101112123.RAW-01.COVER.jpg", "IMG_0001.DNG", "IMG_0001.HEIC", "IMG_0001.HEIC",
             "IMG_0001~2.HEIC", "DSC1.ARW", "B.jpg"]
    when = [7200, 0, 50, 51, 9000, 50, 60, 60]  # a time stamp in the name is enough, a camera number is not
    assert raw.shots(list("abcdefgh"), files, when, [0] * 8) == [["b", "a"], ["f", "d", "c"]]
    assert raw.shots(list("abcdefgh"), files, when, [0, 0, 0, 1, 0, 0, 0, 0])[1] == ["d", "f", "c"]


def test_held_back_in_one_version_is_held_back_in_both():
    shots = [["jpg", "raw"], ["b", "c"]]
    assert raw.held(shots, {"raw": "maybe private"}, set()) == {"jpg", "raw"} == raw.held(shots, {"jpg": "maybe private"}, set())
    assert raw.held(shots, {"raw": "maybe private"}, {"jpg"}) == set()             # a person has looked at this shot
    assert raw.held(shots, {"raw": "kept private"}, {"jpg"}) == {"jpg", "raw"}     # and said no, which wins


def test_neither_version_is_shown_when_only_the_raw_was_held(world):  # noqa: F811
    dng, jpg = pair(world, 31, 90, "PXL_20230601_101112123")
    group = world.group()
    in_album = lambda: {a for a, in world.conn.execute("SELECT asset_id FROM almanac.trip_asset")} & {dng, jpg}
    left = lambda a: world.conn.execute("SELECT left_out FROM almanac.moment_asset WHERE asset_id=%s", (a,)).fetchone()[0]
    world.pipe.build(group, 0)
    assert in_album() == {jpg}
    world.conn.execute("INSERT INTO almanac.quality_task (id, user_id, position, photos, guess) VALUES ('t', %s, 0, %s, '{}')", (world.a, [jpg]))
    site = Site(world.pipe, world.a)
    assert site.picture(f"quality/{jpg}.jpg")
    world.conn.execute("INSERT INTO almanac.held_asset VALUES (%s,%s,'Wound or medical')", (dng, world.a))
    world.pipe._libraries.clear()
    world.pipe.build(group, 0)
    assert not in_album() and left(jpg) == left(dng) == "maybe private"            # nor on a contact sheet
    assert site.picture(f"quality/{jpg}.jpg") is None and not site.quality()["tasks"]
    world.pipe.review({world.a}, [str(jpg), str(dng)], [])                          # a person says it is fine
    world.pipe._libraries.clear()
    world.pipe.build(group, 0)
    assert in_album() == {jpg} and site.picture(f"quality/{jpg}.jpg")
    world.conn.execute("UPDATE almanac.moment_asset SET left_out='maybe private' WHERE asset_id=%s", (dng,))
    world.pipe.review({world.a}, [], [str(dng)])                                    # and then that it is not
    assert not in_album() and site.picture(f"quality/{jpg}.jpg") is None


def test_a_no_to_one_version_ends_what_was_allowed_with_the_other(world):  # noqa: F811
    dng, jpg = pair(world, 31, 90, "PXL_20230601_101112123")
    world.consent(world.a)
    group, one = world.group(), lambda q, *x: world.conn.execute(q, x).fetchone()
    world.pipe.build(group, 10)
    moment = one("SELECT moment_id FROM almanac.moment_asset WHERE asset_id=%s", jpg)[0]
    site = Site(world.pipe, world.a)
    # Only the RAW is suspected later on, after a person looked at the set and allowed it ...
    world.conn.execute("UPDATE almanac.moment SET upload='allowed', sheet_sha='x', allowed_sha='x' WHERE id=%s", (moment,))
    world.conn.execute("UPDATE almanac.moment_asset SET left_out='maybe private' WHERE asset_id=%s", (dng,))
    world.conn.execute("UPDATE almanac.trip SET cover=%s", ([jpg],))
    trip = one("SELECT id FROM almanac.trip")[0]
    assert not world.pictures(site, trip)                                           # the cover shows it: closed at once
    world.conn.execute("UPDATE almanac.moment_asset SET left_out=NULL WHERE asset_id=%s", (dng,))
    assert world.pictures(site, trip) == {jpg}
    # ... until they say no to the RAW.
    world.pipe.review({world.a}, [], [str(dng)])
    assert one("SELECT sheet_sha, allowed_sha, upload FROM almanac.moment WHERE id=%s", moment) == (None, None, "waiting")
    assert {r[0] for r in world.conn.execute("SELECT left_out FROM almanac.moment_asset WHERE asset_id = ANY(%s)", ([dng, jpg],))} == {"kept private"}
    assert one("SELECT count(*) FROM almanac.trip_asset WHERE asset_id = ANY(%s)", [dng, jpg])[0] == 0
    assert one("SELECT cover FROM almanac.trip WHERE id=%s", trip) == ([],) and not world.pictures(site, trip)
    # A later "fine" for the JPEG that comes with it does not win, nor does a set allowed before.
    world.pipe.review({world.a}, [str(jpg)], [])
    world.conn.execute("DELETE FROM almanac.reviewed_asset WHERE asset_id=%s", (jpg,))
    world.conn.execute("UPDATE almanac.moment_asset SET left_out=NULL WHERE asset_id=%s", (jpg,))
    world.conn.execute("UPDATE almanac.moment SET upload='allowed', sheet_sha='x', allowed_sha='x' WHERE id=%s", (moment,))
    world.pipe._libraries.clear()
    world.pipe.build(group, 0)
    assert one("SELECT left_out FROM almanac.moment_asset WHERE asset_id=%s", jpg)[0] == "kept private"


def test_the_raw_of_a_paper_is_a_paper(world):  # noqa: F811
    dng, jpg = pair(world, 31, 90, "PXL_20230601_101112123")
    lengths = world.pipe.db.text_lengths
    world.pipe.db.text_lengths = lambda *a: {**lengths(*a), str(jpg): 200}
    world.pipe.build(world.group(), 0)
    assert {r[0] for r in world.conn.execute("SELECT left_out FROM almanac.moment_asset WHERE asset_id = ANY(%s)", ([dng, jpg],))} == {"document"}
    assert not {a for a, in world.conn.execute("SELECT asset_id FROM almanac.trip_asset")} & {dng, jpg}


def test_a_few_photos_of_old_prints_are_enough_and_they_carry_nothing(world):  # noqa: F811
    prints = [world.photo(world.a, 31, FAR, "Faraway", "Beyond", minutes=120 + n) for n in range(12)]
    world.pipe.tagger.prints = lambda vecs: np.isin(world.pipe.library(world.a).rows["id"], [str(x) for x in prints]) if len(vecs) == len(world.pipe.library(world.a)) else np.zeros(len(vecs), bool)
    liked = prints[5]
    world.conn.execute('UPDATE public.asset SET "isFavorite"=true WHERE id=%s', (liked,))
    world.pipe._libraries.clear()
    world.pipe.build(world.group(), 0)
    album = {a for a, in world.conn.execute("SELECT asset_id FROM almanac.trip_asset")}
    assert len(album & set(prints)) == 3 and liked in album and len(album) == 28 + 3
    assert not set(world.conn.execute("SELECT cover FROM almanac.trip").fetchone()[0]) & set(prints)
    assert world.conn.execute("SELECT count(*) FROM almanac.moment_asset WHERE print").fetchone()[0] == 12


def test_the_same_picture_tried_again_is_taken_once():
    from almanac.moments import trips
    from almanac.moments.segment import unit
    rows = [(str(n), "me", 1000.0 + t, 1.0, 2.0, "Town", "State", "X", f"{n}.jpg", "Cam", "Cam", str(n), "/p", False, False, liked, 0.0, True, None)
            for n, (t, liked) in enumerate(((0, 0), (170, 10), (180, 0), (900, 0)))]
    shed, other = np.eye(8)[0], np.eye(8)[1]
    p = trips.Photos.of(rows, [(str(n), unit(v)) for n, v in enumerate((shed, shed + 0.05 * other, other, shed))])
    kept = [i for _, i in trips.for_album([("me", i) for i in range(4)], lambda o: p)]
    assert kept == [1, 2, 3]                                        # the marked one of the two, another view, and the same view much later


class Immich:
    """As much of Immich as stacking needs."""

    def __init__(self, owner):
        self.owner, self.photos, self.stacks, self.may, self.fail = str(owner), {}, {}, True, False

    def add(self, i, **more):
        self.photos[i] = {"id": i, "ownerId": self.owner, "isTrashed": False, "visibility": "timeline", "isFavorite": False, "stack": None, **more}

    def version(self):
        return "4.0.0"

    def me(self):
        return self.owner

    def _no(self, code):
        raise httpx.HTTPStatusError("no", request=httpx.Request("GET", "http://immich.test"), response=httpx.Response(code))

    def asset(self, i):
        return self.photos.get(i) or self._no(400)

    def create_stack(self, ids):
        if not self.may:
            self._no(403)
        for old in [s for s, has in self.stacks.items() if has[0] in ids]:  # as Immich does it: a stack goes into the new one whole
            ids = [*ids, *(i for i in self.stacks.pop(old) if i not in ids)]
        s = str(uuid4())
        self.stacks[s] = list(ids)
        for i in ids:
            self.photos[i]["stack"] = {"id": s}
        if self.fail:
            raise httpx.ReadTimeout("cut off")
        return s

    def stack(self, s):
        return {"primaryAssetId": self.stacks[s][0], "assets": [{"id": i} for i in self.stacks[s]]} if s in self.stacks else self._no(400)

    def delete_stack(self, s):
        for i in self.stacks.pop(s):
            self.photos[i]["stack"] = None


def test_stacks_leave_what_a_person_did_alone_and_can_be_taken_back(conn):
    me = uuid4()
    immich = Immich(me)
    for i in "abcdefghij":
        immich.add(i)
    immich.create_stack(["c", "j"])      # a stack of their own
    immich.photos["f"]["isFavorite"] = True                         # would end up behind another photo
    immich.photos["h"]["isTrashed"] = True
    shots = [["a", "b"], ["c", "d"], ["e", "f"], ["g", "h"], ["i", "gone"]]
    assert stacks.make(conn, immich, me, shots) == 1 and sorted(immich.stacks.values()) == [["a", "b"], ["c", "j"]]
    assert stacks.make(conn, immich, me, shots) == 0                # once is enough
    immich.stacks[immich.photos["a"]["stack"]["id"]].append("e")    # the person adds a photo: theirs now
    assert stacks.take_back(conn, immich, me) == 0 and len(immich.stacks) == 2
    with pytest.raises(PermissionError):
        stacks.make(conn, immich, uuid4(), shots)


def test_a_run_that_was_cut_off_is_finished_not_repeated(conn):
    me = uuid4()
    immich = Immich(me)
    immich.add("a"), immich.add("b")
    immich.fail = True
    with pytest.raises(httpx.ReadTimeout):
        stacks.make(conn, immich, me, [["a", "b"]])
    immich.fail = False
    assert stacks.make(conn, immich, me, [["a", "b"]]) == 0 and len(immich.stacks) == 1
    assert stacks.take_back(conn, immich, me) == 1 and not immich.stacks


def pair(world, day, minutes, name):  # noqa: F811
    out = [world.photo(world.a, day, FAR, "Faraway", "Beyond", minutes=minutes) for _ in range(2)]
    for i, end in zip(out, (".RAW-02.ORIGINAL.dng", ".RAW-01.COVER.jpg")):
        world.conn.execute('UPDATE public.asset SET "originalFileName"=%s WHERE id=%s', (name + end, i))
    return out


def test_albums_use_the_finished_picture_and_stacking_is_a_choice(world, monkeypatch):  # noqa: F811
    dng, jpg = pair(world, 31, 90, "PXL_20230601_101112123")
    dng2, jpg2 = pair(world, 31, 95, "PXL_20230601_101612123")
    world.conn.execute("INSERT INTO almanac.held_asset VALUES (%s,%s,'Wound or medical')", (jpg2, world.a))
    group = world.group()
    world.pipe.build(group, 0)
    trip, = world.pipe.trips(group.members, "partners")
    album = {a for a, in world.conn.execute("SELECT asset_id FROM almanac.trip_asset WHERE trip_id=%s", (trip["id"],))}
    assert jpg in album and dng not in album
    assert not album & {dng2, jpg2}  # held back in one form is held back in both
    site, queue = Site(world.pipe, world.a), Queue(world.conn)
    assert site.stacks() == {"shots": 2, "bursts": 0, "frames": 0, "on": False, "with_bursts": False, "made": 0, "working": False, "problem": None} and queue.claim("stack") is None
    immich = Immich(world.a)
    for i in (dng, jpg, dng2, jpg2):
        immich.add(str(i))
    monkeypatch.setattr(worker, "ImmichAPI", lambda url, key: immich)
    assert site.post("stacks", {"on": True})["working"]
    run = lambda: worker.handle(world.conn, world.settings, {}, queue, queue.claim("stack"))
    run()
    assert "no Immich key" in site.stacks()["problem"] and not immich.stacks
    monkeypatch.setenv("IMMICH_API_KEYS", '{"%s": "k"}' % world.a)
    immich.may = False
    world.conn.execute("UPDATE almanac.job SET run_after=now()")
    run()
    assert "may not stack" in site.stacks()["problem"]
    immich.may = True
    world.conn.execute("UPDATE almanac.job SET run_after=now()")
    run()
    assert sorted(immich.stacks.values()) == sorted([[str(jpg), str(dng)], [str(jpg2), str(dng2)]]) and site.stacks()["made"] == 2
    site.post("profile", {"consent": True})  # saving the setup page does not switch it off
    assert profile.load(world.conn, world.a).stacks and not Site(world.pipe, world.b).stacks()["shots"]
    site.post("stacks", {"on": False})
    run()
    assert not immich.stacks and site.stacks()["made"] == 0
    with pytest.raises(ValueError):
        site.post("stacks", {"on": "yes"})


def arrive(world, i, ago="1 minute", read=True):  # noqa: F811
    world.conn.execute("UPDATE public.asset SET \"createdAt\"=now() - %s::interval WHERE id=%s", (ago, i))
    if not read:
        world.conn.execute("DELETE FROM public.asset_file WHERE \"assetId\"=%s AND type='preview'", (i,))


def asked(world):  # noqa: F811
    return [s for p, in world.conn.execute("SELECT payload->'shots' FROM almanac.job WHERE kind='stack' ORDER BY id") for s in p]


def test_a_new_pair_is_stacked_at_once_for_people_who_want_stacks(world):  # noqa: F811
    world.conn.execute("UPDATE public.asset SET \"createdAt\"=now() - interval '3 days'")
    dng, jpg = pair(world, 31, 90, "PXL_20230601_101112123")
    alone, early = pair(world, 31, 95, "PXL_20230601_101612123")
    old = pair(world, 31, 99, "PXL_20230601_102012123")
    look = lambda: watch.pairs(world.conn, world.pipe.db, world.settings)
    for i in (dng, jpg, alone):
        arrive(world, i)
    arrive(world, early, read=False)                    # Immich has not read this one yet
    for i in old:
        arrive(world, i, "2 days")                      # for the next build
    assert look() == 0 and not asked(world)             # nobody asked for stacks
    me = profile.load(world.conn, world.a)
    me.stacks = True
    profile.save(world.conn, world.a, me)
    assert look() == 1 and look() == 0 and asked(world) == [[str(jpg), str(dng)]]
    world.conn.execute("INSERT INTO public.asset_file (\"assetId\", type, path) VALUES (%s,'preview','/up/small.jpg')", (early,))
    assert look() == 1 and asked(world)[1:] == [[str(early), str(alone)]]
    late = pair(world, 31, 105, "PXL_20230601_102612123")
    arrive(world, late[1], "9 days"), arrive(world, late[0])  # the RAW file comes days after the picture
    assert look() == 1 and asked(world)[2:] == [[str(late[1]), str(late[0])]]


def test_what_a_person_stacked_or_took_apart_is_not_stacked_at_once(world):  # noqa: F811
    me = profile.load(world.conn, world.a)
    me.stacks = True
    profile.save(world.conn, world.a, me)
    theirs, apart = pair(world, 31, 90, "PXL_20230601_101112123"), pair(world, 31, 95, "PXL_20230601_101612123")
    for i in (*theirs, *apart):
        arrive(world, i)
    s = uuid4()
    world.conn.execute('INSERT INTO public.stack (id, "primaryAssetId", "ownerId") VALUES (%s,%s,%s)', (s, theirs[0], world.a))
    world.conn.execute('UPDATE public.asset SET "stackId"=%s WHERE id=%s', (s, theirs[0]))
    immich = Immich(world.a)
    for i in apart:
        immich.add(str(i))
    assert stacks.make(world.conn, immich, world.a, [[str(apart[1]), str(apart[0])]]) == 1
    assert watch.pairs(world.conn, world.pipe.db, world.settings) == 0   # ours is not in a stack any more: a person took it apart
    world.pipe.stack(world.a)
    assert not asked(world)                                              # nor does the next build make it again


def test_a_burst_takes_in_the_pairs_that_were_stacked_before(conn):
    me = uuid4()
    immich = Immich(me)
    for i in ("j1", "r1", "j2", "r2", "j3", "r3", "x"):
        immich.add(i)
    burst = ["j2", "j1", "r1", "r2"]
    assert stacks.make(conn, immich, me, [["j1", "r1"], ["j2", "r2"], ["j3", "r3"]]) == 3
    made = stacks.ours(conn, me)
    assert stacks.is_open(burst, set(burst), made) and not stacks.is_open(["j1", "r1"], {"j1", "r1"}, made) and not stacks.is_open(["x", "j1", "r1"], {"x", "j1", "r1"}, made)
    assert stacks.make(conn, immich, me, [burst]) == 1 and stacks.make(conn, immich, me, [burst]) == 0
    assert sorted(immich.stacks.values()) == [burst, ["j3", "r3"]]
    immich.stacks[immich.photos["j3"]["stack"]["id"]].append("x")        # a person added a photo: theirs now
    immich.photos["x"]["stack"] = immich.photos["j3"]["stack"]
    assert stacks.make(conn, immich, me, [["j2", "j3", "r3"]]) == 0
    assert stacks.take_back(conn, immich, me) == 1 and list(immich.stacks.values()) == [["j3", "r3", "x"]]


def test_a_burst_that_was_cut_off_is_finished_with_its_pairs(conn):
    me = uuid4()
    immich = Immich(me)
    for i in ("j1", "r1", "j2"):
        immich.add(i)
    stacks.make(conn, immich, me, [["j1", "r1"]])
    immich.fail = True
    with pytest.raises(httpx.ReadTimeout):
        stacks.make(conn, immich, me, [["j2", "j1", "r1"]])
    immich.fail = False
    assert stacks.make(conn, immich, me, [["j2", "j1", "r1"]]) == 0
    assert stacks.take_back(conn, immich, me) == 1 and not immich.stacks


def test_how_often_pairs_are_looked_for_is_a_setting(world, monkeypatch):  # noqa: F811
    site = Site(world.pipe, world.a)
    now = {k: v for k, v in site.state()["everyone"].items() if k != "choices"}
    assert now["pairs_every"] == 60 and site.post("everyone", {**now, "pairs_every": 0})["everyone"]["pairs_every"] == 0
    for bad in (1, True, None, "60"):
        with pytest.raises(ValueError):
            site.post("everyone", {**now, "pairs_every": bad})
    stop, clock, looked = threading.Event(), [1000.0], []

    def wait(seconds):                                   # three minutes, with another choice after the first and none in the last
        clock[0] += seconds
        if clock[0] == 1060:
            site.post("everyone", {**now, "pairs_every": 15})
        if clock[0] == 1120:
            site.post("everyone", {**now, "pairs_every": 0})
        if clock[0] >= 1180:
            stop.set()
    site.post("everyone", {**now, "pairs_every": 60})
    monkeypatch.setattr(stop, "wait", wait)
    monkeypatch.setattr(watch.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(watch, "pairs", lambda conn, db, settings: looked.append(clock[0]))

    class Lent:  # the test goes on with these connections
        def __enter__(self): return world.conn
        def __exit__(self, *_): return False
        def __getattr__(self, name): return getattr(world.conn, name)
    monkeypatch.setattr(world.pipe.db, "close", lambda: None)
    monkeypatch.setattr(world.pipe.db, "require_supported_version", lambda: "4.0.0")
    watch.soon(world.settings, lambda: (Lent(), world.pipe.db), stop)
    assert looked == [1000, 1060, 1075, 1090, 1105]


def test_the_look_for_pairs_goes_on_after_a_fault(monkeypatch):
    stop, tried = threading.Event(), []
    monkeypatch.setattr(watch, "LOOK", 0)

    def connect():
        tried.append(1)
        if len(tried) == 3:
            stop.set()
        raise RuntimeError("the database is starting")
    watch.soon(None, connect, stop)
    assert len(tried) == 3
