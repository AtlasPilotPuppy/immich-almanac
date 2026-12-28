"""One person in several libraries, names given on the page, and how much somebody matters."""
from dataclasses import replace
from uuid import UUID, uuid4

import numpy as np
import pytest

from almanac import people, profile
from almanac.web import Site

from test_pipeline import FAR, world  # noqa: F401


def face(seed, near=None, off=0.3):
    v = np.random.default_rng(seed).normal(size=512)
    v /= np.linalg.norm(v)
    return v if near is None else near + off * v


def test_who_is_alike_is_one_person_but_never_two_of_one_library():
    a, b, mom, bob = 1, 2, face(1), face(2)
    rows = [(a, 10, "Mom", 50, mom), (a, 11, "Bob", 9, bob), (b, 20, "Ann Lee", 40, face(3, mom)), (b, 21, "", 8, face(4, bob)), (b, 22, "Zoe", 8, face(5))]
    assert people.groups(rows, set()) == [[0, 2], [1, 3], [4]]
    assert people.groups(rows, {frozenset((10, 20))}) == [[0], [1, 3], [2], [4]], "somebody said they are two"
    twins = [(a, 10, "Tim", 50, mom), (a, 11, "Tom", 50, face(6, mom, 0.1)), (b, 20, "Tim", 40, face(7, mom, 0.1))]
    assert all(not {0, 1} <= set(g) for g in people.groups(twins, set()))


def test_one_library_can_hold_somebody_in_pieces():
    a, b, mom = 1, 2, face(1)
    rows = [(a, 10, "Ann Lee", 20, mom), (b, 20, "momma", 350, face(2, mom, 0.1)), (b, 21, "momma", 997, face(3, mom, 0.15)), (b, 22, "", 200, face(4, mom, 0.2)), (b, 23, "Zoe", 9, face(5))]
    assert people.groups(rows, set()) == [[0, 1, 2, 3], [4]], "the same name twice, and a piece without one"
    others = [(b, 30, "Arjun", 40, face(6)), (b, 31, "Arjun", 119, face(7))]
    assert people.groups(others, set()) == [[0], [1]], "a name alone joins nobody"


def test_what_a_person_says_stands_above_every_likeness():
    a, b, mom = 1, 2, face(1)
    rows = [(a, 10, "Ann", 20, mom), (b, 20, "Granny", 30, face(2)), (b, 21, "Ann", 9, face(3, mom, 0.1))]
    assert people.groups(rows, set()) == [[0, 2], [1]]
    assert people.groups(rows, set(), [((a, 10), (b, 20))]) == [[0, 1, 2]], "two names in one library, but somebody said they are one"
    assert people.groups(rows, {frozenset((10, 21))}) == [[0], [1], [2]]


def test_a_name_given_to_two_people_gives_way_to_a_better_one():
    row = lambda owner, name, n: (owner, 2, name, n, None)
    both = [row(1, "Arjun Lee", 119), row(2, "Pranav", 164)]
    assert people.called(both, {}, {(1, "arjun lee")})[1] == "Pranav"
    assert people.called(both[:1], {}, {(1, "arjun lee")})[1] == "Arjun Lee"


def test_the_one_name_is_the_accounts_or_the_one_most_people_would_use():
    row = lambda name, n=9: (1, 2, name, n, None)
    ann = (UUID(int=5), "Ann")
    assert people.called([row("Mom"), row("ann lee")], {"ann": ann}) == ann
    assert people.called([row("Grandpa Joe", 90), row("Joe Lee")], {})[1] == "Joe Lee" and people.called([row("Mom")], {})[1] == "Mom"
    assert people.called([row("")], {}) == (None, "")


@pytest.fixture
def two(world):  # noqa: F811
    """The same person in two libraries, named in one."""
    world.pipe.settings = replace(world.pipe.settings, same_people=True, join_faces=True)
    them = face(1)

    def seen(owner, name, look, n=6):
        group, = world.conn.execute('INSERT INTO public.person_group (id, "clusterGroupId") SELECT %s, "clusterGroupId" FROM public."user" WHERE id=%s RETURNING id', (uuid4(), owner)).fetchone()
        world.conn.execute('INSERT INTO public.person ("ownerId", "personGroupId", name, "thumbnailPath") VALUES (%s,%s,%s,%s)', (owner, group, name, "/x.jpg"))
        for i in range(n):
            photo, f = world.photo(owner, 31, FAR, "Faraway", "Beyond", minutes=20 + i), uuid4()
            world.conn.execute('INSERT INTO public.asset_face (id, "assetId", "ownerId", "personGroupId", "assetVisibility") VALUES (%s,%s,%s,%s,\'timeline\')', (f, photo, owner, group))
            world.conn.execute('INSERT INTO public.face_search ("faceId", embedding) VALUES (%s,%s::real[]::halfvec)', (f, [float(x) for x in face(100 + i, look)]))
        return group
    return world, seen(world.a, "Aunt Mia", them), seen(world.b, "", face(2, them)), seen(world.b, "Leo", face(9))


def test_a_name_given_in_one_library_counts_in_the_other(two):
    world, mine, theirs, leo = two
    named = lambda o: {n for *_, n in world.pipe.db.named_faces(o, world.pipe.settings.date_floor)}
    assert named(world.b) == {"Leo"}
    people.refresh(world.pipe)
    assert named(world.b) == {"Leo", "Aunt Mia"} and "aunt mia" in world.pipe.db.names_of({str(theirs)})[str(theirs)]
    site = Site(world.pipe, world.b)
    shown = site.post("faces", {})
    assert [x["person"] for x in shown["unnamed"]] == [str(theirs)] and shown["unnamed"][0]["others"] == [{"user": str(world.a), "person": str(mine), "name": "Aunt Mia"}]
    assert len(site.post("faces", {"person": str(theirs), "photos": True})["photos"]) == 6
    # Named here: it counts at once, for both, and waits for the worker to write it into Immich.
    said = site.post("faces", {"person": str(theirs), "name": " Mia  Lee "})
    assert "Mia Lee" in {x["name"] for x in said["named"]} and named(world.a) == {"Mia Lee"} and named(world.b) == {"Leo", "Mia Lee"}
    assert world.conn.execute("SELECT count(*) FROM almanac.job WHERE kind='name'").fetchone()[0] == 1
    site.post("faces", {"person": str(theirs), "not": str(mine)})
    assert named(world.a) == {"Aunt Mia"} and named(world.b) == {"Leo", "Mia Lee"}
    with pytest.raises(ValueError):
        site.post("faces", {"person": str(mine), "name": "Not mine"})
    world.pipe.settings = replace(world.pipe.settings, same_people=False)
    people.refresh(world.pipe)
    assert named(world.a) == {"Aunt Mia"}


def test_somebodys_pictures_are_for_the_owner_of_the_library_only(two, monkeypatch):
    world, mine, *_ = two
    photo, = world.pipe.db.photos_of(world.a, mine, 2)[:1]
    for user, ok in ((world.a, True), (world.b, False)):
        asked = []
        monkeypatch.setattr(world.pipe.db, "thumbnails", lambda ids: asked.append(ids) or [None])
        Site(world.pipe, user).picture(f"mine/{photo}.jpg")
        assert bool(asked) == ok


def test_a_name_goes_into_immich_with_a_key_that_may(two, monkeypatch):
    import httpx
    world, mine, *_ = two
    people.name(world.pipe, world.a, mine, "Mia")
    state, sent = lambda: world.conn.execute("SELECT state FROM almanac.person_name").fetchone()[0], []

    class Api:
        may = False

        def __init__(self, *_): pass
        def me(self): return str(world.a)

        def name_person(self, person, name):
            if not self.may:
                raise httpx.HTTPStatusError("no", request=httpx.Request("PUT", "http://x"), response=httpx.Response(403))
            sent.append((person, name))
    monkeypatch.setattr(people, "ImmichAPI", Api)
    people.do(world.conn, world.pipe.settings, "key", world.a, mine)
    assert state() == "here" and not sent
    people.name(world.pipe, world.a, mine, "Mia")
    Api.may = True
    people.do(world.conn, world.pipe.settings, "key", world.a, mine)
    assert state() == "made" and sent == [(str(mine), "Mia")]


def test_how_much_somebody_matters_follows_from_who_they_are_unless_one_says():
    p = profile.Profile(relations={"a": "partner", "b": "aunt", "c": "friend"}, closeness={"b": 2})
    assert [profile.close(p, x) for x in "abc"] == [2, 2, 0]


def test_whom_immich_holds_for_one_person_is_one_here_too(two):
    """Accounts that share faces in Immich have the same person in each library. No setting is needed for that."""
    world, mine, theirs, _ = two
    world.pipe.settings = replace(world.pipe.settings, same_people=False)
    people.refresh(world.pipe)
    assert "Aunt Mia" not in {n for *_, n in world.pipe.db.named_faces(world.b, world.pipe.settings.date_floor)}
    world.conn.execute('INSERT INTO public.person ("ownerId", "personGroupId", name, "thumbnailPath") VALUES (%s,%s,%s,%s)', (world.b, mine, "", "/x.jpg"))
    world.conn.execute('UPDATE public.asset_face SET "personGroupId"=%s WHERE "personGroupId"=%s', (mine, theirs))
    people.refresh(world.pipe)
    assert "Aunt Mia" in {n for *_, n in world.pipe.db.named_faces(world.b, world.pipe.settings.date_floor)}


def faces_anew(world, owner, old):  # noqa: F811
    """What Immich does when its people are made anew: the person is gone, with the name, and the same faces belong to a new one."""
    new = uuid4()
    world.conn.execute('INSERT INTO public.person_group (id, "clusterGroupId") SELECT %s, "clusterGroupId" FROM public."user" WHERE id=%s', (new, owner))
    world.conn.execute('INSERT INTO public.person ("ownerId", "personGroupId", name, "thumbnailPath") VALUES (%s,%s,\'\',\'/y.jpg\')', (owner, new))
    world.conn.execute('UPDATE public.asset_face SET "personGroupId"=%s WHERE "personGroupId"=%s AND "ownerId"=%s', (new, old, owner))
    world.conn.execute('DELETE FROM public.person WHERE "personGroupId"=%s AND "ownerId"=%s', (old, owner))
    return new


def test_no_name_is_lost_when_immich_makes_its_people_anew(two):
    world, mine, theirs, leo = two
    from almanac import guests
    c, pipe = world.conn, world.pipe
    pipe.settings = replace(pipe.settings, same_people=False)
    people.refresh(pipe)
    assert {n for n, in c.execute("SELECT name FROM almanac.known_face")} == {"Aunt Mia", "Leo"}
    guests.keep(pipe, world.a, {"name": "Aunt Mia", "email": "mia@example.org", "owner": str(world.a), "person": str(mine)})
    # In between nobody has any faces. That is no reason to forget a name.
    held = c.execute('SELECT id, "personGroupId" FROM public.asset_face').fetchall()
    c.execute('UPDATE public.asset_face SET "personGroupId"=NULL')
    people.refresh(pipe)
    assert c.execute("SELECT count(*) FROM almanac.known_face").fetchone()[0] == 2
    for f, p in held:
        c.execute('UPDATE public.asset_face SET "personGroupId"=%s WHERE id=%s', (p, f))
    new, leo2 = faces_anew(world, world.a, mine), faces_anew(world, world.b, leo)
    people.refresh(pipe)
    names = lambda o: {(p, n) for _, p, n in pipe.db.named_faces(o, pipe.settings.date_floor)}
    assert names(world.a) == {(str(new), "Aunt Mia")} and names(world.b) == {(str(leo2), "Leo")}
    assert c.execute("SELECT person FROM almanac.contact").fetchone()[0] == new
    # Into Immich only when somebody asks, and each in their own library.
    assert people.kept(pipe, world.a, False) == {"kept": 1, "gone": 0, "back": 1} and people.kept(pipe, world.a, True)["back"] == 2
    assert c.execute("SELECT count(*) FROM almanac.job WHERE kind='name'").fetchone()[0] == 0
    assert people.write_back(pipe, world.a, False) == 1 and c.execute("SELECT payload FROM almanac.job WHERE kind='name'").fetchall() == [({"owner": str(world.a), "person": str(new)},)]


def test_a_kept_name_goes_to_nobody_else(two):
    world, mine, theirs, leo = two
    c, pipe = world.conn, world.pipe
    pipe.settings = replace(pipe.settings, same_people=False)
    people.refresh(pipe)
    c.execute('DELETE FROM public.asset_face WHERE "personGroupId"=%s', (leo,))
    c.execute('DELETE FROM public.person WHERE "personGroupId"=%s', (leo,))
    people.refresh(pipe)  # the other one in that library looks different
    assert c.execute("SELECT name FROM almanac.known_face WHERE gone").fetchall() == [("Leo",)] and not c.execute("SELECT 1 FROM almanac.person_name").fetchone()
    c.execute("UPDATE public.person SET name='' WHERE \"personGroupId\"=%s", (mine,))  # its owner took the name away
    people.refresh(pipe)
    assert c.execute("SELECT name FROM almanac.known_face").fetchall() == [("Leo",)]


def test_two_faces_are_linked_by_hand_and_parted_again(two):
    world, mine, theirs, leo = two
    people.refresh(world.pipe)
    who = lambda: {p: w for p, w in world.conn.execute("SELECT person, who FROM almanac.face_name")}
    people.link(world.pipe, world.a, (world.a, mine), (world.b, leo))
    assert who()[mine] == who()[leo] == who()[theirs]
    people.unlink(world.pipe, world.a, (world.b, leo), [(world.a, mine), (world.b, theirs)])
    assert who().get(leo) != who()[mine] and who()[theirs] == who()[mine]
    people.link(world.pipe, world.a, (world.a, mine), (world.b, leo))
    assert who()[mine] == who()[leo], "the last word counts"
    with pytest.raises(ValueError):
        people.link(world.pipe, world.a, (world.a, mine), (world.a, mine))


def test_only_faces_one_can_see_are_linked(two):
    world, mine, theirs, leo = two
    people.refresh(world.pipe)
    with pytest.raises(ValueError):
        Site(world.pipe, world.stranger).post("company", {"face": [str(world.a), str(mine)], "with": [str(world.b), str(leo)]})
    assert not world.conn.execute("SELECT count(*) FROM almanac.same_face").fetchone()[0]


def test_a_name_somebody_has_already_joins_or_keeps_apart(two):
    world, mine, theirs, leo = two
    from almanac import guests
    c, pipe = world.conn, world.pipe
    pipe.settings = replace(pipe.settings, same_people=False)
    c.execute("UPDATE public.person SET name='' WHERE \"personGroupId\"=%s", (leo,))
    people.refresh(pipe)
    who = lambda: {p: w for p, w in c.execute("SELECT person, who FROM almanac.face_name")}
    seen = lambda u, x: Site(pipe, u).post("company", x)
    seen(world.b, {"face": [str(world.b), str(leo)], "with": [str(world.b), str(theirs)], "name": "Mom"})
    assert who()[leo] == who()[theirs] and c.execute("SELECT name FROM almanac.person_name WHERE person=%s", (leo,)).fetchone() == ("Mom",)
    seen(world.b, {"face": [str(world.b), str(leo)], "with": [str(world.b), str(theirs)], "name": "Mom", "other": True})
    assert who()[leo] != who().get(theirs) and not c.execute("SELECT 1 FROM almanac.same_face").fetchone()
    with pytest.raises(ValueError):  # not in one's own library
        people.name(pipe, world.a, leo, "Mom")
    seen(world.b, {"faces": [[str(world.b), str(leo)]], "with": [str(world.b), str(theirs)]})
    assert who()[leo] == who()[theirs]
    seen(world.b, {"faces": [[str(world.b), str(leo)]], "with": [str(world.b), str(theirs)], "undo": True})
    assert who()[leo] != who().get(theirs) and not c.execute("SELECT 1 FROM almanac.not_same").fetchone(), "taken back is not the same as no"
    with pytest.raises(ValueError):
        seen(world.stranger, {"faces": [[str(world.b), str(leo)]], "with": [str(world.b), str(theirs)]})


def test_likely_faces_are_offered_until_somebody_says_no():
    from types import SimpleNamespace as Fake
    a, known, looks, small, twin = uuid4(), uuid4(), uuid4(), uuid4(), uuid4()
    ann, said, asked = face(1), [], []
    rows = [(a, known, "Ann", 90, ann, ""), (a, looks, "", 8, face(2, ann, 1.2), ""), (a, small, "", 1, face(3, ann, 1.0), ""), (a, twin, "", 30, face(4), "")]
    pipe = Fake(db=Fake(named_looks=lambda more: rows), conn=Fake(execute=lambda q: said if "not_same" in q else asked if "same_face" in q else []))
    among = {(a, r[1]) for r in rows}
    (to, name, some), = people.maybe(pipe, among)
    assert to == (a, known) and name == "Ann" and {x[1] for x in some} == {looks, small} and all(0.5 <= x[3] < 0.9 for x in some)
    said.append((known, looks))
    assert [x[1] for x in people.maybe(pipe, among)[0][2]] == [small]
    assert people.maybe(pipe, {(a, known), (a, twin)}) == []
    asked.append((a, known, a, small))
    assert people.maybe(pipe, among) == [], "what waits for an answer is not offered again"


def test_a_link_by_hand_puts_nobody_on_a_trip(two):
    """Who is joined with whom is for names. Whose photos go together, and who gets an album, rests on names the owner of the photo gave."""
    world, mine, theirs, leo = two
    c, pipe = world.conn, world.pipe
    c.execute("UPDATE public.\"user\" SET name = CASE id WHEN %s THEN 'Ada' WHEN %s THEN 'Bo' ELSE 'Cy' END", (world.a, world.b))
    of_a = "Ada"
    c.execute('UPDATE public.person SET name=%s WHERE "personGroupId"=%s', (of_a, mine))  # a's own face in a's library
    c.execute("UPDATE public.person SET name='' WHERE \"personGroupId\"=%s", (leo,))
    people.link(pipe, world.a, (world.a, mine), (world.b, leo))  # a says: somebody in b's photos is me
    assert people.names(c, world.b)[leo] == of_a, "the name is shown"
    libraries = pipe.pool(world.group())[0]
    assert set(libraries) == {world.a, world.b} and not pipe.met(libraries)
    c.execute('UPDATE public.person SET name=%s WHERE "personGroupId"=%s', (of_a, leo))  # b says so too
    assert {k for k, _ in pipe.met(libraries)} == {frozenset((world.a, world.b))}


@pytest.fixture
def asking(two):
    """The same, on a server where people are asked before others join faces in their photos."""
    world, mine, theirs, leo = two
    world.pipe.settings = replace(world.pipe.settings, join_faces=False)
    people.refresh(world.pipe)
    who = lambda: {p: w for p, w in world.conn.execute("SELECT person, who FROM almanac.face_name")}
    return world, (world.a, mine), (world.b, leo), lambda: who().get(mine) == who().get(leo) is not None


def test_whose_photos_they_are_is_asked_first(asking):
    world, mine, leo, one = asking
    pipe = world.pipe
    assert people.link(pipe, world.a, mine, leo) == {world.b} and not one()
    assert people.link(pipe, world.a, mine, leo) == {world.b}, "asking twice is no yes"
    ask, = people.asks(pipe, world.b)
    assert ask["mine"] and [f["owner"] for f in ask["faces"]] == [str(world.b), str(world.a)]
    assert not people.asks(pipe, world.a)[0]["mine"] and not people.asks(pipe, world.stranger)
    for other in (world.a, world.stranger):  # nobody else says yes for them
        with pytest.raises(ValueError):
            people.answer(pipe, other, [(mine, leo)], True)
    people.answer(pipe, world.b, [(leo, mine)], True)
    assert one() and not people.asks(pipe, world.b)


def test_a_no_stands_until_they_say_otherwise(asking):
    world, mine, leo, one = asking
    people.link(world.pipe, world.a, mine, leo)
    people.answer(world.pipe, world.b, [(leo, mine)], False)
    with pytest.raises(ValueError):
        people.link(world.pipe, world.a, mine, leo)
    assert not one() and not people.asks(world.pipe, world.b)
    assert people.link(world.pipe, world.b, leo, mine) == {world.a}, "now the other one is asked"
    assert people.link(world.pipe, world.a, mine, leo) == set() and one(), "saying the same is a yes"


def test_each_person_chooses_for_their_own_library(asking):
    world, mine, leo, one = asking
    pipe = world.pipe
    people.link(pipe, world.a, mine, leo)
    Site(pipe, world.b).post("profile", {"join_faces": True})
    assert one() and not people.asks(pipe, world.b), "what waited counts now"
    people.undo(pipe, world.a, mine, [leo])
    pipe.settings = replace(pipe.settings, join_faces=True)
    Site(pipe, world.b).post("profile", {"join_faces": False})
    assert people.link(pipe, world.a, mine, leo) == {world.b} and not one(), "their choice stands above the server's"
    people.undo(pipe, world.a, mine, [leo])
    assert not people.asks(pipe, world.b)


def test_nobody_else_parts_faces_of_people_who_are_asked(asking):
    world, mine, leo, one = asking
    pipe = world.pipe
    people.link(pipe, world.a, mine, leo)
    people.answer(pipe, world.b, [(leo, mine)], True)
    for change in (people.undo, people.unlink):
        with pytest.raises(ValueError):
            change(pipe, world.stranger, mine, [leo])
    assert one()
    people.unlink(pipe, world.b, leo, [mine])
    assert not one(), "one's own can always be parted"


def test_who_asks_shows_their_face_and_no_other(asking):
    world, mine, leo, _ = asking
    c = world.conn
    assert people.asked_face(c, world.b, mine[1]) is None
    people.link(world.pipe, world.a, mine, leo)
    Site(world.pipe, world.b).picture(f"seen/{mine[1]}.jpg"), Site(world.pipe, world.stranger).picture(f"seen/{mine[1]}.jpg")  # no picture in this test, and no error
    assert people.asked_face(c, world.b, mine[1]) == world.a and people.asked_face(c, world.b, leo[1]) is None and people.asked_face(c, world.stranger, mine[1]) is None
    people.answer(world.pipe, world.b, [(leo, mine)], True)
    assert people.asked_face(c, world.b, mine[1]) is None


def test_only_an_admin_says_that_nobody_is_asked(asking):
    world, *_ = asking
    site = Site(world.pipe, world.b)
    everyone = {k: v for k, v in site.state()["everyone"].items()}
    assert everyone["join_faces"] is False
    if not world.pipe.db.is_admin(world.b):
        with pytest.raises(ValueError):
            site.post("everyone", everyone | {"join_faces": True})


def test_the_page_passes_the_answer_on(asking):
    world, mine, leo, one = asking
    pipe, plain = world.pipe, lambda f: [str(x) for x in f]
    people.link(pipe, world.a, mine, leo)
    with pytest.raises(ValueError):
        Site(pipe, world.a).post("company", {"pairs": [[plain(mine), plain(leo)]], "yes": True})
    assert not Site(pipe, world.b).post("company", {"pairs": [[plain(leo), plain(mine)]], "yes": True})["asks"] and one()
    people.undo(pipe, world.b, leo, [mine])
    people.link(pipe, world.a, mine, leo)
    assert not Site(pipe, world.b).post("company", {"pairs": [[plain(leo), plain(mine)]], "yes": False})["asks"] and not one()


def test_who_asked_can_take_it_back_and_a_stranger_cannot(asking):
    world, mine, leo, _ = asking
    pipe, plain = world.pipe, lambda f: [str(x) for x in f]
    people.link(pipe, world.a, mine, leo)
    back = {"faces": [plain(leo)], "with": plain(mine), "undo": True}
    with pytest.raises(ValueError):
        Site(pipe, world.stranger).post("company", back)
    assert people.asks(pipe, world.b)
    assert not Site(pipe, world.a).post("company", back)["asks"] and not people.asks(pipe, world.b)


def test_a_question_tells_nothing_of_a_face_one_cannot_see(asking):
    world, mine, leo, _ = asking
    pipe = world.pipe
    assert people.link(pipe, world.stranger, mine, leo) == {world.a, world.b}  # somebody else joins two other people's faces
    ask, = people.asks(pipe, world.b)
    own, other = ask["faces"]
    assert not own["hidden"] and own["name"] and other["hidden"] and not other["name"] and not other["of"] and len(ask["for"]) == 1
    ask, = people.asks(pipe, world.b, {mine})
    assert ask["faces"][1]["name"] and not ask["faces"][1]["hidden"] and len(ask["for"]) == 2
    assert all(f["hidden"] and not f["name"] for f in people.asks(pipe, world.stranger)[0]["faces"]), "also for who asked, once they cannot see them"
    assert people.asked_face(world.conn, world.b, mine[1]) is None
    pipe.settings = replace(pipe.settings, join_faces=True)  # names are open there
    assert people.asks(pipe, world.b)[0]["faces"][1]["name"] and people.asked_face(world.conn, world.b, mine[1], True) == world.a
    assert people.asked_face(world.conn, world.stranger, mine[1], True) is None
    pipe.settings = replace(pipe.settings, join_faces=False)
    people.undo(pipe, world.stranger, mine, [leo])
    people.link(pipe, world.a, mine, leo)
    assert people.asks(pipe, world.b)[0]["faces"][1]["name"], "who asks shows their own face"
