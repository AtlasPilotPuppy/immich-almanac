"""Photos of somebody who was there and did not share them; what an occasion is called; and a run that starts later."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest

from almanac import compose, lend, work as runs
from almanac.publish import albums
from almanac.web import Site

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

    def create_album(self, title, text, others):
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
    i, = [i for i, *_ in lend.rows(world.conn)]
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
    world.pipe.db.named_faces = lambda owner, since: [(str(away[2]), "p", f"{name} Q")] if owner == guest else []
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
    assert Immich.everything, "somebody worked on it: it is theirs now"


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
    run = lambda: runs.current(world.conn)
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
