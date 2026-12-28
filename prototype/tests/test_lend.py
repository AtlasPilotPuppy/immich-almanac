"""Photos of somebody who was there and did not share them; what an occasion is called; and a run that starts later."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest

from almanac import compose, lend, work as runs
from almanac.publish import albums
from almanac.web import Site
from psycopg.types.json import Jsonb

from test_pipeline import FAR, world  # noqa: F401

T = datetime(2024, 5, 1, tzinfo=timezone.utc)


class Immich:
    """A stand-in for Immich's API, as one person sees it."""
    everything: dict = {}

    def __init__(self, me, mine):
        self.user, self.mine = str(me), set(map(str, mine))

    def me(self): return self.user
    def my_albums(self): return [{"id": i, "albumName": a["title"]} for i, a in self.everything.items() if a["users"][0] == self.user]
    def album_assets(self, album): return set(self.everything[album]["ids"])
    def album(self, album): return {"albumUsers": [{"user": {"id": u}, "role": "editor"} for u in self.everything[album]["users"]]}
    def add_users(self, album, users): self.everything[album]["users"] += users
    def delete_album(self, album): del self.everything[album]
    def remove_assets(self, album, ids): self.everything[album]["ids"] = [i for i in self.everything[album]["ids"] if i not in ids]

    def create_album(self, title, text, others, role="editor"):
        self.everything[i := str(uuid4())] = {"title": title, "ids": [], "users": [self.user, *others]}
        return i

    def add_assets(self, album, ids):
        a = self.everything[album]
        ok = self.user in a["users"]
        a["ids"] += [i for i in ids if ok and i in self.mine and i not in a["ids"]]
        return {i: "no_permission" for i in ids if not ok or i not in self.mine}


@pytest.fixture
def there(world):  # noqa: F811
    """A stranger who was with the two partners on one day, and elsewhere the next."""
    guest = world.stranger
    near = [world.photo(guest, 31, FAR, "Faraway", "Beyond", minutes=20 + n) for n in range(6)]
    away = [world.photo(guest, 32, (45.0, -100.0), "Elsewhere", "Beyond", minutes=n) for n in range(6)]
    world.consent(world.a, world.b, guest)
    world.pipe.build_moments(guest)
    world.pipe.build(world.group(), 0)
    world.trip = world.pipe.trips(world.group().members, "partners")[0]["id"]
    return world, guest, near, away


def admin(world, user):  # noqa: F811
    world.conn.execute('UPDATE public."user" SET "isAdmin"=true WHERE id=%s', (user,))


def test_an_admin_says_yes_for_somebody_who_was_there(there, monkeypatch):
    world, guest, near, away = there
    pipe, site = world.pipe, Site(world.pipe, world.a)
    shown = site.post("lend", {"trip": world.trip})
    assert shown["offers"] == [{"owner": str(guest), "n": 6}] and not shown["may"]
    with pytest.raises(ValueError, match="only the person who took them"):
        site.post("lend", {"trip": world.trip, "owner": str(guest)})
    with pytest.raises(ValueError):
        Site(pipe, world.c).post("lend", {"trip": world.trip})
    pipe.settings = replace(pipe.settings, admins_lend=True, send_shared=True)
    assert not site.post("lend", {"trip": world.trip})["may"]
    with pytest.raises(ValueError, match="or an admin of Immich"):  # being on the trip and on this page is not enough
        site.post("lend", {"trip": world.trip, "owner": str(guest)})
    admin(world, world.a)
    assert site.post("lend", {"trip": world.trip})["may"]
    assert not pipe.db.visible_to(world.a, near)
    after = site.post("lend", {"trip": world.trip, "owner": str(guest)})
    assert after["offers"] == [] and after["lent"][0]["n"] == 6 and not after["lent"][0]["made"]
    # Until Immich's own tables show the album, the members see these photos here, and nobody else does.
    assert pipe.db.visible_to(world.a, near) == set(near) == pipe.db.visible_to(world.b, near)
    assert not pipe.db.visible_to(world.c, near) and not pipe.db.visible_to(world.a, away)
    inside = lambda: {a for a, in world.conn.execute("SELECT asset_id FROM almanac.trip_asset WHERE trip_id=%s", (world.trip,))}
    assert set(near) <= inside() and not set(away) & inside()
    assert not pipe.named_albums([world.a, world.b]), "an album that Almanac makes names no occasion"
    # The worker makes the album with the owner's key; done twice it is still one.
    i, = [i for i, *_ in lend.rows(world.conn, world.pipe.settings)]
    Immich.everything = {}
    api = Immich(guest, near + away)
    monkeypatch.setattr(lend, "ImmichAPI", lambda url, key: api)
    with pytest.raises(lend.NotReady):
        lend.do(world.conn, pipe.settings, None, i)
    lend.do(world.conn, pipe.settings, "key", i)
    lend.do(world.conn, pipe.settings, "key", i)
    made, = Immich.everything.values()
    assert set(made["ids"]) == set(map(str, near)) and set(made["users"]) == {str(guest), str(world.a), str(world.b)}
    assert site.post("lend", {"trip": world.trip})["lent"][0]["made"]
    with pytest.raises(ValueError):
        Site(pipe, world.c).post("lend", {"back": str(i)})
    site.post("lend", {"back": str(i)})
    assert not pipe.db.visible_to(world.a, near) and not set(near) & inside()
    lend.do(world.conn, pipe.settings, "key", i)
    assert not Immich.everything


def test_an_album_deleted_in_immich_takes_the_yes_back(there):
    world, guest, near, _ = there
    world.pipe.settings = replace(world.pipe.settings, admins_lend=True)
    admin(world, world.a)
    i, album = UUID(lend.lend(world.pipe, world.a, world.trip, guest)), uuid4()
    sees = lambda: world.pipe.db.visible_to(world.a, near)
    world.conn.execute("UPDATE almanac.lent SET state='made', album_id=%s WHERE id=%s", (album, i))
    assert sees() == set(near), "made, and Immich's tables do not show it yet"
    world.conn.execute('INSERT INTO public.album (id, "albumName", description) VALUES (%s,\'x\',\'\')', (album,))
    assert not sees(), "from now on only Immich says who is in the album"
    world.conn.execute("DELETE FROM public.album WHERE id=%s", (album,))
    assert not sees() and not sees()
    assert world.conn.execute("SELECT state, album_id FROM almanac.lent WHERE id=%s", (i,)).fetchone() == ("back", None)


def test_what_looks_private_is_never_offered(there):
    world, guest, near, _ = there
    world.conn.execute("UPDATE almanac.moment_asset SET left_out='maybe private' WHERE asset_id=%s", (near[0],))
    assert set(lend.offers(world.pipe, world.trip)[guest]) == set(near[1:])


def test_who_is_recognised_was_there_and_a_large_city_is_no_proof(there):
    world, guest, near, away = there
    offered = lambda: set(lend.offers(world.pipe, world.trip).get(guest, []))
    assert offered() == set(near)
    world.conn.execute("UPDATE public.asset_exif SET state='Berlin', latitude=latitude + 0.02 WHERE \"assetId\" = ANY(%s)", (near,))
    assert not offered(), "two kilometres apart in a large city"
    name = world.pipe.db.user_names()[world.a].split()[0]
    world.pipe.db.named_faces = lambda owner, since, *_: [(str(away[2]), "p", f"{name} Q")] if owner == guest else []
    assert offered() == set(away), "the others are on it, so they were together"


def test_a_shared_photo_that_is_held_back_at_home_is_in_no_trip_of_others(there):
    world, guest, near, _ = there
    world.pipe.settings = replace(world.pipe.settings, admins_lend=True)
    admin(world, world.a)
    lend.lend(world.pipe, world.a, world.trip, guest)
    world.conn.execute("UPDATE almanac.moment_asset SET left_out='maybe private' WHERE asset_id=%s", (near[0],))
    world.pipe.build_trips(world.group())
    inside = {a for a, in world.conn.execute("SELECT asset_id FROM almanac.trip_asset WHERE trip_id=%s", (world.trip,))}
    assert set(near[1:]) <= inside and near[0] not in inside


def test_an_album_they_took_back_what_was_added_to_stays(there, monkeypatch):
    world, guest, near, away = there
    world.pipe.settings = replace(world.pipe.settings, admins_lend=True)
    admin(world, world.a)
    i = UUID(lend.lend(world.pipe, world.a, world.trip, guest))
    Immich.everything = {}
    monkeypatch.setattr(lend, "ImmichAPI", lambda url, key: Immich(guest, near + away))
    lend.do(world.conn, world.pipe.settings, "key", i)
    next(iter(Immich.everything.values()))["ids"].append(str(away[0]))
    lend.back(world.pipe, world.a, i)
    lend.do(world.conn, world.pipe.settings, "key", i)
    left, = Immich.everything.values()
    assert left["ids"] == [str(away[0])], "somebody worked on it: it is theirs now, without the photos taken back"


def test_what_is_held_back_after_the_yes_does_not_go(there, monkeypatch):
    world, guest, near, _ = there
    world.pipe.settings = replace(world.pipe.settings, admins_lend=True)
    admin(world, world.a)
    i = UUID(lend.lend(world.pipe, world.a, world.trip, guest))
    world.conn.execute("UPDATE almanac.moment_asset SET left_out='maybe private' WHERE asset_id=%s", (near[0],))
    Immich.everything = {}
    monkeypatch.setattr(lend, "ImmichAPI", lambda url, key: Immich(guest, near))
    lend.do(world.conn, world.pipe.settings, "key", i)
    made, = Immich.everything.values()
    assert set(made["ids"]) == set(map(str, near[1:])) and near[0] not in world.pipe.db.visible_to(world.a, near)


def test_what_is_taken_back_leaves_an_album_that_is_made_already(there):
    world, guest, near, _ = there
    world.pipe.settings = replace(world.pipe.settings, admins_lend=True)
    admin(world, world.a)
    i = UUID(lend.lend(world.pipe, world.a, world.trip, guest))
    world.conn.execute("UPDATE almanac.trip SET status='published' WHERE id=%s", (world.trip,))
    lend.back(world.pipe, guest, i)
    assert not world.conn.execute("SELECT 1 FROM almanac.trip_asset WHERE trip_id=%s AND asset_id = ANY(%s)", (world.trip, near)).fetchone()
    assert world.conn.execute("SELECT payload FROM almanac.job WHERE kind='publish'").fetchall() == [({"trip": world.trip, "update": True},)]


def test_being_on_a_trip_together_can_be_enough(there):
    world, guest, near, away = there
    inside = lambda: {a for a, in world.conn.execute("SELECT asset_id FROM almanac.trip_asset WHERE trip_id=%s", (world.trip,))}
    assert not lend.auto(world.pipe, world.group())
    world.pipe.settings = replace(world.pipe.settings, auto_add=(str(guest),), send_shared=True)
    assert lend.auto(world.pipe, world.group())
    world.pipe.build_trips(world.group())
    assert set(near) <= inside() and not set(away) & inside() and not lend.auto(world.pipe, world.group())
    assert not world.conn.execute("SELECT 1 FROM almanac.job WHERE kind='lend'").fetchone(), "nothing is made in Immich"
    assert [(x["here"], x["n"]) for x in lend.shown(world.pipe, world.a, world.trip)["lent"]] == [(True, len(near))]
    world.pipe.settings = replace(world.pipe.settings, auto_add=())
    assert not world.pipe.db.visible_to(world.a, near), "switched off, it ends at once"
    world.pipe.settings = replace(world.pipe.settings, auto_add=(str(guest),))
    assert world.pipe.db.visible_to(world.a, near) == set(near)
    Site(world.pipe, guest).post("profile", {"share_trips": False})
    assert not world.pipe.db.visible_to(world.a, near) and not set(near) & inside() and not lend.auto(world.pipe, world.group())
    world.pipe.settings = replace(world.pipe.settings, auto_add=())
    Site(world.pipe, guest).post("profile", {"share_trips": True})
    assert lend.auto(world.pipe, world.group()), "their own yes is enough"


def test_an_admin_makes_the_shared_album_of_what_counts_already(there):
    world, guest, near, _ = there
    world.pipe.settings = replace(world.pipe.settings, auto_add=(str(guest),), admins_lend=True)
    assert lend.auto(world.pipe, world.group())
    world.pipe.build_trips(world.group())
    with pytest.raises(ValueError):
        lend.lend(world.pipe, world.a, world.trip, guest)
    admin(world, world.a)
    i = UUID(lend.lend(world.pipe, world.a, world.trip, guest))
    assert world.conn.execute("SELECT id, photos FROM almanac.lent WHERE state='asked'").fetchall() == [(i, sorted(near))]
    assert world.conn.execute("SELECT key FROM almanac.job WHERE kind='lend'").fetchall() == [(str(i),)]


def test_switched_off_it_clears_the_trips_and_the_albums_that_are_made(there):
    world, guest, near, _ = there
    admin(world, world.a)
    site = Site(world.pipe, world.a)
    with pytest.raises(ValueError, match="admin of Immich"):
        Site(world.pipe, world.b).post("adding", {"user": str(guest), "on": True})
    assert site.post("adding", {"user": str(guest), "on": True})["adding"] == [str(guest)]
    assert lend.auto(world.pipe, world.group())
    world.pipe.build_trips(world.group())
    inside = lambda: world.conn.execute("SELECT count(*) FROM almanac.trip_asset WHERE trip_id=%s AND asset_id = ANY(%s)", (world.trip, near)).fetchone()[0]
    assert inside() == len(near)
    world.conn.execute("UPDATE almanac.trip SET status='published' WHERE id=%s", (world.trip,))
    assert site.post("adding", {"user": str(guest), "on": False})["adding"] == []
    assert not inside() and world.conn.execute("SELECT count(*) FROM almanac.job WHERE kind='publish' AND payload ? 'update'").fetchone()[0] == 1


def test_an_album_in_immich_takes_them_in_by_itself(there):
    world, guest, near, _ = there
    world.conn.execute("UPDATE almanac.trip SET status='published' WHERE id=%s", (world.trip,))
    jobs = lambda: world.conn.execute("SELECT payload FROM almanac.job WHERE kind='publish'").fetchall()
    lend.follow(world.pipe, world.trip)
    assert not jobs(), "no album was made"
    world.conn.execute("INSERT INTO almanac.run (stage, dry_run) VALUES ('albums', false)")
    world.conn.execute("INSERT INTO almanac.change (run_id, op, owner_id, target, after, status) SELECT id, 'create_album', %s, %s, '{\"title\": \"T\", \"description\": \"\"}', 'applied' FROM almanac.run",
                       (world.a, Jsonb({"trip": world.trip, "asset_ids": [], "album_id": "x"})))
    world.conn.execute("UPDATE almanac.trip SET title='T' WHERE id=%s", (world.trip,))
    lend.follow(world.pipe, world.trip)
    assert jobs() == [({"trip": world.trip, "update": True},)]


def test_nobody_is_asked_into_an_album_against_the_no_of_someone_in_it(there, monkeypatch):
    from almanac import profile, worker
    world, guest, near, _ = there
    asked = []
    monkeypatch.setattr(worker.albums, "make", lambda conn, api, trip, guest: asked.append(guest))
    monkeypatch.setattr(worker.vault, "key", lambda *_: "key")
    world.conn.execute("UPDATE almanac.trip SET status='approved', approved_by=%s, checked_at=now() WHERE id=%s", (world.a, world.trip))
    ask = lambda on, **more: (lambda g: g and g(guest))(go(on, **more))
    go = lambda on, **more: (worker.do_publish(world.conn, replace(world.pipe.settings, auto_add=(str(guest),) if on else (), admins_lend=True, immich_url="http://x"), {"trip": world.trip, **more}), asked.pop())[1]
    assert not ask(False) and ask(True) and ask(False, guests=True)
    owner = next(iter(world.pipe.db.owners_of([a for a, in world.conn.execute("SELECT asset_id FROM almanac.trip_asset WHERE trip_id=%s", (world.trip,))])))
    me = profile.load(world.conn, owner)
    me.share_trips = False
    profile.save(world.conn, owner, me)
    assert not ask(True) and not ask(False, guests=True)


def test_only_an_admin_opens_things_for_everybody(there):
    world, *_ = there
    site = Site(world.pipe, world.a)
    now = {k: v for k, v in site.state()["everyone"].items() if k != "choices"}
    assert site.post("everyone", {**now, "every_hours": 6})["everyone"]["every_hours"] == 6
    for k in ("same_people", "open_words", "admins_lend"):
        with pytest.raises(ValueError, match="admin of Immich"):
            site.post("everyone", {**now, k: True})
    admin(world, world.a)
    assert site.post("everyone", {**now, "same_people": True, "album_owner": "taken"})["everyone"]["same_people"]


def test_a_guests_photos_are_added_with_the_guests_own_key(there):
    world, guest, near, _ = there
    own, given = str(uuid4()), str(near[0])
    world.conn.execute("INSERT INTO almanac.trip_asset (trip_id, asset_id, position, facts) VALUES (%s,%s,999,jsonb_build_object('owner',%s::text))", (world.trip, given, str(guest)))
    Immich.everything = {"x": {"title": "t", "ids": [], "users": [str(world.a)]}}
    api, theirs = Immich(world.a, [own]), Immich(guest, near)
    missing = api.add_assets("x", [own, given])
    assert albums._guests(world.conn, api, world.trip, "x", missing, None) == {given: "no_permission"}
    assert albums._guests(world.conn, api, world.trip, "x", missing, lambda o: theirs if o == guest else None) == {}
    assert set(Immich.everything["x"]["ids"]) == {own, given} and str(guest) in Immich.everything["x"]["users"]


def of(start, minutes, activity, photos, spot=(1.0, 1.0)):
    return [{"start": T + timedelta(hours=start), "end": T + timedelta(hours=start, minutes=minutes), "spot": spot, "photos": photos, "owner": 1, "labels": {"activity": {"yes": [activity]}}}]


def test_a_ceremony_and_the_party_after_it_are_one_event_under_the_name_of_their_own_album():
    lunch, rite, party, night, far = of(14, 2, "home/gathering", ["l"]), of(17.6, 95, "holiday/puja", ["a", "b"]), of(20.3, 130, "celebration/farewell", ["c"]), of(24.2, 1, "home/gathering", ["n"]), of(43, 60, "celebration/party", ["z"])
    got = compose.events([lunch, rite, party, night, far], [("Our engagement", {"a", "q"}, [])])
    assert got == [{"names": {"Our engagement"}, "parts": [1, 2]}, {"names": set(), "parts": [4]}]
    # Photos of somebody else that no model has looked at name what went on at the same time.
    taken = {"start": T + timedelta(hours=17), "end": T + timedelta(hours=18), "spot": (1.0, 1.0)}
    assert compose.events([lunch, rite], [("Ours", {"x"}, [taken])]) == [{"names": {"Ours"}, "parts": [1]}]
    assert [e["parts"] for e in compose.events([rite, of(23.5, 30, "celebration/party", ["c"])], [("Ours", {"a", "c"}, [])])] == [[0, 1]], "hours later, but in the same album"
    # The same time at another place is another event.
    assert [e["parts"] for e in compose.events([rite, of(20.3, 60, "celebration/party", ["c"], (9.0, 9.0))], [])] == [[0], [1]]


def test_a_run_waits_for_its_time_and_then_starts_by_itself(there):
    world, *_ = there
    pipe = world.pipe
    wid = runs.new(pipe, world.a, {"since": "2023-05-01", "until": None, "people": [str(world.a)], "steps": ["score"], "way": "now", "look": False})
    run = lambda: runs.opened(world.conn)[0]
    world.conn.execute("UPDATE almanac.work SET state='ready' WHERE id=%s", (wid,))
    to = sorted(runs.to(pipe, run()))
    with pytest.raises(ValueError, match="30 days"):
        runs.go(pipe, wid, 1.0, to, "2099-01-01T00:00:00+00:00")
    runs.go(pipe, wid, 1.0, to, (datetime.now(timezone.utc) + timedelta(hours=3)).isoformat())
    assert not runs.tick(pipe) and run()["state"] == "ready"
    world.conn.execute("UPDATE almanac.work SET starts_at=now() WHERE id=%s", (wid,))
    assert runs.tick(pipe) and world.conn.execute("SELECT state, went_at IS NOT NULL FROM almanac.work WHERE id=%s", (wid,)).fetchone() == ("sending", True)


def test_small_copies_go_once_no_job_needs_them(there):
    from almanac.jobs import Queue
    from almanac.quality import score
    world, _, near, _ = there
    folder = world.pipe.settings.data_dir / "score"
    folder.mkdir(parents=True, exist_ok=True)
    for a in near[:2]:
        (folder / f"{a}.jpg").write_bytes(b"x")
    Queue(world.conn).enqueue("score", "k", {"photo": str(near[0])})
    assert score.tidy(world.pipe) == 1 and [f.stem for f in folder.glob("*.jpg")] == [str(near[0])]


def test_a_persons_own_no_stands_above_an_admins_yes(there, monkeypatch):
    world, guest, near, _ = there
    admin(world, world.a)
    world.pipe.settings = replace(world.pipe.settings, admins_lend=True, send_shared=True)
    i = UUID(lend.lend(world.pipe, world.a, world.trip, guest))
    assert world.pipe.db.visible_to(world.a, near) == set(near)
    Site(world.pipe, guest).post("profile", {"share_trips": False})
    assert world.conn.execute("SELECT state FROM almanac.lent WHERE id=%s", (i,)).fetchone()[0] == "back" and not world.pipe.db.visible_to(world.a, near)
    with pytest.raises(ValueError, match="said no"):
        lend.lend(world.pipe, world.a, world.trip, guest)
    # The worker looks again: the no may have come after the job was made.
    world.conn.execute("UPDATE almanac.lent SET state='asked', album_id=NULL WHERE id=%s", (i,))
    immich, before = Immich(guest, near), dict(Immich.everything)
    monkeypatch.setattr(lend, "ImmichAPI", lambda *_: immich)
    lend.do(world.conn, world.pipe.settings, "key", i)
    assert Immich.everything == before


def test_what_is_taken_back_leaves_the_album_it_was_already_put_into(there):
    world, guest, near, _ = there
    world.pipe.settings = replace(world.pipe.settings, auto_add=(str(guest),), send_shared=True)
    assert lend.auto(world.pipe, world.group())
    world.pipe.build_trips(world.group())
    album = uuid4()
    world.conn.execute("INSERT INTO public.album (id, \"albumName\") VALUES (%s,'T')", (album,))
    for u, role in ((world.a, "owner"), (world.b, "editor")):
        world.conn.execute("INSERT INTO public.album_user (\"albumId\",\"userId\",role) VALUES (%s,%s,%s)", (album, u, role))
    for x in near:
        world.conn.execute("INSERT INTO public.album_asset (\"albumId\",\"assetId\") VALUES (%s,%s)", (album, x))
    world.conn.execute("INSERT INTO almanac.run (stage, dry_run) VALUES ('albums', false)")
    world.conn.execute("INSERT INTO almanac.change (run_id, op, owner_id, target, status) SELECT id, 'create_album', %s, %s, 'applied' FROM almanac.run", (world.a, Jsonb({"trip": world.trip, "asset_ids": [], "album_id": str(album)})))
    world.conn.execute("UPDATE almanac.trip SET status='published' WHERE id=%s", (world.trip,))
    assert world.pipe.db.visible_to(world.a, near) == set(near)
    Site(world.pipe, guest).post("profile", {"share_trips": False})
    left = world.conn.execute("SELECT count(*) FROM almanac.trip_asset WHERE trip_id=%s AND asset_id = ANY(%s)", (world.trip, near)).fetchone()[0]
    assert not left and world.conn.execute("SELECT count(*) FROM almanac.job WHERE kind='publish'").fetchone()[0] == 1
