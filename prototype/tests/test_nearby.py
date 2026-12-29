"""Big moments at home: two signs together, and only for those who were there."""
from datetime import date

import numpy as np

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
