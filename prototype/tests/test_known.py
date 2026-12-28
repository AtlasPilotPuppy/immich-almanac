"""Whom somebody named by hand becomes a person in Immich, who gets the faces."""
from dataclasses import replace
from uuid import UUID, uuid4

import httpx
import pytest

from almanac import known, people, vault, worker
from almanac.jobs import NotReady, Queue
from almanac.web import Site

from test_people import face, two  # noqa: F401
from test_person import trip  # noqa: F401
from test_pipeline import FAR, world  # noqa: F401
from test_tagged import on_trip, rare  # noqa: F401


@pytest.fixture
def immich(rare, monkeypatch):  # noqa: F811
    """What Immich 4.0.0 does when asked, in the copy of its tables. keys: whose key may do it."""
    w, site = rare
    c = w.conn
    w.pipe.settings = replace(w.pipe.settings, join_faces=True)

    class Api:
        keys, calls = {w.a, w.b}, []

        def __init__(self, url, key): self.user = UUID(key)
        def me(self): return str(self.user)

        def _may(self, ok=True):
            if self.user not in self.keys or not ok:
                raise httpx.HTTPStatusError("no", request=httpx.Request("PUT", "http://x"), response=httpx.Response(400 if self.user in self.keys else 403))

        def make_person(self, name):
            self._may()
            new, = c.execute('INSERT INTO public.person_group (id, "clusterGroupId") SELECT %s, "clusterGroupId" FROM public."user" WHERE id=%s RETURNING id', (uuid4(), self.user)).fetchone()
            c.execute('INSERT INTO public.person ("ownerId", "personGroupId", name, "thumbnailPath") VALUES (%s,%s,%s,\'/x.jpg\')', (self.user, new, name))
            self.calls.append(("make", self.user, name))
            return str(new)

        def faces(self, asset):
            self._may()
            return {str(f): p and str(p) for f, p in c.execute('SELECT id, "personGroupId" FROM public.asset_face WHERE "assetId"=%s', (asset,))}

        def give_face(self, f, person):
            self._may(c.execute('SELECT 1 FROM public.person WHERE "ownerId"=%s AND "personGroupId"=%s', (self.user, person)).fetchone())
            assert c.execute('UPDATE public.asset_face SET "personGroupId"=%s WHERE id=%s AND "ownerId"=%s', (person, f, self.user)).rowcount == 1, "only in one's own photos"
            self.calls.append(("give", self.user, f))

        def name_person(self, person, name):
            self._may()
            c.execute('UPDATE public.person SET name=%s WHERE "ownerId"=%s AND "personGroupId"=%s', (name, self.user, person))
            self.calls.append(("name", self.user, name))
    monkeypatch.setattr(known, "ImmichAPI", Api)

    def work():
        for u in (w.a, w.b):
            known.do(c, w.pipe.settings, str(u), u)
    w.api, w.work = Api, work
    w.of = lambda f: c.execute('SELECT f."personGroupId", p.name, f."ownerId" FROM public.asset_face f LEFT JOIN public.person p ON p."personGroupId"=f."personGroupId" AND p."ownerId"=f."ownerId" WHERE f.id=%s', (f,)).fetchone()
    return w, site


def test_a_person_is_made_once_in_each_library_and_gets_the_faces(immich):
    w, site = immich
    faces = [f for f, _ in w.faces[:3]]
    site.post("who", {"trip": w.trip, "faces": [str(f) for f in faces], "name": "Rob"})
    see = lambda: next(f for f in site.post("who", {"photo": str(w.faces[0][1])})["faces"] if f["name"] == "Rob")
    assert see()["there"]["state"] == "asked" and see()["undo"]
    w.work()
    assert [x[0::2] for x in w.api.calls if x[0] == "make"] == [("make", "Rob")] * 2, "one in each library, not one for each photo"
    assert w.of(faces[0])[0] == w.of(faces[1])[0] != w.of(faces[2])[0] and {w.of(f)[1] for f in faces} == {"Rob"} and w.of(w.faces[3][0])[0] is None
    assert see()["there"]["state"] == "made" and not see()["undo"]
    n = len(w.api.calls)
    known.plan(w.pipe), w.work()
    assert len(w.api.calls) == n, "nothing twice"
    for _ in range(2):  # at once, and after all has been worked out anew
        assert [p["photos"] for p in on_trip(site, w)["people"] if p["name"] == "Rob"] == [3], "still one person"
        people.refresh(w.pipe)
    # A new photo, which Immich recognised by itself.
    a, new = w.faces[3][1], uuid4()
    w.conn.execute('INSERT INTO public.asset_face (id, "assetId", "ownerId", "personGroupId", "assetVisibility") VALUES (%s,%s,%s,%s,\'timeline\')', (new, a, w.a, w.of(faces[0])[0]))
    assert [p["photos"] for p in Site(w.pipe, w.a).post("company", {"trip": w.trip})["people"] if p["name"] == "Rob"] == [4]


def test_who_it_really_is_can_be_said_and_another_name_goes_along(immich):
    w, site = immich
    f, photo = w.faces[0]
    site.post("who", {"faces": [str(f)], "name": "Rob"}), w.work()
    rob = next(x for x in site.post("who", {"photo": str(photo)})["faces"] if x["name"] == "Rob")
    with pytest.raises(ValueError, match="who it is instead"):
        site.post("who", {"photo": str(photo), "remove": [rob["owner"], rob["person"]]})
    site.post("who", {"rename": [rob["owner"], rob["person"]], "name": "Robert"}), w.work()
    assert w.of(f)[1] == "Robert" and [p["name"] for p in on_trip(site, w)["people"] if p["name"].startswith("Rob")] == ["Robert"]
    had = w.of(f)[0]
    site.post("who", {"photo": str(photo), "faces": [str(f)], "name": "Zed"}), w.work()
    assert w.of(f)[1] == "Zed" and w.of(f)[0] != had
    # Somebody they have in Immich already gets the face, and nobody is made.
    made = len([x for x in w.api.calls if x[0] == "make"])
    mia = next(p for p in on_trip(site, w)["people"] if p["name"] == "Aunt Mia")
    site.post("who", {"photo": str(photo), "faces": [str(f)], "with": [mia["owner"], mia["person"]]}), w.work()
    assert w.of(f)[1] == "Aunt Mia" and made == len([x for x in w.api.calls if x[0] == "make"])


def test_what_was_said_in_immich_counts(immich):
    w, site = immich
    (one, photo), (other, _) = w.faces[:2]
    leo = w.api("", str(w.a)).make_person("Leo")
    site.post("who", {"faces": [str(one), str(other)], "name": "Rob"})
    w.conn.execute('UPDATE public.asset_face SET "personGroupId"=%s WHERE id=%s', (leo, one))  # while it waited
    w.work()
    assert w.of(one)[1] == "Leo" and w.of(other)[1] == "Rob"
    w.conn.execute('UPDATE public.asset_face SET "personGroupId"=%s WHERE id=%s', (leo, other))  # and after
    known.plan(w.pipe), w.work()
    assert w.of(other)[1] == "Leo" and not w.conn.execute("SELECT 1 FROM almanac.photo_person WHERE face=%s", (other,)).fetchone()


def test_it_waits_for_a_key_that_may_and_for_the_yes_of_the_other_library(immich):
    w, site = immich
    (one, photo), _, (theirs, _), _ = w.faces
    w.api.keys = {w.b}
    site.post("who", {"faces": [str(one), str(theirs)], "name": "Rob"})
    with pytest.raises(NotReady, match="may not"):
        known.do(w.conn, w.pipe.settings, str(w.a), w.a)
    with pytest.raises(NotReady, match="no Immich key"):
        known.do(w.conn, w.pipe.settings, None, w.a)
    w.conn.execute("UPDATE almanac.job SET last_error=%s WHERE kind='face' AND key=%s", (known.MAY_NOT, str(w.a)))
    assert next(f for f in site.post("who", {"photo": str(photo)})["faces"] if f["name"] == "Rob")["there"]["why"] == known.MAY_NOT
    w.pipe.settings = replace(w.pipe.settings, join_faces=False)  # no longer
    known.plan(w.pipe)
    w.api.keys = {w.a, w.b}
    w.work()
    assert w.of(one)[1] == "Rob" and w.of(theirs)[0] is None


def test_a_person_deleted_in_immich_is_made_anew_for_a_new_face_only(immich):
    w, site = immich
    (one, _), (other, _) = w.faces[:2]
    site.post("who", {"faces": [str(one)], "name": "Rob"}), w.work()
    old, rob = w.of(one)[0], w.conn.execute("SELECT owner_id::text, person::text FROM almanac.photo_person").fetchone()
    w.conn.execute('UPDATE public.asset_face SET "personGroupId"=NULL WHERE "personGroupId"=%s', (old,))
    w.conn.execute('DELETE FROM public.person WHERE "personGroupId"=%s', (old,))
    known.plan(w.pipe), w.work()
    assert w.of(one)[0] is None, "whoever deleted them meant it"
    site.post("who", {"faces": [str(other)], "with": list(rob)}), w.work()
    assert w.of(other)[1] == "Rob" and w.of(other)[0] != old


def test_what_one_calls_somebody_stays_out_of_other_libraries(immich):
    w, site = immich
    theirs = w.faces[2][0]
    site.post("who", {"faces": [str(theirs)], "name": "Momma"}), w.work()
    assert w.of(theirs)[0] is None and not w.api.calls


def test_a_name_from_others_in_ones_immich_is_shown_but_decides_nothing(immich):
    w, site = immich
    theirs, photo = w.faces[2]
    day = w.pipe.settings.date_floor
    own = lambda: {n for *_, n in w.pipe.db.named_faces(w.b, day, {})}
    judge = lambda: {n for _, n, _ in w.pipe.db.face_boxes([photo], {}) if n}
    site.post("who", {"faces": [str(theirs)], "name": "Rob"}), w.work()
    assert w.of(theirs)[1] == "Rob" and "Rob" in {n for *_, n in w.pipe.db.named_faces(w.b, day)}
    assert "Rob" not in own() | judge()
    # Neither do more photos on which Immich finds them.
    a, new = w.conn.execute('SELECT id FROM public.asset WHERE "ownerId"=%s AND id<>%s LIMIT 1', (w.b, photo)).fetchone()[0], uuid4()
    w.conn.execute('INSERT INTO public.asset_face (id, "assetId", "ownerId", "personGroupId", "assetVisibility") VALUES (%s,%s,%s,%s,\'timeline\')', (new, a, w.b, w.of(theirs)[0]))
    assert "Rob" not in own()
    # Until they say it themselves, here or in Immich.
    rob = w.conn.execute("SELECT owner_id::text, person::text FROM almanac.photo_person").fetchone()
    Site(w.pipe, w.b).post("who", {"photo": str(photo), "faces": [str(theirs)], "with": list(rob)})
    known.plan(w.pipe)
    assert "Rob" in own() & judge()


def test_a_name_for_a_face_immich_tells_apart_goes_into_the_other_library_too(two, monkeypatch):  # noqa: F811
    world, mine, theirs, leo = two
    people.name(world.pipe, world.a, theirs, "Zoe", owner=world.b)
    known.plan(world.pipe)
    row = lambda: world.conn.execute("SELECT state FROM almanac.person_name WHERE person=%s", (theirs,)).fetchone()[0]
    assert row() == "asked" and world.conn.execute("SELECT 1 FROM almanac.job WHERE kind='name' AND payload->>'owner'=%s", (str(world.b),)).fetchone()
    world.conn.execute("UPDATE almanac.person_name SET state='made'")
    world.conn.execute("UPDATE public.person SET name='Zoe', \"updatedAt\"=now() + interval '1 minute' WHERE \"personGroupId\"=%s", (theirs,))
    assert "Zoe" not in {n for *_, n in world.pipe.db.named_faces(world.b, world.pipe.settings.date_floor, {})}


def test_a_refused_key_makes_it_wait_and_loses_nothing(immich, monkeypatch):
    w, site = immich
    monkeypatch.setattr(worker, "instance", type("I", (), {"over": staticmethod(lambda s, c: s)}))
    monkeypatch.setattr(worker.vault, "key", lambda c, s, user: str(user))
    w.pipe.settings = replace(w.pipe.settings, immich_url="http://immich.example:2283")
    say = {"status": 401, "host": w.pipe.settings.immich_url}

    def me(self):
        if say["status"]:
            raise httpx.HTTPStatusError("no", request=httpx.Request("GET", say["host"] + "/api/users/me"), response=httpx.Response(say["status"]))
        return str(self.user)
    monkeypatch.setattr(w.api, "me", me)
    (one, photo), q = w.faces[0], Queue(w.conn)
    site.post("who", {"faces": [str(one)], "name": "Rob"})
    row = lambda: w.conn.execute("SELECT state, attempts, last_error FROM almanac.job WHERE kind='face'").fetchone()

    def go():
        w.conn.execute("UPDATE almanac.job SET run_after=now() WHERE kind='face'")
        worker.handle(w.conn, w.pipe.settings, {}, q, q.claim("face"))
    for _ in range(7):
        go()
    assert row() == ("queued", 0, vault.REFUSED)
    assert next(f for f in site.post("who", {"photo": str(photo)})["faces"] if f["name"] == "Rob")["there"]["why"] == vault.REFUSED
    say["host"] = "https://a-model.example"  # that is no Immich key: it fails like before
    go()
    assert row() == ("queued", 1, "HTTP 401 from a-model.example")
    say["status"] = None
    go()
    assert row()[0] == "done" and w.of(one)[1] == "Rob"


def test_another_name_follows_the_same_rule_as_the_first(immich):
    w, site = immich
    mine, theirs = w.faces[0][0], w.faces[2][0]
    site.post("who", {"faces": [str(mine), str(theirs)], "name": "Rob"}), w.work()
    rob = list(w.conn.execute("SELECT owner_id::text, person::text FROM almanac.photo_person").fetchone())
    say = lambda name: site.post("who", {"rename": rob, "name": name})
    names = lambda: (w.of(mine)[1], w.of(theirs)[1])
    say("Momma"), w.work()
    assert names() == ("Momma", "Rob"), "what one calls somebody stays out of other libraries"
    say("Robert")
    w.pipe.settings = replace(w.pipe.settings, join_faces=False)  # taken back while it waits, and another job of that library runs
    known.plan(w.pipe), w.work()
    assert names() == ("Robert", "Rob")
    w.pipe.settings = replace(w.pipe.settings, join_faces=True)
    known.plan(w.pipe), w.work()
    assert names() == ("Robert", "Robert")
    w.conn.execute('UPDATE public.person SET name=\'Bobby\' WHERE "personGroupId"=%s', (w.of(theirs)[0],))  # its owner has the last word
    say("Rob"), w.work()
    assert names() == ("Rob", "Bobby")
