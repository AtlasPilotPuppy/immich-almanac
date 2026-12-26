"""What goes into an album and what deserves a print: meaning counts next to quality, and a person's word above both."""
import numpy as np

from almanac import worth
from almanac.choose import Photo, album, prints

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
