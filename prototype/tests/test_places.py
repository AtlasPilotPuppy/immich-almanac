import numpy as np
import pytest

from almanac import places

SQUARE = np.array([[-110.0, 44.0], [-109.0, 44.0], [-109.0, 45.0], [-110.0, 45.0], [-110.0, 44.0]])
HOLE = np.array([[-109.6, 44.4], [-109.4, 44.4], [-109.4, 44.6], [-109.6, 44.6], [-109.6, 44.4]])
INDEX = places.Index([(44.5, -110.2, "Strip", "small airfield", 1.5, "x"), (44.5, -110.5, "Far", "small airfield", 1.5, "x")],
                     [("Park", "national park", 0, [SQUARE, HOLE]), ("Water", "lake", 1, [SQUARE])])


def test_outlines_know_inside_outside_and_holes():
    assert places.outline_km(44.2, -109.5, [SQUARE, HOLE]) == 0
    assert places.outline_km(44.5, -109.5, [SQUARE, HOLE]) == pytest.approx(7.9, abs=0.2)  # in the hole
    assert places.outline_km(44.5, -110.01, [SQUARE]) == pytest.approx(0.79, abs=0.02)


def test_near_lists_areas_first_and_ignores_what_is_out_of_reach():
    assert [p["name"] for p in INDEX.near(44.2, -109.5)] == ["Park", "Water"]
    assert [p["name"] for p in INDEX.near(44.5, -110.01)] == ["Water"]  # a park must contain the spot
    assert [p["name"] for p in INDEX.near(44.501, -110.2)] == ["Strip"]


def test_each_level_tells_a_model_only_what_was_agreed():
    hint = {"places": [{"name": "Strip", "kind": "small airfield", "km": 0.3}], "spot": [44.5, -110.2]}
    assert places.text(hint, "off") == "" and places.text(None, "coordinates") == ""
    assert "small airfield" in places.text(hint, "kind") and "Strip" not in places.text(hint, "kind")
    assert "Strip" in places.text(hint, "name") and "110" not in places.text(hint, "name")
    assert "44.50, -110.20" in places.text(hint, "coordinates")
    assert "Coordinates" not in places.text({**hint, "spot": None}, "coordinates")
    with pytest.raises(ValueError):
        places.text(hint, "everything")


def test_accident_and_crime_sites_are_never_offered():
    bad = ["Example Air Flight 867", "1983 Example runway collision", "Example Massacre", "Old Prison"]
    index = places.Index([(44.5, -110.2, n, "ruins", 1.5, "x") for n in [*bad, "Old Fort"]], [])
    assert [p["name"] for p in index.near(44.5, -110.2)] == ["Old Fort"]


def test_villages_are_found_nearby_and_only_there(tmp_path):
    places._villages([("Upper Test", 10.01, 20.0), ("Test", 10.0, 20.001), ("Far", 11.0, 20.0), ("Test", 10.002, 20.0)], tmp_path)
    v = places.Villages(tmp_path)
    assert v.near(10.0, 20.0) == [("Test", 0.1), ("Upper Test", 1.1)] and v.near(10.0, 21.0) == []
    assert v.distance("Test", 10.1, 20.0) == 10.9 and v.distance("Far", 10.0, 20.0) is None and places.spelled("Kyōto, São") == "Kyoto, São"
    assert v.called({"upper", "days"}, 10.0, 20.0) == "Upper" and v.called({"far"}, 10.0, 20.0) is None and v.called(set(), 10.0, 20.0) is None
