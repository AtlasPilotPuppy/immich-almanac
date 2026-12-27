"""What a photo is worth to the family, apart from how good it is."""
from types import SimpleNamespace
from uuid import UUID

from psycopg.types.json import Jsonb
from test_pipeline import work, world  # noqa: F401

from almanac import profile, worth


def test_reasons_lift_an_ordinary_photo_and_save_a_failed_one_only_if_it_is_priceless():
    g = worth.good_for
    assert (g(5), g(6), g(8), g(2), g(4)) == ("keep", "album", "best", "out", "keep")
    assert g(5, ["family"]) == "album" and g(5, ["trip"]) == "keep" and g(5, ["trip", "friends"]) == "album"
    assert g(5, [], 7) == "album" and g(5, [], 6) == "keep" and g(5, ["trip"], 6) == "album"  # two tired dogs, badly lit
    assert g(4, ["family", "day"], 9) == "album" and g(3, list(worth.RULES["reasons"]), 10) == "album" and g(1, ["family"], 10) == "out"  # grain does not matter if it is priceless, but one must see what it is
    assert g(3, ["family"]) == "keep" and g(2, ["trip"], 7) == "out"
    assert g(7, list(worth.RULES["reasons"]), 10) == "album"  # a print goes by quality
    assert worth.points(worth.RULES["reasons"], 10) == 3
    s = worth.album_score
    assert (s(5), s(5, ["trip"]), s(5, ["family"]), s(4, ["family"], 7), s(3, ["family"], 9), s(9.5, ["family"], 9)) == (5, 5.5, 6, 6, 6, 10)


def test_who_is_on_it_counts_for_the_one_who_named_them(world):  # noqa: F811
    for group in world.pipe.groups_of(world.a):
        world.pipe.build(group, 0)
    photo, moment, at = world.conn.execute("SELECT a.asset_id, m.id, m.starts_at FROM almanac.moment_asset a JOIN almanac.moment m ON m.id = a.moment_id "
                                           "WHERE m.owner_id=%s AND a.left_out IS NULL AND NOT a.print LIMIT 1", (world.a,)).fetchone()
    kin, friend, wife, account = (str(UUID(int=n)) for n in (901, 902, 903, 904))
    real, on = world.pipe.db, []
    world.pipe.db = SimpleNamespace(named_faces=lambda *_: [(str(photo), w, n) for w, n in on], birthdays=lambda _: [("Mia Lee", at.replace(year=1980).date())], user_names=lambda: {UUID(account): "Mia Lee-Smith"})
    me = profile.load(world.conn, world.a)
    me.relations, me.household = {account: "mother"}, [wife]
    profile.save(world.conn, world.a, me)
    who = lambda *people: (on.clear(), on.extend(people), set(worth.reasons(world.pipe, world.a, [photo]).get(photo, [])) - {"trip", "day"})[-1]
    assert who() == set() and who((wife, "Ann")) == set()  # seen every day
    assert who((friend, "Bob")) == {"friends"}
    assert who((kin, "Mia Lee")) == {"family", "birthday"}  # she is marked by her account here
    assert who((kin, "Mia"), (friend, "Bob"), (wife, "Ann")) == {"family", "friends", "together"}
    me.relations |= {wife: "partner"}
    profile.save(world.conn, world.a, me)
    assert who((wife, "Ann")) == {"closest"} and who((kin, "Mia"), (wife, "Ann")) == {"family", "closest"}  # also at home
    me.closeness = {wife: 0, account: 0}
    profile.save(world.conn, world.a, me)
    assert who((wife, "Ann")) == set() and who((kin, "Mia")) == {"friends"}
    assert not {"family", "friends", "together"} & set(worth.reasons(world.pipe, world.b, [photo]).get(photo, []))  # not for anybody else
    context = world.conn.execute("SELECT context FROM almanac.moment WHERE id=%s", (moment,)).fetchone()[0]
    for likely in (False, True):
        context["days"] = [{"name": "New Year's Eve", "looks": None, "likely": likely}]
        world.conn.execute("UPDATE almanac.moment SET context=%s WHERE id=%s", (Jsonb(context), moment))
        assert ("day" in worth.reasons(world.pipe, world.a, [photo]).get(photo, [])) == likely
    world.conn.execute("UPDATE almanac.moment_asset SET left_out='maybe private' WHERE asset_id=%s", (photo,))
    assert worth.reasons(world.pipe, world.a, [photo]) == {}
    world.pipe.db = real
