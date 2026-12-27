"""What goes into an album and what deserves a print: meaning counts next to quality, and a person's word above both."""
import numpy as np

from almanac import worth
from almanac.choose import Photo, album, led, nearly, printed, prints, scenic, short, size

BIG = (30, 20)


def photo(id, quality, kind="candid", why=(), moment="m", by="models", **more):
    v = np.zeros(8)
    v[int(id[-1]) % 8] = 1
    return Photo(id, moment, kind, quality, by, list(why), **{"vec": v, "cm": BIG} | more)


def test_a_grainy_priceless_family_picture_goes_in():
    grainy = photo("a1", 3, "group", ["group", "family"])
    dull = photo("a2", 5, "place")
    assert grainy.value >= worth.RULES["album"]
    assert album([grainy, dull]) == {"a1": "meaning"}
    assert not album([photo("a1", 1, "group", ["group", "family"], moment="x")]), "nobody can see what it was"


def test_a_persons_word_stands_above_everything():
    into = album([photo("a1", 2, said="album"), photo("a2", 9, said="keep"), photo("a3", 9, said="best")])
    assert into == {"a1": "yours", "a3": "yours"}
    assert prints([photo("a2", 9, said="keep"), photo("a3", 5, said="best", cm=(0, 0))], into) == {"a3": "yours"}


def test_only_the_better_of_two_alike_and_never_a_papers_photo_for_its_meaning():
    a, b = photo("a1", 7), photo("b1", 8)
    assert album([a, b]) == {"b1": "good"}
    assert not album([photo("a1", 5, "record", ["celebration", "trip", "day"])])


def test_an_occasion_is_not_missing_from_the_story():
    some = [photo(f"a{n}", 4.5 if n == 2 else 4, "place") for n in range(5)]
    assert album(some) == {"a2": "occasion"}
    assert not album(some[:3]), "two or three dull photos are no occasion"


def test_the_best_family_picture_of_a_trip_is_worth_a_print():
    family = photo("a1", 5, "group", ["group", "family", "trip"])
    view, dull = photo("a2", 7, "landscape", ["trip"]), photo("a3", 6, "landscape", ["trip"])
    all_ = [family, view, dull]
    assert prints(all_, album(all_)) == {"a1": "family", "a2": "place"}
    small = photo("a1", 5, "group", ["group", "family", "trip"], cm=(8, 6))
    assert "a1" not in prints([small, view], album([small, view])), "too few pixels for paper"


def test_outstanding_photos_are_prints_wherever_they_are():
    all_ = [photo("a1", 8, "detail"), photo("a2", 9, "landscape")]
    assert prints(all_, album(all_)) == {"a1": "outstanding", "a2": "outstanding"}


def test_every_big_occasion_gets_a_print_of_the_people_and_one_of_what_went_on():
    big = [photo("a1", 7, "group", ["group"], occasion="yes", weight=3.0), photo("a2", 6, "detail", occasion="yes", weight=3.0), photo("a3", 6, "group", ["group"], occasion="yes", weight=3.0),
           photo("a4", 6, "action", occasion="fly", weight=2.0), photo("a5", 7, "candid", occasion="lunch", weight=1.0)]
    top = prints(big, album(big))
    assert top == {"a1": "highlight", "a2": "highlight", "a3": "highlight", "a4": "highlight"}, "the better looking lunch does not come before the big day"


def test_the_bigger_the_occasion_the_more_prints_and_the_rest_is_nearly_one():
    day = [photo(f"a{n}", 6, "group", ["group"], occasion="yes", weight=3.0) for n in range(8)]
    middle = [photo(f"b{n}", 6, "candid", occasion="boat", weight=1.5, vec=None) for n in range(4)]
    message = photo("c1", 7, "group", occasion="garden", weight=1.6, cm=(12, 9), vec=None)
    board = photo("d1", 6, "record", ["celebration"], occasion="board", weight=3.0, feeling=8, vec=None)
    puppy = photo("e1", 7, "candid", occasion="walk", weight=1.0, feeling=8, vec=None)
    all_ = [*day, *middle, message, board, puppy]
    into = album(all_)
    top = prints(all_, into)
    count = lambda x: sum(a[0] == x for a in top)
    assert (count("a"), count("b"), count("c"), count("d"), top.get("e1")) == (4, 1, 1, 1, "standout")
    near = nearly(all_, into, top)
    assert not near & set(top) and len([a for a in near if a[0] == "a"]) == 2
    day[0].no_print = True
    assert "a0" not in prints(all_, into) and "a0" not in nearly(all_, into, {}), "a person took it out"


def test_a_view_is_judged_by_its_looks_not_by_what_it_means():
    room = photo("a1", 6, "place", ["trip"], raw=6.0, craft=6.7, feeling=8, occasion="x", scenic=False)
    homely = photo("a2", 6, "place", ["trip"], raw=6.0, craft=6.7, feeling=8, occasion="y")
    peak = photo("a3", 7, "landscape", ["trip"], raw=7.0, craft=7.0, feeling=5, occasion="z")
    all_ = [room, homely, peak]
    assert prints(all_, album(all_)) == {"a3": "place"}
    assert prints(all_, album(all_), days=12) == {"a3": "place", "a2": "place"}, "a longer trip has more views, but a room is never one"


def test_a_view_from_a_room_is_told_from_a_view():
    n = lambda phrases: np.eye(19)[:len(phrases)]
    assert list(scenic(np.array([np.eye(19)[0], np.eye(19)[12]]), n)) == [True, False]


def test_a_short_album_has_all_big_occasions_and_something_of_the_others():
    some = [photo(f"a{n}", 7, occasion="big", weight=3.0, vec=None) for n in range(20)] + [photo(f"b{n}", 6, occasion=f"o{n}", weight=0.5, vec=None) for n in range(8)] + [photo("c0", 5, said="album", occasion="o0")]
    now = short(some, album(some), ["b7"], 10)
    assert len(now) == 10 and {"c0", "b7"} <= now and 2 <= len([a for a in now if a[0] == "a"]) <= 6
    assert len(short(some, album(some), [], 500)) == len(album(some))
    assert (size(3, False), size(26, False), size(1, True)) == (24, 100, 20)


def test_a_trip_for_a_sport_shows_the_sport_before_the_views():
    did = [photo(f"a{n}", 6, "action", occasion=f"s{n}", doing="snow/backcountry_skiing", raw=6.0) for n in range(4)] + [photo("a4", 6, "group", ["group", "friends"], occasion="s0", doing="snow/backcountry_skiing", raw=6.0),
           photo("a5", 5, "action", occasion="f", weight=2.0, doing="air/paragliding", raw=5.0, why=["highlight", "trip"]), photo("a6", 4, "action", occasion="s1", doing="water/surfing", raw=3.6, why=["highlight", "trip"])]
    views = [photo(f"b{n}", 7, "landscape", occasion=f"v{n}", vec=None) for n in range(5)]
    all_ = did + views
    top = prints(all_, album(all_), days=12, led=True)
    assert [w for w in top.values() if w == "place"] == ["place"] * 2 and top["a5"] == "highlight" and "a6" not in top
    assert sum(w == "doing:snow/backcountry_skiing" for w in top.values()) == 3 and top["a4"] == "family", "three leaps of one sport, and the group once"
    assert list(top)[0] == "a5" and led(all_, {f"s{n}": 1 for n in range(4)}) and not led(all_, {})
    assert printed("doing:air/paragliding", True) == "The best of the trip: paragliding" and printed("family", False) == "The best picture of people on the trip"
