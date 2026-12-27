"""Faces of one trip, names for them in somebody else's library, and the page about one person: always as whoever looks may see it."""
from dataclasses import replace
from uuid import UUID, uuid4

import pytest

from almanac import guests, people
from almanac.web import Site

from test_people import face, two  # noqa: F401
from test_pipeline import world  # noqa: F401


@pytest.fixture
def trip(two):  # noqa: F811
    """A trip of both, with a face only b's library holds, and without a name."""
    w, mine, theirs, leo = two
    w.pipe.settings = replace(w.pipe.settings, same_people=False)
    w.conn.execute("UPDATE public.person SET name='' WHERE \"personGroupId\"=%s", (leo,))
    people.refresh(w.pipe)
    w.pipe.build(w.group(), 0)
    w.trip = w.pipe.trips(w.group().members, "partners")[0]["id"]
    return w, Site(w.pipe, w.a), mine, leo


def unnamed(site, trip):
    return {x["person"]: x for x in site.post("company", {"trip": trip})["unnamed"]}


def test_a_face_in_another_library_is_named_with_an_address(trip):
    w, site, mine, leo = trip
    x = unnamed(site, w.trip)[str(leo)]
    assert x["may"] and x["of"] and x["owner"] == str(w.b)
    face_ = [str(w.b), str(leo)]
    with pytest.raises(ValueError, match="mail address"):
        site.post("company", {"face": face_, "name": "Leo Park", "email": "nowhere"})
    assert not w.conn.execute("SELECT 1 FROM almanac.person_name").fetchone(), "nothing is kept of half an answer"
    got = site.post("company", {"face": face_, "name": "Leo Park", "email": "leo@example.org"})
    row = next(p for p in got["people"] if p["person"] == str(leo))
    assert row["name"] == "Leo Park" and row["contact"] == got["contacts"][0]["id"] and got["contacts"][0]["email"] == "leo@example.org"
    assert str(leo) not in unnamed(site, w.trip)
    assert w.conn.execute("SELECT state, said_by FROM almanac.person_name").fetchall() == [("here", w.a)]
    assert not w.conn.execute("SELECT 1 FROM almanac.job WHERE kind IN ('name', 'mail')").fetchone(), "their Immich is not changed, and nothing is sent"
    # The owner of the library has the last word, and nobody else after that.
    Site(w.pipe, w.b).post("company", {"face": face_, "name": "Leonard"})
    assert w.conn.execute("SELECT name, state, said_by FROM almanac.person_name").fetchall() == [("Leonard", "asked", None)]
    with pytest.raises(ValueError, match="only the person"):
        site.post("company", {"face": face_, "name": "Leo Park"})


def test_a_name_in_immich_is_not_changed_by_others(trip):
    w, site, _, leo = trip
    w.conn.execute("UPDATE public.person SET name='Leonard' WHERE \"personGroupId\"=%s", (leo,))
    with pytest.raises(ValueError, match="only the person"):
        site.post("company", {"face": [str(w.b), str(leo)], "name": "Leo"})


def test_who_is_asked_before_faces_are_joined_names_their_faces_alone(trip):
    w, site, _, leo = trip
    w.pipe.settings = replace(w.pipe.settings, join_faces=False)
    assert unnamed(site, w.trip)[str(leo)]["may"] is False
    assert str(leo) not in {x["person"] for x in site.post("company", {})["unnamed"]}
    with pytest.raises(ValueError, match="only the person"):
        site.post("company", {"face": [str(w.b), str(leo)], "name": "Leo"})


def test_a_name_by_somebody_else_puts_nobody_on_a_trip(trip):
    w, site, mine, leo = trip
    w.conn.execute("UPDATE public.\"user\" SET name = CASE id WHEN %s THEN 'Ada' WHEN %s THEN 'Bo' ELSE 'Cy' END", (w.a, w.b))
    w.conn.execute("UPDATE public.person SET name='Ada' WHERE \"personGroupId\"=%s", (mine,))
    site.post("company", {"face": [str(w.b), str(leo)], "name": "Ada"})
    libraries = w.pipe.pool(w.group())[0]
    assert not w.pipe.met(libraries)
    people.name(w.pipe, w.b, leo, "Ada")
    assert w.pipe.met(libraries)


def test_the_name_somebody_else_gave_lives_on_with_the_face(trip):
    w, site, _, leo = trip
    site.post("company", {"face": [str(w.b), str(leo)], "name": "Leo Park"})
    new = uuid4()
    people._move(w.conn, w.b, leo, new, "Leo Park", False)
    assert w.conn.execute("SELECT person, said_by, state FROM almanac.person_name").fetchall() == [(new, w.a, "here")]
    assert (w.b, new) not in people._unwritten(w.pipe, w.b), "not offered to be written into Immich"


def test_the_faces_of_a_trip_are_for_who_was_there(trip):
    w, _, mine, leo = trip
    other = Site(w.pipe, w.stranger)
    assert not unnamed(other, w.trip) and not other.post("company", {"trip": w.trip})["people"]
    for x in mine, leo:
        with pytest.raises(ValueError, match="nobody you can see|Nobody you can see"):
            other.post("person", {"id": str(x)})
        with pytest.raises(ValueError, match="nobody you can see"):
            other.post("photos", {"faces": [str(x)]})
    assert other.post("photos", {"trip": w.trip})["of"] == 0


def test_the_page_about_somebody_tells_what_one_can_open(trip):
    w, site, mine, leo = trip
    c = w.conn
    # On two of mine's photos leo is too, in a's library as a face of its own, which a joins with the one in b's.
    both, own = w.pipe.db.photos_of(w.a, mine, 2), c.execute('INSERT INTO public.person_group (id, "clusterGroupId") SELECT %s, "clusterGroupId" FROM public."user" WHERE id=%s RETURNING id', (uuid4(), w.a)).fetchone()[0]
    c.execute('INSERT INTO public.person ("ownerId", "personGroupId", name) VALUES (%s,%s,\'\')', (w.a, own))
    for a in both:
        f = c.execute('INSERT INTO public.asset_face (id, "assetId", "ownerId", "personGroupId", "assetVisibility") VALUES (%s,%s,%s,%s,\'timeline\') RETURNING id', (uuid4(), a, w.a, own)).fetchone()[0]
        c.execute('INSERT INTO public.face_search ("faceId", embedding) VALUES (%s,%s::real[]::halfvec)', (f, [float(x) for x in face(9)]))
    site.post("company", {"face": [str(w.b), str(leo)], "name": "Leo Park", "email": "leo@example.org"})
    site.post("company", {"face": [str(w.a), str(own)], "with": [str(w.b), str(leo)], "name": "Leo Park"})
    got = site.post("person", {"id": str(mine)})
    assert (got["name"], got["count"], got["user"], got["contact"]) == ("Aunt Mia", 6, None, None) and got["years"] == {"2023": 6}
    assert [(p["name"], p["photos"], p["trips"]) for p in got["people"]] == [("Leo Park", 2, 1)]
    t, = got["trips"]
    assert (t["id"], t["photos"], t["took"], t["people"]) == (w.trip, 6, False, [got["people"][0]["id"]]) and t["picture"]
    assert t["with"] == {got["people"][0]["id"]: 2} and site.post("photos", {"faces": [str(mine), str(leo)], "trip": w.trip})["of"] == 2, "a dot tells as many photos as open"
    assert got["places"][0]["name"] == "Faraway" and got["first"] == got["last"]
    other = site.post("person", {"id": got["people"][0]["id"]})
    assert other["name"] == "Leo Park" and other["contacts"][0]["id"] == other["contact"] and other["count"] == 8 and len(other["also"]) == 2
    of = lambda **x: site.post("photos", x)
    assert of(faces=[str(mine), str(leo)])["of"] == 2 and {p["id"] for p in of(faces=[str(mine), str(leo)])["photos"]} == {str(a) for a in both}
    assert of(faces=[str(leo)], trip=w.trip)["of"] == 8 and site.post("spots", {"faces": [str(mine)]})["photos"] == 6
    # What was held back shows nowhere.
    c.execute("UPDATE almanac.moment_asset SET left_out='maybe private' WHERE asset_id=%s", (both[0],))
    fresh = Site(w.pipe, w.a)
    assert fresh.post("person", {"id": str(mine)})["count"] == 5 and fresh.post("photos", {"faces": [str(mine), str(leo)]})["of"] == 1


def test_the_page_leads_to_immich_only_for_a_face_of_ones_own(trip):
    w, site, mine, leo = trip
    site.address = lambda: "https://photos.example.org"
    assert site.post("person", {"id": str(mine)})["immich"] == f"https://photos.example.org/people/{mine}"
    assert site.post("person", {"id": str(leo)})["immich"] is None
    assert guests.FEW == 2 and UUID(site.post("person", {"id": str(leo)})["person"]) == leo


def test_an_address_is_kept_with_a_face_that_is_named_in_another_library_only(trip):
    w, site, mine, leo = trip
    keep = lambda: site.post("contact", {"name": "Leo Park", "email": "leo@example.org", "owner": str(w.b), "person": str(leo)})["contacts"]
    w.conn.execute("DELETE FROM almanac.face_name WHERE person=%s", (leo,))
    with pytest.raises(ValueError, match="no name yet"):
        keep()
    who = uuid4()
    w.conn.execute("INSERT INTO almanac.face_name (owner_id, person, who, name) VALUES (%s,%s,%s,'Leo Park')", (w.b, leo, who))
    assert keep()[0]["person"] == str(leo)
    assert next(p for p in site.post("company", {"trip": w.trip})["people"] if p["person"] == str(leo))["contact"], "known on every trip from now on"
