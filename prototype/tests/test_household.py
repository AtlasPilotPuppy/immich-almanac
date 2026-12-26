from almanac.household import ask
from test_trips import person

HOME, AWAY = (40.0, -100.0), (45.0, -100.0)


def library():
    """Sixty days at home, then ten somewhere else."""
    return person(*((d, 12, *HOME) for d in range(60)), *((d, 12, *AWAY) for d in range(60, 70)))


def test_only_people_often_at_home_are_asked_about():
    p = library()
    ids = p.rows["id"]
    faces = [(ids[d], "1", "Bo") for d in range(0, 60, 7)] + [(ids[3], "2", "Guest")] + [
        (ids[d], "3", "Guide") for d in range(60, 70)] + [(i, "4", "ada") for i in ids]
    q, = ask(p, faces, [], "Ada Smith")
    assert q["name"] == "Bo" and q["ids"] == ["1"] and not q["partner"] and q["weeks"] >= 8 and q["of"] >= q["weeks"]


def test_a_partner_is_the_named_face_and_two_faces_with_one_name_are_one_person():
    p = library()
    ids = p.rows["id"]
    q, = ask(p, [(ids[0], "1", "bo"), (ids[9], "2", "Bo ")], [("u", "Bo Smith")], "Ada")
    assert sorted(q["ids"]) == ["1", "2", "u"] and q["partner"] and q["weeks"] == 2


def test_a_library_without_places_asks_only_about_partners():
    p = person(*((d, 12, float("nan"), float("nan")) for d in range(30)))
    assert ask(p, [(p.rows["id"][0], "1", "Bo")], [], "Ada") == []
    assert [q["name"] for q in ask(p, [], [("u", "Cy")], "Ada")] == ["Cy"]
