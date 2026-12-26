import numpy as np

from almanac.moments import trips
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
