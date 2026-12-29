"""Big moments at home: two signs together, and only for those who were there."""
from datetime import date

import numpy as np

from almanac import compose
from almanac.moments import describe, nearby
from almanac.moments.timeline import DAY, NIGHT, fill
from almanac.moments.trips import Photos

HOME = (40.0, -100.0)


def person(*days, place=HOME):
    """days: (day, hour, photos), after forty days at home with two photos each."""
    when = np.array(sorted([d * DAY + NIGHT + h * 3600 for d in range(40) for h in (1, 9)] + [d * DAY + NIGHT + h * 3600 + 60 * k for d, h, n in days for k in range(n)]), float)
    spot = np.array([place] * len(when), float)
    return Photos({"id": [f"{place[0]}-{i}" for i in range(len(when))]}, when, spot, fill(when, spot), ((when - NIGHT) // DAY).astype(int))


def on(p, d):
    return [p.rows["id"][i] for i in np.flatnonzero(p.day == d)]


def find(libraries, least=2, taken=(), names=None, looks=None, birthdays=None, albums=()):
    return nearby.find(libraries, set(taken), least, names or {}, looks or {}, birthdays or {}, albums)


def test_a_busy_day_alone_is_no_moment_but_a_busy_celebration_is():
    a = person((50, 3, 30))
    assert find({"a": a}) == [] and len(find({"a": a}, least=1)) == 1
    trip, = find({"a": a}, looks={x: ("celebration/wedding", None) for x in on(a, 50)[:12]})
    assert trip.signs == {"many": 30, "feast": "celebration/wedding"} and (trip.first, trip.last, len(trip.photos)) == (50, 50, 30)
    assert find({"a": a}, looks={x: ("celebration/wedding", None) for x in on(a, 50)[:3]}) == [], "three photos do not make the day one"
    assert find({"a": a}, looks={x: ("celebration/wedding", None) for x in on(a, 50)}, taken={("a", 50)}) == [], "that day is of a trip"


def test_a_birthday_counts_only_with_that_person_in_the_photos():
    a, day = person((50, 3, 12)), date(1970, 1, 1).toordinal() + 50
    d = date.fromordinal(day)
    born = {(d.month, d.day): {"mia"}}
    assert find({"a": a}, birthdays=born) == []
    trip, = find({"a": a}, birthdays=born, names={x: {"mia"} for x in on(a, 50)[:4]})
    assert trip.signs["birthday"] == ["mia"]


def test_people_share_a_moment_only_if_they_were_there_together():
    a, b, far = person((50, 3, 25)), person((50, 3, 25), place=(40.01, -100.0)), person((50, 3, 25), place=(45.0, -100.0))
    trip, = find({"a": a, "b": b, "c": far})
    assert set(trip.travellers) == {"a", "b"} and trip.signs["both"] and {o for o, _ in trip.photos} == {"a", "b"}
    assert find({"a": a, "b": person((50, 9, 25), place=(40.01, -100.0))}) == [], "the same place at another hour"


def test_what_was_left_out_does_not_count():
    a = person((50, 3, 12))
    a.left_out = {x: "document" for x in on(a, 50)[:5]}
    assert find({"a": a}, least=1) == []


def test_visitors_are_those_who_are_seldom_there():
    a = person((50, 3, 25))
    names = {x: {"ann", "bo", "me"} for x in on(a, 50)} | {x: {"me"} for d in range(40) for x in on(a, d)}
    trip, = find({"a": a}, names=names)
    assert trip.signs["visitors"] == 2


def test_the_name_says_only_what_is_certain():
    f = {"towns": [(1, "Springfield")]}
    say = lambda why, people=(): describe.near(why, list(people), f, {})
    assert describe.near({"many": 30}, [], {**f, "towns": []}, {}, placed=False) == "A big day", "where it was is not known"
    assert say({"birthday": ["mia"], "many": 30}) == "Mia’s birthday" and say({"kept": "Diwali"}) == "Diwali"
    assert say({"feast": "celebration/wedding", "many": 30}, ["Ann", "Bo"]) == "With Ann and Bo" and say({"many": 30}) == "A big day in Springfield"
    assert "mia" not in " ".join(describe.signs({"birthday": ["mia"], "many": 9}, {}, guest=True)).casefold()


def test_a_day_of_house_work_is_no_moment():
    a, b = person((50, 3, 25)), person((50, 3, 25), place=(40.01, -100.0))
    assert len(find({"a": a, "b": b})) == 1
    assert nearby.find({"a": a, "b": b}, set(), 2, {}, {}, {}, chores=set(on(a, 50) + on(b, 50))) == []


def nowhere(*days, looks=None, scans=()):
    """days: (day, photos). Nothing says where they were. looks: {day: direction in which its photos look}."""
    p = person(*((d, 3, n) for d, n in days))
    p.own_place = p.own_place.copy()
    p.own_place[p.day >= 40] = np.nan
    p.place = np.where(p.day[:, None] >= 40, np.nan, p.place)
    at = np.array([(looks or {}).get(int(d), 0.0) for d in p.day])
    p.vecs = np.stack([np.cos(at), np.sin(at)], 1).astype(np.float32)
    p.scans = {a for d in scans for a in on(p, d)}
    return p


def test_days_in_a_row_without_a_place_belong_together_if_they_look_alike():
    p = nowhere((50, 15), (51, 12), (52, 20), (53, 4), (60, 15), (61, 15), looks={52: 0.3, 61: 1.4})
    trip, = nearby.gathered({"a": p}, set(), set())
    assert (trip.first, trip.last, len(trip.photos), trip.signs) == (50, 52, 47, {"days": 3}), "day 53 has too few, and 61 looks like something else"
    assert nearby.gathered({"a": p}, {("a", 51)}, set()) == [], "a day of a trip is not taken from it"
    assert nearby.gathered({"a": person((50, 3, 15), (51, 3, 15))}, set(), set()) == [], "where a place is known, it decides"


def test_an_album_of_old_scans_is_one_thing_and_what_is_left_of_that_date_another():
    p = nowhere((50, 60), scans=[50])
    ids = on(p, 50)
    albums = [("School", set(ids[:20])), ("Wedding", set(ids[20:26])), ("The same", set(ids[1:19])), ("Everything", set(p.rows["id"]) | {f"x{n}" for n in range(200)})]
    some = nearby.gathered({"a": p}, set(), set(), albums)
    assert [(len(t.photos), t.signs) for t in some] == [(20, {"album": True, "scans": 20}), (6, {"album": True, "scans": 6})]
    p.left_out = dict.fromkeys(ids[8:20], "maybe private")
    assert [len(t.photos) for t in nearby.gathered({"a": p}, set(), set(), albums[:2])] == [8, 6], "what is held back does not count against an album"
    p.left_out = {}
    used = {ids_ for t in some for ids_ in (p.rows["id"][i] for _, i in t.photos)}
    rest, = nearby.find({"a": p}, set(), 1, {}, {}, {}, used=used)
    assert len(rest.photos) == 34 and not used & {p.rows["id"][i] for _, i in rest.photos}


def test_nothing_is_claimed_about_where_or_when_if_it_is_not_known():
    f = {"towns": []}
    assert describe.near({"days": 3}, [], f, {}) == "A few days in a row" and describe.near({"scans": 9, "album": True}, [], f, {}) == "Old photographs"
    assert describe.signs({"days": 3}, {}) == ["3 days in a row with photos that look alike"] and "scanned" in describe.signs({"scans": 9, "album": True}, {})[0]
    assert "whether it was a trip is not known" in compose._nowhere({"near": {"days": 3}, "stops": []}) and compose._nowhere({"near": {"many": 30}, "stops": [1]}) is None
    assert compose._nowhere({"near": {"scans": 9}, "stops": [1]}) == "an album of old photographs" and "1990" in compose._about(date(1990, 7, 1)) and "July" not in compose._about(date(1990, 7, 1))
