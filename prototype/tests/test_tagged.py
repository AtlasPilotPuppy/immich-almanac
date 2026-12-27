"""Whom Immich does not tell apart: named by hand on a photo, and
from then on there like everybody else."""
from dataclasses import replace
from uuid import uuid4

import pytest

from almanac import people, tagged
from almanac.web import Site

from test_people import face, two  # noqa: F401
from test_person import trip  # noqa: F401
from test_pipeline import FAR, world  # noqa: F401


@pytest.fixture
def rare(trip):  # noqa: F811
    """Somebody on three photos, one of them in the other library, and Immich made no person of them. And a passer-by."""
    w, site, mine, leo = trip
    c, look, w.faces = w.conn, face(40), []
    held = [a for a, in c.execute("SELECT a.asset_id FROM almanac.trip_moment x JOIN almanac.moment_asset a ON a.moment_id=x.moment_id WHERE x.trip_id=%s AND a.left_out IS NULL ORDER BY 1", (w.trip,))]
    owner = dict(c.execute('SELECT id, "ownerId" FROM public.asset'))
    his = [a for a in held if owner[a] == w.a][:3]
    theirs = [a for a in held if owner[a] == w.b][:1]
    for n, (a, v, top) in enumerate([(his[0], look, 40), (his[1], face(41, look), 30), (theirs[0], face(42, look), 25), (his[2], face(99), 3)]):
        f = uuid4()
        c.execute('INSERT INTO public.asset_face (id, "assetId", "ownerId", "assetVisibility", "imageWidth", "imageHeight", "boundingBoxX1", "boundingBoxY1", "boundingBoxX2", "boundingBoxY2") VALUES (%s,%s,%s,\'timeline\',100,100,10,10,30,%s)', (f, a, owner[a], 10 + top))
        c.execute('INSERT INTO public.face_search ("faceId", embedding) VALUES (%s,%s::real[]::halfvec)', (f, [float(x) for x in v]))
        w.faces.append((f, a))
    return w, site


def on_trip(site, w):
    return site.post("company", {"trip": w.trip})


def test_a_face_immich_made_nobody_of_is_asked_about_once_and_named_everywhere(rare):
    w, site = rare
    (x,) = on_trip(site, w)["loose"]
    assert x["face"] == str(w.faces[0][0]) and x["photos"] == 3 and set(x["faces"]) == {str(f) for f, _ in w.faces[:3]}, "the passer-by is not asked about"
    site.post("who", {"trip": w.trip, "faces": x["faces"], "name": "Rob Hill", "email": "rob@example.org"})
    d = on_trip(site, w)
    row = next(p for p in d["people"] if p["name"] == "Rob Hill")
    assert row["photos"] == 3 and not d["loose"] and d["contacts"][0]["id"] == row["contact"], "with their address, to share the album"
    page = site.post("person", {"id": row["person"]})
    assert page["immich"] is None, "Immich has no page about them"
    assert page["count"] == 3 and page["hand"] == [row["owner"], row["person"]] and len(page["trips"]) == 1
    got = site.post("photos", {"faces": [row["person"]], "look": True})
    assert {p["face"] for p in got["photos"]} == set(x["faces"])
    assert {n for *_, n in w.pipe.db.named_faces(w.a, w.pipe.settings.date_floor)} >= {"Rob Hill"}, "the texts may call them by name"
    people.refresh(w.pipe)
    assert next(p for p in on_trip(site, w)["people"] if p["name"] == "Rob Hill")["photos"] == 3
    site.post("who", {"rename": page["hand"], "name": "Robert Hill"})
    assert any(p["name"] == "Robert Hill" for p in on_trip(site, w)["people"])


def test_somebody_is_added_to_a_photo_without_a_face_and_taken_off_again(rare):
    w, site = rare
    photo = str(w.faces[3][1])
    got = site.post("who", {"photo": photo, "name": "Aunt Mia"})["faces"]
    mia = next(f for f in got if f["name"] == "Aunt Mia")
    assert mia["box"] is None and mia["hand"] and mia["undo"]
    assert len([p for p in on_trip(site, w)["people"] if p["name"] == "Aunt Mia"]) == 1, "the one who has this name already, not a second one"
    assert not w.conn.execute("SELECT 1 FROM almanac.somebody").fetchone()
    got = site.post("who", {"photo": photo, "name": "Zed"})["faces"]
    zed = next(f for f in got if f["name"] == "Zed")
    left = site.post("who", {"photo": photo, "remove": [zed["owner"], zed["person"]]})["faces"]
    assert "Zed" not in {f["name"] for f in left} and not w.conn.execute("SELECT 1 FROM almanac.somebody").fetchone(), "nothing is kept of somebody on no photo"


def test_one_face_is_named_and_the_others_are_asked_about(rare):
    w, site = rare
    (one, photo), (two_, _), (three, _), _ = w.faces
    got = site.post("who", {"photo": str(photo), "trip": w.trip, "faces": [str(one)], "name": "Rob"})
    assert set(got["alike"]) == {str(two_), str(three)} and next(f for f in got["faces"] if f["face"] == str(one))["name"] == "Rob"
    rob = next(f for f in got["faces"] if f["name"] == "Rob")
    site.post("who", {"trip": w.trip, "faces": got["alike"], "with": [rob["owner"], rob["person"]]})
    assert next(p for p in on_trip(site, w)["people"] if p["name"] == "Rob")["photos"] == 3
    with pytest.raises(ValueError, match="mail address"):
        site.post("who", {"faces": [str(w.faces[3][0])], "name": "X", "email": "no"})


def test_whom_immich_tells_apart_later_is_the_same_person(rare):
    w, site = rare
    faces = [str(f) for f, _ in w.faces[:3]]
    site.post("who", {"faces": faces, "name": "Rob"})
    group, = w.conn.execute('INSERT INTO public.person_group (id, "clusterGroupId") SELECT %s, "clusterGroupId" FROM public."user" WHERE id=%s RETURNING id', (uuid4(), w.a)).fetchone()
    w.conn.execute('INSERT INTO public.person ("ownerId", "personGroupId", name, "thumbnailPath") VALUES (%s,%s,\'\',\'/x.jpg\')', (w.a, group))
    w.conn.execute('UPDATE public.asset_face SET "personGroupId"=%s WHERE id = ANY(%s::uuid[]) AND "ownerId"=%s', (group, faces, w.a))
    people.refresh(w.pipe)
    d = on_trip(site, w)
    assert [p["photos"] for p in d["people"] if p["name"] == "Rob"] == [3] and not any(x["person"] == str(group) for x in d["unnamed"])


def test_what_others_said_and_whom_they_named_is_theirs(rare):
    w, site = rare
    other, (one, photo), (three, theirs) = Site(w.pipe, w.b), w.faces[0], w.faces[2]
    joins = lambda yes: setattr(w.pipe, "settings", replace(w.pipe.settings, join_faces=yes))
    joins(False)
    with pytest.raises(ValueError, match="only the person whose photos"):
        other.post("who", {"faces": [str(one)], "name": "Rob"})
    assert not next(f for f in other.post("who", {"photo": str(photo)})["faces"] if f["face"] == str(one))["may"]
    site.post("who", {"faces": [str(one)], "name": "Rob"})
    joins(True)
    with pytest.raises(ValueError, match="somebody else said"):
        other.post("who", {"faces": [str(one)], "name": "Eve", "other": True})
    rob = next(f for f in other.post("who", {"photo": str(photo)})["faces"] if f["name"] == "Rob")
    other.post("who", {"faces": [str(three)], "with": [rob["owner"], rob["person"]]})
    with pytest.raises(ValueError, match="named first"):  # having tagged them once does not make them one's own
        other.post("who", {"rename": [rob["owner"], rob["person"]], "name": "Eve"})
    assert other.post("person", {"id": rob["person"]})["hand"] is None
    # On a photo outside of all that somebody can see, faces stay without a name, and nothing is said of who is alike.
    hidden = tagged.on(w.pipe, w.b, photo)["faces"]
    assert "Rob" not in {f["name"] for f in hidden} and not any(f["may"] for f in hidden if f["face"] == str(one))
    assert all(x["like"] is None for x in tagged.loose(w.pipe, w.b, {photo, w.faces[1][1]}, [w.a]))


def test_a_later_person_of_immich_is_joined_only_if_its_owner_lets_others(rare):
    w, site = rare
    w.pipe.settings = replace(w.pipe.settings, join_faces=True)
    Site(w.pipe, w.b).post("who", {"faces": [str(w.faces[0][0])], "name": "Rob"})
    group = uuid4()
    w.conn.execute('INSERT INTO public.person_group (id, "clusterGroupId") SELECT %s, "clusterGroupId" FROM public."user" WHERE id=%s', (group, w.a))
    w.conn.execute('INSERT INTO public.person ("ownerId", "personGroupId", name, "thumbnailPath") VALUES (%s,%s,\'\',\'/x.jpg\')', (w.a, group))
    w.conn.execute('UPDATE public.asset_face SET "personGroupId"=%s WHERE id=%s', (group, w.faces[0][0]))
    assert tagged.looks(w.pipe)[1]
    w.pipe.settings = replace(w.pipe.settings, join_faces=False)
    assert not tagged.looks(w.pipe)[1]


def test_nobody_tags_photos_they_cannot_open(rare):
    w, site = rare
    stranger = Site(w.pipe, w.make.user())
    for body in ({"photo": str(w.faces[0][1])}, {"photo": str(w.faces[0][1]), "name": "Eve"}, {"faces": [str(w.faces[0][0])], "name": "Eve"}):
        with pytest.raises(ValueError, match="open"):
            stranger.post("who", body)
    assert stranger.picture(f"cut/{w.faces[0][0]}.jpg") is None
    assert not w.conn.execute("SELECT 1 FROM almanac.photo_person").fetchone()
