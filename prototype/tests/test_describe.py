from almanac.moments import describe as t


def stop(day, city, state, *places, country="X"):
    return (day, 10, city, state, country, [{"name": n, "kind": k, "km": 0.1} for n, k in places])


def test_title_uses_the_smallest_area_that_covers_the_trip():
    park = ("Big Park", "national park")
    assert t.title(t.facts([stop(1, "A", "S", park), stop(2, "B", "S", park), stop(3, "C", "S")])) == "Big Park"
    assert t.title(t.facts([stop(1, "A", "S"), stop(2, "A", "S"), stop(3, "B", "S")])) == "A"
    assert t.title(t.facts([stop(1, "A", "S"), stop(2, "B", "R"), stop(3, "C", "S")])) == "S and R"


def test_a_journey_is_named_by_its_route_and_a_round_trip_is_not():
    way = [stop(1, "A", "Utah"), stop(2, "B", "Idaho"), stop(3, "C", "Montana"), stop(4, "D", "Alaska")]
    flown = [{"air/scenic_flight"}, {"air/bush_flying"}]
    assert t.title(t.facts(way)) == "Utah to Alaska"
    assert t.title(t.facts(way, flown)) == "Flying from Utah to Alaska"
    assert " to " not in t.title(t.facts([*way, stop(5, "A", "Utah")]))


def test_a_stay_on_the_way_is_not_a_route():
    way = [stop(1, "A", "Ohio"), stop(2, "B", "Iowa"), stop(3, "C", "Utah")]
    assert t.title(t.facts(way)) == "Ohio to Utah"
    stay = [stop(1, "A", "Ohio"), *(stop(d, f"T{d}", "Iowa") for d in (2, 3, 4)), stop(5, "D", "Idaho"), stop(6, "C", "Utah")]
    assert t.title(t.facts(stay)) == "Iowa"


def test_a_loop_is_named_by_where_it_went_not_by_its_ends():
    at = lambda day, state, lat: (*stop(day, f"T{day}", state), [lat, -110.0])
    loop = [at(1, "Wyoming", 43), at(2, "Alaska", 61), at(3, "Alaska", 62), at(4, "Alaska", 60), at(5, "Yukon", 60), at(6, "Montana", 46)]
    assert t.title(t.facts(loop)) == "Alaska"
    assert t.title(t.facts([at(1, "Ohio", 40), at(2, "Iowa", 42), at(3, "Utah", 41)], home=["Utah"])) == "Ohio and Iowa"
    assert t.title(t.facts([stop(1, "Moab", "Utah"), stop(2, "Escalante", "Utah")], home=["Utah"])) == "Moab and Escalante"


def test_a_visit_is_named_by_people_only_when_the_photos_show_one():
    stops, home = [stop(1, "A", "S"), stop(2, "A", "S")], [{"home/gathering"}, {"home/kids_play"}]
    assert t.title(t.facts(stops, home, ["Asha", "Ben"])) == "With Asha and Ben in A"
    assert t.title(t.facts(stops, home)) == "A"
    assert t.title(t.facts(stops, [{"trail/hiking"}, {"trail/camping"}], ["Asha"])) == "A"


def test_companions_are_the_people_who_made_the_trip_different():
    faces = {("1", "Asha"): {1, 2, 3}, ("2", "Partner"): {1, 2, 3}, ("3", "Once"): {1}, ("4", "Housemate"): {1, 2, 3}}
    usual = {("2", "Partner"): set(range(100, 160)), ("4", "Housemate"): {100}}
    assert t.companions(4, faces, 100, usual, {"4"}) == ["Asha"]


def test_the_description_states_only_what_is_known():
    f = t.facts([stop(1, "A", "S", ("Old Fort", "historic site")), stop(2, "B", "S")], [{"trail/camping", "reference/document"}])
    assert t.description(f) == "Camping. Around B and A." and t.ideas(f) == [("Old Fort", "historic site nearby")]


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
