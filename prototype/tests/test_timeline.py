import numpy as np

from almanac.moments import timeline as t

HOME, FAR, FARTHER = (40.0, -100.0), (42.0, -100.0), (44.0, -100.0)


def photos(*stops):
    """(day, hour, place or None) -> times and places."""
    return (np.array([d * t.DAY + h * 3600.0 for d, h, _ in stops]),
            np.array([p or (np.nan, np.nan) for *_, p in stops], float))


def test_a_place_is_borrowed_only_from_a_photo_close_in_time():
    when, place = photos((0, 10, HOME), (0, 10.4, None), (0, 12, None))
    filled = t.fill(when, place)
    assert tuple(filled[1]) == HOME and np.isnan(filled[2, 0])


def test_outings_break_at_a_new_day_a_long_pause_or_another_area():
    when, place = photos((0, 9, HOME), (0, 10, None), (0, 15, HOME), (0, 16, FAR), (1, 1, FAR), (1, 9, FAR))
    assert list(t.outings(when, place)) == [0, 2, 3, 4, 5]
    when, place = photos((0, 23, HOME), (1, 1, HOME))  # a party past midnight is one outing
    assert list(t.outings(when, place)) == [0]


def test_trips_need_a_night_away_and_survive_days_without_a_place():
    usual = [(d, 12, HOME) for d in range(10)]
    away = [(10, 9, HOME), (10, 18, FAR), (11, 12, FAR), (13, 12, FARTHER), (14, 12, FARTHER), (15, 9, FARTHER), (15, 20, HOME)]
    later = [(16, 12, HOME), (17, 9, HOME), (17, 12, FAR), (17, 20, HOME), (18, 12, HOME)]  # a day trip is no trip
    when, place = photos(*usual, *away, *later)
    home = t.homes(((when - t.NIGHT) // t.DAY).astype(int), place)
    assert t.trips(when, place, home) == [(10, 15, [(10, 11), (13, 15)])]


def test_a_long_stay_is_a_second_home_with_trips_of_its_own():
    usual = [(d, 12, HOME) for d in range(60)]
    stay = [(60 + d, 12, FARTHER) for d in range(30)]
    stay[10], stay[11] = (70, 12, (47.0, -100.0)), (71, 12, (47.0, -100.0))
    when, place = photos(*usual, *stay)
    home = t.homes(((when - t.NIGHT) // t.DAY).astype(int), place)
    assert [(a, b) for a, b, _ in t.trips(when, place, home)] == [(70, 71)]


def test_neighbouring_busy_days_near_home_are_one_event():
    when, _ = photos(*[(d, 12, HOME) for d in range(20) for _ in range(30 if d in (8, 9, 11, 15) else 2)])
    assert t.events(when, []) == [(8, 11)]
    assert t.events(when, [(9, 11, [])]) == []
