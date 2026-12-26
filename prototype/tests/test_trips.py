import numpy as np

from almanac.moments import chapters, describe, trips
from almanac.moments.timeline import DAY, NIGHT


def person(*spots):
    """spots: (day, hour, lat, lon)"""
    when = np.array([d * DAY + NIGHT + h * 3600 for d, h, *_ in spots], float)
    place = np.array([s[2:] for s in spots], float)
    ids = [f"{id(spots)}-{n}" for n in range(len(spots))]
    return trips.Photos({"id": ids}, when, place, place, ((when - NIGHT) // DAY).astype(int))


HOME = [(d, 1, 40.0, -100.0) for d in range(30)]


def test_a_drive_together_is_one_trip_though_the_days_middles_differ():
    a = person(*HOME, (30, 2, 42, -100), (30, 3, 42, -100), (30, 9, 45, -100), (31, 2, 45, -100), (31, 9, 48, -100), (31, 10, 48, -100))
    b = person(*HOME, (30, 2, 42, -100), (30, 9, 45, -100), (30, 10, 45, -100), (31, 2, 45, -100), (31, 3, 45, -100), (31, 9, 48, -100))
    assert len(trips.together({"a": a, "b": b})) == 1


def test_meeting_on_one_day_does_not_join_two_journeys():
    a = person(*HOME, (30, 2, 42, -100), *((d, h, 60, 20) for d in range(31, 41) for h in (2, 3)))
    b = person(*HOME, (30, 2, 42, -100), *((30, h, 44, -100) for h in (3, 4, 5)), *((d, 3, 44, -100) for d in range(31, 36)))
    assert len(trips.together({"a": a, "b": b})) == 2


def test_a_decision_follows_its_trip_and_nothing_else():
    old = {"kept": set(range(20)), "refused": set(range(100, 110))}
    # The trip was split in two: only the larger half keeps the id. A long trip around a refused day is a new one.
    assert trips.same(old, [set(range(12)), set(range(12, 20)), set(range(90, 150))]) == {0: "kept"}
    assert trips.same(old, [set(range(25))]) == {0: "kept"}


def test_sharing_a_library_does_not_put_two_people_on_one_trip():
    a = person(*HOME, *((d, h, 42, -100) for d in (30, 31, 32) for h in (2, 5)))
    b = person(*HOME, *((d, h, 47, -100) for d in (30, 31, 32) for h in (2, 5)))
    one = trips.Trip(30, 32, {"a": (30, 32), "b": (30, 32)}, [("a", i) for i in range(30, 36)] + [("b", i) for i in range(30, 36)])
    assert [set(t.travellers) for t in trips.there([one], {"a": a, "b": b})] == [{"a"}, {"b"}]
    assert all({o for o, _ in t.photos} == set(t.travellers) for t in trips.there([one], {"a": a, "b": b}))


def test_who_goes_on_alone_has_a_trip_of_their_own():
    a = person(*HOME, *((d, h, 42, -100) for d in (30, 31, 32) for h in (2, 5)), *((d, h, 48, -90) for d in (33, 34, 35) for h in (2, 5)))
    b = person(*HOME, *((d, h, 42, -100) for d in (30, 31, 32) for h in (3, 6)), *((d, h, 40, -100) for d in (33, 34, 35) for h in (3, 6)))
    libraries = {"a": a, "b": b}
    got = trips.there(trips.together(libraries), libraries)
    assert [(set(t.travellers), t.first, t.last) for t in got] == [({"a"}, 33, 35), ({"a", "b"}, 30, 32)]


def test_being_at_home_together_is_not_travelling_together():
    a = person(*HOME, *((d, h, 40, -100) for d in (30, 31) for h in (2, 5)))
    b = person(*HOME, *((d, h, 40, -100) for d in (30, 31) for h in (2, 5)))
    one = trips.Trip(30, 31, {"a": (30, 31)}, [("a", 30), ("b", 30)])
    assert [set(t.travellers) for t in trips.there([one], {"a": a, "b": b})] == [{"a"}]


CITY, HILLS, VALLEY = (48.0, 10.0), (51.0, 10.0), (51.0, 11.5)


def stay(place, first, last, n=3):
    return [(d, h, *place) for d in range(first, last + 1) for h in range(2, 2 + n)]


def test_two_outings_from_one_city_are_chapters_of_a_journey():
    road = [(34, 1, 49.5, 10.0)]  # on the way to the hills, so it belongs to them
    p = person(*HOME, *stay(CITY, 30, 33), *road, *stay(HILLS, 34, 38), *stay(CITY, 39, 44), *stay(VALLEY, 45, 47), *stay(CITY, 48, 50))
    parts = chapters.split([("a", i) for i in range(30, len(p))], lambda o: p)
    assert [(int(p.day[x[0][1]]), int(p.day[x[-1][1]])) for x in parts] == [(30, 33), (34, 38), (39, 44), (45, 47), (48, 50)]
    assert sum(map(len, parts)) == len(p) - 30


def test_one_stay_is_simply_a_trip():
    p = person(*HOME, *stay(HILLS, 30, 34))
    assert chapters.split([("a", i) for i in range(30, len(p))], lambda o: p) == []


def test_a_day_with_far_more_photos_is_a_big_one():
    p = person(*HOME, *stay(CITY, 30, 33), *((34, 2 + n / 10, *CITY) for n in range(60)))
    big, = chapters.big_days([("a", i) for i in range(30, len(p))], lambda o: p)
    assert len(big) == 60 and {int(p.day[i]) for _, i in big} == {34}
    assert describe.when(34, 34) == "4 Feb 1970"


def test_people_are_there_when_seen_often_enough():
    p = person(*HOME, *stay(CITY, 30, 33))
    p.rows["owner"] = ["a"] * len(p)
    photos, name = [("a", i) for i in range(30, len(p))], lambda i, who: (p.rows["id"][i], [(who, who)])
    names = dict([name(30, "Kim Lee"), name(33, "Kim Lee"), name(36, "Sam")])
    assert chapters.present(photos, lambda o: p, names, {}) == ["Kim Lee"]
    assert chapters.present(photos, lambda o: p, names, {}, few=None) == ["Kim Lee", "Sam"]
    assert chapters.present(photos, lambda o: p, names, {}, leave_out={"kim"}, few=None) == ["Sam"]


def test_a_day_without_a_photo_between_two_in_one_place_was_spent_there():
    a = person(*HOME, *((d, 3, 42, -100) for d in (31, 33)))
    b = person(*HOME, *((d, 3, 42, -100) for d in (30, 32, 34)))
    one = trips.Trip(30, 34, {"a": (31, 33), "b": (30, 34)}, [("a", 30), ("a", 31), ("b", 30), ("b", 31), ("b", 32)])
    got, = trips.there([one], {"a": a, "b": b})
    assert set(got.travellers) == {"a", "b"} and len(got.photos) == 5


def test_a_photo_of_the_other_counts_unless_they_were_far_away():
    a = person(*HOME, *((d, 3, 42, -100) for d in (30, 31)))
    for far, together in ((43, True), (60, False)):
        b = person(*HOME, *((d, 3, far, -100) for d in (30, 31)))
        one = trips.Trip(30, 31, {"a": (30, 31), "b": (30, 31)}, [("a", 30), ("a", 31), ("b", 30), ("b", 31)])
        seen = {(frozenset("ab"), 30), (frozenset("ab"), 31)}
        assert (len(trips.there([one], {"a": a, "b": b}, seen)) == 1) is together
