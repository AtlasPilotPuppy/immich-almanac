"""Albums of theirs linked to a trip, and words that can be put back."""
from uuid import UUID, uuid4

import pytest

from almanac import linked
from almanac.web import Site

from test_pipeline import world  # noqa: F401


@pytest.fixture
def trip(world):  # noqa: F811
    world.consent(world.a, world.b)
    world.pipe.build(world.group(), 0)
    tid = world.pipe.trips(world.group().members, "partners")[0]["id"]
    photos = [a for a, in world.conn.execute("SELECT a.asset_id FROM almanac.trip_moment x JOIN almanac.moment_asset a ON a.moment_id = x.moment_id WHERE x.trip_id=%s ORDER BY 1", (tid,))]

    def album(name, ids, *who):
        i = uuid4()
        world.conn.execute('INSERT INTO public.album (id, "albumName", description) VALUES (%s,%s,\'\')', (i, name))
        for n, u in enumerate(who):
            world.conn.execute('INSERT INTO public.album_user ("albumId", "userId", role) VALUES (%s,%s,%s)', (i, u, "editor" if n else "owner"))
        for a in ids:
            world.conn.execute('INSERT INTO public.album_asset ("albumId", "assetId") VALUES (%s,%s)', (i, a))
        return i
    return world, tid, photos, album


def test_an_album_is_linked_by_a_click_and_its_name_reaches_the_writers(trip):
    world, tid, photos, album = trip
    small, both = album("Our party", photos[:2], world.a), album("The lake", photos[:2], world.a, world.b)
    site, other = Site(world.pipe, world.a), Site(world.pipe, world.b)
    names = lambda s: {x["name"]: x["linked"] for x in s.post("albums", {"trip": tid})["albums"]}
    assert names(site) == {"Our party": False, "The lake": False} and names(other) == {"The lake": False}, "too few photos to be sure, and only what one can open"
    from almanac import compose
    before = world.pipe.conn.execute("SELECT title FROM almanac.trip WHERE id=%s", (tid,)).fetchone()
    site.post("albums", {"trip": tid, "album": str(small), "linked": True})
    assert names(site)["Our party"] and names(other)["Our party"], "whoever is on the trip sees what was linked"
    assert world.pipe.conn.execute("SELECT title FROM almanac.trip WHERE id=%s", (tid,)).fetchone() == before, "never its name"
    c = compose.Composer(world.pipe)
    c.members, c.names, c.signs = list(world.group().members), True, True
    assert {n for n, *_ in c._albums(tid, {})[0]} == {"Our party"}
    other.post("albums", {"trip": tid, "album": str(small), "linked": False})
    assert not c._albums(tid, {})[0] and "Our party" not in names(other)
    with pytest.raises(ValueError):
        other.post("albums", {"trip": tid, "album": str(album("Secret", photos[:1], world.a)), "linked": True})
    assert both


def test_one_that_is_clearly_about_the_trip_is_linked_until_somebody_says_no(trip):
    world, tid, photos, album = trip
    day = linked.days(world.conn, tid)
    first = [a for a in photos if day[a] == min(day.values())][:8]
    assert len(first) >= linked.FEW
    i = album("First day", first, world.a, world.b)
    assert [(x["linked"], x["itself"]) for x in linked.shown(world.pipe, tid, world.a)] == [(True, True)]
    linked.say(world.pipe, tid, world.a, i, False)
    assert not linked.shown(world.pipe, tid, world.a)[0]["linked"]
    # A journey that is cut anew has another id; what was said about the album still counts.
    world.conn.execute("UPDATE almanac.trip_album SET trip_id='gone'")
    assert linked.said(world.conn, tid) == {i: False}


def test_words_that_were_replaced_can_be_put_back(trip):
    world, tid, *_ = trip
    site = Site(world.pipe, world.a)
    auto = world.pipe.trip(tid)["title"]
    say = lambda title, text: site.post("trip", {"id": tid, "action": "save", "title": title, "description": text})
    say("A good name", "And a text")
    say("A good name", "And a text")
    say("Oops", "")
    was = site.post("words", {"trip": tid})["words"]
    assert [(w["title"], w["by"]) for w in was] == [("A good name", str(world.a)), (auto, None)] and was[0]["description"] == "And a text"
    say(was[0]["title"], was[0]["description"])
    assert world.pipe.trip(tid)["title"] == "A good name"
    with pytest.raises(ValueError):
        Site(world.pipe, UUID(int=9)).post("words", {"trip": tid})


def test_a_person_says_what_a_day_was(trip):
    from almanac import compose
    world, tid, *_ = trip
    world.conn.execute("UPDATE almanac.trip SET last_day=first_day WHERE id=%s", (tid,))
    on, = world.conn.execute("SELECT first_day FROM almanac.trip WHERE id=%s", (tid,)).fetchone()
    site, other = Site(world.pipe, world.a), Site(world.pipe, world.b)
    assert site.post("day", {"trip": tid})["name"] is None
    assert site.post("day", {"trip": tid, "name": " Our  feast "})["name"] == "Our feast" and other.post("day", {"trip": tid})["name"] == "Our feast"
    assert compose.named_days(world.conn, [world.stranger], [on]) == {}, "only those who were on the trip say what it was"
    assert site.post("day", {"trip": tid, "name": None})["name"] is None


def test_somebody_who_was_not_there_reads_and_says_nothing(trip):
    world, tid, *_ = trip
    world.conn.execute("UPDATE almanac.trip SET last_day=first_day WHERE id=%s", (tid,))
    other = Site(world.pipe, world.stranger)
    assert any(world.stranger in g.members for g in other.groups), "with a library of their own"
    for path, body in (("words", {}), ("albums", {}), ("day", {}), ("day", {"name": "Mine"})):
        with pytest.raises(ValueError):
            other.post(path, {"trip": tid, **body})


def test_a_link_of_a_journey_that_is_gone_counts_for_the_same_people_only(trip):
    world, tid, *_ = trip
    album = uuid4()
    members, = world.conn.execute("SELECT members FROM almanac.trip WHERE id=%s", (tid,)).fetchone()
    say = lambda who: world.conn.execute("INSERT INTO almanac.trip_album (trip_id, album_id, linked, said_by, members) VALUES ('gone', %s, true, %s, %s) ON CONFLICT (trip_id, album_id) DO UPDATE SET members=excluded.members", (album, who[0], who))
    say([world.stranger])
    assert album not in linked.said(world.conn, tid)
    say(members)
    assert linked.said(world.conn, tid)[album]
