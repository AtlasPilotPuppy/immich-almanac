"""The map, and who was where when: only what somebody may open, and nothing but map tiles from outside."""
from datetime import timedelta
from uuid import UUID

import httpx
import pytest

from almanac import where
from almanac.web import Site
from almanac.web.tiles import Tiles

from test_pipeline import world  # noqa: F401


def test_the_map_shows_only_what_a_person_can_open(world):  # noqa: F811
    world.pipe.build(world.group(), 0)
    mine, theirs = where.Library(world.pipe, world.a), where.Library(world.pipe, world.stranger)
    assert set(mine.id) == world.pipe.db.visible_to(world.a, list(mine.id)) and mine.id
    assert not set(mine.id) & set(theirs.id)
    ids = [a for a, in world.conn.execute("SELECT id FROM public.asset")]
    assert set(theirs.id) == world.pipe.db.visible_to(world.stranger, ids)
    site = Site(world.pipe, world.a)
    got = site.post("spots", {})
    assert sum(p[2] for p in got["points"]) == got["photos"] > 0
    lat, lon, n = got["points"][0]
    near = site.post("photos", {"box": [lon - .006, lat - .006, lon + .006, lat + .006]})
    assert near["of"] == n and site.post("photos", {"box": [lon + 40, -1, lon + 41, 1]})["of"] == 0


def test_what_is_held_back_is_not_on_the_map_and_has_no_picture_there(world):  # noqa: F811
    world.pipe.build(world.group(), 0)
    site, a = Site(world.pipe, world.a), where.Library(world.pipe, world.a).id[0]
    world.conn.execute("UPDATE almanac.moment_asset SET left_out='maybe private' WHERE asset_id=%s", (a,))
    assert str(a) not in {p["id"] for p in site.post("photos", {})["photos"]}
    assert site.picture(f"spot/{a}.jpg") is None and site.picture(f"spotted/{a}.jpg") is None
    assert Site(world.pipe, world.stranger).picture(f"spot/{where.Library(world.pipe, world.a).id[1]}.jpg") is None
    with pytest.raises(ValueError):
        site.post("photos", {"kind": "out"})


def test_a_trip_tells_who_was_there_and_its_places_in_order(world):  # noqa: F811
    world.pipe.build(world.group(), 0)
    got = Site(world.pipe, world.a).journeys()
    trip = got["trips"][0]
    assert {str(world.a), str(world.b)} <= set(trip["people"]) and trip["stops"]
    assert [s["first"] for s in trip["stops"]] == sorted(s["first"] for s in trip["stops"]) and all(s["name"] for s in trip["stops"])
    assert not Site(world.pipe, world.stranger).journeys()["trips"]


def test_stops_join_what_is_close_and_skip_what_was_only_passed():
    from datetime import datetime
    t = datetime(2025, 5, 1, 9)
    at = lambda h, lat, city, n: [(t + timedelta(hours=h, minutes=k), lat, 7.0, city, "X") for k in range(n)]
    got = where._stops(at(0, 45.0, "A", 5) + at(5, 45.05, "A", 5) + at(9, 46.0, "Way", 1) + at(30, 47.0, "B", 6))
    assert [(s["name"], s["photos"]) for s in got] == [("A, X", 10), ("B, X", 6)] and got[1]["first"] == "2025-05-02"


def test_the_nearest_town_names_what_immich_left_open(world):  # noqa: F811
    world.conn.execute("DELETE FROM public.geodata_places WHERE id < 0")
    world.conn.execute('INSERT INTO public.geodata_places (id, name, longitude, latitude, "countryCode", "modificationDate") VALUES (-1, \'Far Camp\', -170.0, -80.0, \'AQ\', now())')
    try:
        assert world.pipe.db.towns([(-80.1, -170.0), (-60.0, -170.0)]) == ["Far Camp", None] and world.pipe.db.towns([]) == []
    finally:
        world.conn.execute("DELETE FROM public.geodata_places WHERE id < 0")


def test_the_server_asks_the_map_service_only_for_maps_and_once(tmp_path):
    asked = []

    def service(r):
        asked.append(r)
        if r.url.path == "/planet":
            return httpx.Response(200, json={"tiles": ["https://maps.example/planet/x/{z}/{x}/{y}.pbf"]})
        return httpx.Response(302, headers={"location": "http://169.254.169.254/"}) if "/9/" in r.url.path else httpx.Response(200, content=b"tile")
    t = Tiles("https://maps.example/", tmp_path / "map", httpx.Client(transport=httpx.MockTransport(service)))
    assert b'"/api/map/planet/x/{z}/{x}/{y}.pbf"' in t.get("planet")[1]
    assert t.get("planet/20261220_x/4/8/5.pbf") == t.get("planet/20261220_x/4/8/5.pbf") == ("application/x-protobuf", b"tile") and len(asked) == 2
    for bad in ("", "../etc/passwd", "planet/../secret", "planet/x/4/8/5.pbf?u=1", "http://other.example/planet", "styles/other", "//other.example", "planet/x/4/8/5.pbf\n"):
        assert t.get(bad) is None
    assert len(asked) == 2 and t.get("planet/x/9/1/1.pbf") is None and len(asked) == 3, "never sent on to another address"
    assert not any(h in asked[0].headers for h in ("cookie", "referer", "authorization"))
    assert Tiles("", tmp_path).get("planet") is None


def test_an_old_copy_stands_in_while_the_service_is_away(tmp_path):
    import os
    up = [True]
    t = Tiles("https://maps.example", tmp_path, httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200 if up[0] else 503, content=b"x"))))
    t.get("planet/x/1/1/1.pbf")
    up[0] = False
    for f in tmp_path.iterdir():
        os.utime(f, (0, 0))
    assert t.get("planet/x/1/1/1.pbf")[1] == b"x" and t.get("planet/x/1/1/0.pbf") is None


def test_a_town_nearby_is_told_only_where_nothing_is_written_yet(world):  # noqa: F811
    world.pipe.build(world.group(), 0)
    tid = world.pipe.trips(world.group().members, "partners")[0]["id"]
    m = world.conn.execute("SELECT m.id FROM almanac.moment m JOIN almanac.trip_moment x ON x.moment_id = m.id WHERE x.trip_id=%s AND m.context->'spot' <> 'null' ORDER BY m.starts_at LIMIT 1", (tid,)).fetchone()[0]
    world.conn.execute('UPDATE public.asset_exif SET city=NULL, state=NULL, country=NULL')
    lat, lon = world.conn.execute("SELECT (context->'spot'->>0)::float, (context->'spot'->>1)::float FROM almanac.moment WHERE id=%s", (m,)).fetchone()
    world.conn.execute('INSERT INTO public.geodata_places (id, name, longitude, latitude, "countryCode", "modificationDate") VALUES (-2, \'Hamlet\', %s, %s, \'XX\', now())', (lon, lat))
    towns = lambda: world.conn.execute("SELECT context->'towns' FROM almanac.moment WHERE id=%s", (m,)).fetchone()[0]
    try:
        world.pipe._libraries.clear()
        world.pipe.build_moments(world.conn.execute("SELECT owner_id FROM almanac.moment WHERE id=%s", (m,)).fetchone()[0])
        assert towns() == ["near Hamlet"]
        world.conn.execute("INSERT INTO almanac.caption (id, trip_id, part_id, kind, position, moments, photos, owners, builds_on, card, people) VALUES ('c',%s,%s,'occasion',0,ARRAY[%s],'{}','{}','{}','{}','{}')", (tid, tid, m))
        world.conn.execute("INSERT INTO almanac.caption_text (caption_id, variant, answer) VALUES ('c','m','{}')")
        world.pipe._libraries.clear()
        world.pipe.build_moments(world.conn.execute("SELECT owner_id FROM almanac.moment WHERE id=%s", (m,)).fetchone()[0])
        assert towns() == [], "a new fact would have a text that stands written again"
    finally:
        world.conn.execute("DELETE FROM public.geodata_places WHERE id < 0")


def test_a_trip_gives_away_no_place_of_a_photo_somebody_cannot_open(world):  # noqa: F811
    world.pipe.build(world.group(), 0)
    site = Site(world.pipe, world.a)
    seen = lambda: [s for t in site.journeys()["trips"] for s in t["stops"]]
    tid = site.journeys()["trips"][0]["id"]
    hidden = world.photo(world.stranger, 2, (-45.0, 170.0), "Secret", "S")
    before = seen()
    world.conn.execute("INSERT INTO almanac.trip_asset (trip_id, asset_id, position) VALUES (%s,%s,999)", (tid, hidden))
    assert not world.pipe.db.visible_to(world.a, [hidden]) and seen() == before
    ids = [a for a, in world.conn.execute("SELECT asset_id FROM almanac.trip_asset WHERE trip_id=%s", (tid,))]
    world.conn.execute("UPDATE almanac.moment_asset SET left_out='maybe private' WHERE asset_id = ANY(%s)", (ids,))
    assert not [s for t in site.journeys()["trips"] if t["id"] == tid for s in t["stops"]]


def test_everybody_chooses_their_own_views(world):  # noqa: F811
    a, b = Site(world.pipe, world.a), Site(world.pipe, world.b)
    usual = a.journeys()["views"]
    assert "lines" in usual and "rows" not in usual
    assert a.post("views", {"views": ["rows", "weeks"]})["views"] == ["weeks", "rows"] == a.journeys()["views"] and b.journeys()["views"] == usual
    a.post("profile", {})
    assert a.journeys()["views"] == ["weeks", "rows"], "saving the page about oneself keeps them"
    assert a.state()["ties"] == "rows" and a.post("views", {"ties": "grid"}) == {"views": ["weeks", "rows"], "ties": "grid"}
    a.post("profile", {})
    assert (a.state()["ties"], b.state()["ties"]) == ("grid", "rows"), "each their own, and kept"
    with pytest.raises(ValueError):
        a.post("views", {"ties": "else"})
    assert a.post("views", {"views": []})["views"] == [] and a.post("views", {"views": None})["views"] == usual
    with pytest.raises(ValueError):
        a.post("views", {"views": ["else"]})


def test_without_the_right_to_read_the_list_of_places_only_the_names_are_missing():
    from types import SimpleNamespace as Fake

    import psycopg

    from almanac.source.db import ImmichDB

    def refuse(*_):
        raise psycopg.errors.InsufficientPrivilege("permission denied for table geodata_places")
    assert ImmichDB.towns(Fake(conn=Fake(execute=refuse)), [(1.0, 2.0), (3.0, 4.0)]) == [None, None]
