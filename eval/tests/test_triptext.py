from benchkit import triptext as t


def stop(day, city, state, *places, country="X"):
    return (day, 10, city, state, country, [{"name": n, "kind": k, "km": 0.1} for n, k in places])


def test_title_uses_the_smallest_area_that_covers_the_trip():
    park = ("Big Park", "national park")
    assert t.title(t.facts([stop(1, "A", "S", park), stop(2, "B", "S", park), stop(3, "C", "S")])) == "Big Park"
    assert t.title(t.facts([stop(1, "A", "S"), stop(2, "A", "S"), stop(3, "B", "S")])) == "A"
    assert t.title(t.facts([stop(1, "A", "S"), stop(2, "B", "R"), stop(3, "C", "S")])) == "S and R"


def test_flying_is_claimed_only_when_the_photos_show_it():
    side_by_side = [{"name": n, "kind": "small airfield", "km": d} for n, d in (("Two", 0.7), ("One", 0.2), ("Off", 1.4))]
    stops = [(d, 10, c, "S", "X", side_by_side) for d, c in ((1, "A"), (2, "B"), (3, "C"))]
    assert t.facts(stops)["strips"] == ["One"]
    assert t.title(t.facts(stops)) == "S"
    assert t.title(t.facts(stops, [{"air/bush_flying"}, {"trail/hiking"}])) == "Flying in S"
    assert t.title(t.facts(stops, [{"air/bush_flying"}, {"trail/hiking"}, {"home/pets"}])) == "S"


def test_dates_read_naturally():
    assert t.when(19000, 19004) == "8-12 Jan 2022"
    assert t.when(19020, 19030) == "28 Jan to 7 Feb 2022"
