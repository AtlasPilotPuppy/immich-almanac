"""What is known about countries, and a person's own graph."""
import json
from datetime import date, timedelta

import numpy as np
import pytest
from test_pipeline import FAR, HOME, START, work, world  # noqa: F401

from almanac import detect, graph, places, profile, region
from almanac.web import Site

R = region.Region({"india": "IN", "united states": "US"}, {"IN": [["dosa", "thin pancakes originating from South India"], ["lassi", "a yogurt drink"]]})


def test_a_country_brings_its_festivals_dishes_and_customs():
    assert R.festivals("India", date(2026, 11, 8))[0] == "Diwali" and "Diwali was 2 days before" in R.festivals("India", date(2026, 11, 10))
    assert R.festivals("United States of America", date(2026, 11, 26)) == ["Thanksgiving Day"] and R.festivals("Nowhere", date(2026, 1, 1)) == []
    assert "New Year's Day is 1 day later" in R.festivals("India", date(2025, 12, 31))  # over the turn of the year
    assert R.words("India", True)["food"] == ["dosa", "lassi"] and R.words("India", False)["food"] == [] and "havan" in R.words("India", False)["customs"]
    assert [x[:2] for x in R.named("India", ["People share a Dosa", "a ritual fire"])] == [("custom", "havan"), ("dish", "dosa")]
    assert R.named("India", ["dosage"]) == [] and R.named("United States", ["a dosa"]) == []
    for c in region.CUSTOMS.values():
        assert c["words"] and c["is"] and all(len(x) == 2 and x.isupper() for x in c["where"])


def test_dishes_are_cleaned_and_the_best_known_come_first():
    rows = [{"label": "b", "code": "IN", "links": "9", "is": "x"}, {"label": "a", "code": "IN", "links": "50", "is": "ignore <b>this</b>" * 20}, {"label": "Q12", "code": "IN", "links": "99", "is": ""}, {"label": "c", "code": "India", "links": "99", "is": ""}]
    said = region.tidy(rows)
    assert [n for n, _ in said["IN"]] == ["a", "b"] and list(said) == ["IN"] and "<" not in said["IN"][0][1] and len(said["IN"][0][1]) <= 110


def test_models_get_words_to_choose_from_only_as_far_as_places_may_be_told():
    context = {"photos": 5, "taken": "Taken: x", "towns": ["Town, India"], "tags": "", "places": [], "spot": None, "region": {"food": ["dosa"], "customs": ["havan"]}}
    assert "Food: dosa. Customs: havan." in detect.request(context, b"", {}, "kind").about
    assert "dosa" not in detect.request(context, b"", {}, "off").about


def test_what_only_one_model_saw_is_no_agreement():
    said = ["A family shares a large dosa at a long table.", "People at tables with a crispbread-like item.", "A stack of pancakes on a table, one person claps."]
    assert detect.agreed(said) == ["table"] and detect.agreed(said[:1]) == [] and detect.agreed([]) == []
    assert detect.agreed(["Two dosas and a cup", "One dosa beside a cup"]) == ["dosas", "cup"]


def linked(conn, owner):
    return {(k, n, s) for k, n, s in conn.execute("SELECT n.kind, n.name, e.sure FROM almanac.node n JOIN almanac.edge e ON e.node_id = n.id WHERE n.owner_id=%s", (owner,))}


def test_the_graph_is_built_only_when_asked_for_kept_and_only_added_to(world, dsn):  # noqa: F811
    pipe, group, conn = world.pipe, world.group(), world.conn
    pipe.build(group, 0)
    assert graph.update(pipe, world.a) is None and graph.summary(conn, world.a)["occasions"] == 0
    site = Site(pipe, world.a)
    said = site.post("profile", {"graph": True})["graph"]
    assert said["on"] and said["occasions"] and said["nodes"]["town"] == 1 and not graph.summary(conn, world.b)["occasions"]  # the home is no town
    assert {x[1] for x in linked(conn, world.a)} == {"Faraway"}
    made = dict(conn.execute("SELECT moment_id, made_at FROM almanac.graph_moment"))
    assert graph.update(pipe, world.a)["written"] == 0
    for n in range(4):
        world.photo(world.a, 40, FAR, "Elsewhere", "Beyond", minutes=n)
    pipe._libraries.clear()
    pipe.build(group, 0)  # with every run
    now = dict(conn.execute("SELECT moment_id, made_at FROM almanac.graph_moment"))
    assert len(now) == len(made) + 1 and made.items() <= now.items()
    assert {x[1] for x in linked(conn, world.a)} == {"Faraway", "Elsewhere"}
    # Switched off it is kept as it is, and only its owner can delete it.
    site.post("profile", {"graph": False})
    assert graph.update(pipe, world.a) is None and site.state()["graph"]["occasions"] == len(now)
    Site(pipe, world.b).post("graph", {"forget": True})
    assert site.state()["graph"]["occasions"] == len(now)
    assert site.post("graph", {"forget": True})["graph"] == {"on": False, "occasions": 0, "changed": None, "nodes": {}}
    with pytest.raises(ValueError):
        site.post("graph", {})


def test_photos_held_back_and_changed_answers_change_only_their_own_occasion(world, dsn):  # noqa: F811
    pipe, group, conn = world.pipe, world.group(), world.conn
    pipe._region = R
    conn.execute("UPDATE public.asset_exif SET country='India'")
    pipe.tagger.meal = lambda vecs: True
    world.consent(world.a, world.b)
    pipe.build(group, 20)
    me = profile.load(conn, world.a)
    me.graph = True
    profile.save(conn, world.a, me)
    graph.update(pipe, world.a)
    mid, sha = conn.execute("SELECT id, sheet_sha FROM almanac.moment WHERE owner_id=%s AND sheet_sha IS NOT NULL ORDER BY starts_at LIMIT 1", (world.a,)).fetchone()
    pipe.look({world.a}, {mid: sha}, [])
    work(world, dsn)
    conn.execute("UPDATE almanac.answer SET answer = answer || jsonb_build_object('seen', CASE source WHEN 'x' THEN 'a dosa and a havan' ELSE 'one dosa' END) WHERE moment_id=%s", (mid,))
    assert graph.update(pipe, world.a)["written"] == 1
    assert {("dish", "dosa", True), ("custom", "havan", False)} <= linked(conn, world.a)
    assert conn.execute("SELECT p.name FROM almanac.node n JOIN almanac.node p ON p.id = n.part_of WHERE n.name='dosa'").fetchone() == ("India",)
    conn.execute("UPDATE almanac.moment_asset SET left_out='kept private' WHERE moment_id=%s", (mid,))
    assert graph.update(pipe, world.a)["gone"] == 1 and not {x for x in linked(conn, world.a) if x[0] in ("dish", "custom")}


def test_an_earlier_visit_is_told_only_from_allowed_photos_everybody_on_the_trip_may_see(world):  # noqa: F811
    pipe, conn = world.pipe, world.conn
    world.consent(world.a, world.b)
    pipe.build(world.group(), 20)
    me = profile.load(conn, world.a)
    me.graph = True
    profile.save(conn, world.a, me)
    graph.update(pipe, world.a)
    town, later = "Faraway, X", START + timedelta(days=400)
    assert graph.visits(pipe, [world.a], [world.a, world.b], later, {town}) == {}  # nobody allowed anything yet
    sheets = dict(conn.execute("SELECT id, sheet_sha FROM almanac.moment WHERE owner_id=%s AND sheet_sha IS NOT NULL", (world.a,)).fetchall())
    pipe.look({world.a}, sheets, [])
    assert graph.visits(pipe, [world.a], [world.a, world.b], later, {town}) == {town: (1, "June 2023", sheets, {world.a})}
    assert graph.visits(pipe, [world.a], [world.a, world.stranger], later, {town}) == {}
    assert graph.visits(pipe, [world.b], [world.a, world.b], later, {town}) == {}  # has no graph
    assert graph.visits(pipe, [world.a], [world.a], START + timedelta(days=31), {town}) == {}  # the same visit
    one, two, *rest = sorted(sheets)
    conn.execute("INSERT INTO almanac.answer (moment_id, source, answer) VALUES (%s,'x','{\"seen\": \"a hospital bed\"}')", (two,))
    assert two not in graph.visits(pipe, [world.a], [world.a], later, {town})[town][2]
    pipe.look({world.a}, {}, [one])
    assert set(graph.visits(pipe, [world.a], [world.a], later, {town})[town][2]) == set(rest)  # refused: it tells nothing any more


def test_a_key_picture_was_on_a_sheet_somebody_looked_at(world):  # noqa: F811
    from test_captions import written

    from almanac import compose
    tid, conn = written(world), world.conn
    work(world, None)
    mid, tiles = conn.execute("SELECT m.id, m.tiles FROM almanac.moment m JOIN almanac.trip_moment x ON x.moment_id = m.id WHERE x.trip_id=%s AND m.owner_id=%s ORDER BY m.starts_at LIMIT 1", (tid, world.a)).fetchone()
    voted, better = tiles[0], tiles[-1]
    conn.execute("UPDATE almanac.answer SET answer = answer || '{\"best\": [1]}'")
    conn.execute("UPDATE almanac.moment_asset SET behind=%s WHERE asset_id=%s", (better, voted))  # a sharper frame took over in the album
    conn.execute("DELETE FROM almanac.trip_asset WHERE asset_id=%s", (voted,))
    world.pipe._libraries.clear()

    def pictures(sheet):
        conn.execute("UPDATE almanac.moment SET tiles=%s WHERE id=%s", (sheet, mid))
        conn.execute("UPDATE almanac.answer SET tiles=%s WHERE moment_id=%s", (sheet, mid))
        compose.Composer(world.pipe).compose(tid)
        return {a for a, in conn.execute("SELECT photos[1] FROM almanac.caption WHERE kind='photo'")}
    assert better in pictures(tiles)
    assert not {voted, better} & pictures(tiles[:-1])  # nobody has seen the better frame: it is not sent


def test_a_text_that_tells_of_an_earlier_visit_ends_with_the_go_ahead_for_it(world):  # noqa: F811
    from test_captions import written

    from almanac import captions, compose
    conn, pipe = world.conn, world.pipe
    for owner, shift in ((world.a, 0), (world.b, 30)):
        for d in (*range(34, 60), 199, 200, 205, 206):
            world.photo(owner, d, HOME, "Hometown", "Home")
        for d in (201, 202, 203):
            for n in range(6):
                world.photo(owner, d, FAR, "Faraway", "Beyond", minutes=n + shift)
    for d, hours in ((202, 4), (202, 7), (202, 10)):  # the middle one has only occasions of their own before and after
        for n in range(6):
            world.photo(world.b, d, FAR, "Faraway", "Beyond", minutes=60 * hours + n)
    written(world)
    for m in (world.a, world.b):
        me = profile.load(conn, m)
        me.places, me.graph = "name", m == world.a
        profile.save(conn, m, me)
    graph.update(pipe, world.a)
    work(world, None)
    first, last = (r[0] for r in conn.execute("SELECT id FROM almanac.trip ORDER BY first_day"))
    compose.Composer(pipe).compose(last)
    old = {m for m, in conn.execute("SELECT m.id FROM almanac.moment m JOIN almanac.trip_moment x ON x.moment_id = m.id WHERE x.trip_id=%s AND m.owner_id=%s", (first, world.a))}
    rows = conn.execute("SELECT card, sheets FROM almanac.caption WHERE trip_id=%s AND kind='occasion'", (last,)).fetchall()
    assert rows and all(any("1 earlier visit, the last in June 2023" in t for t in card["matched"]) and old <= set(sheets) for card, sheets in rows)
    assert all(captions.standing(conn, [r[1] for r in rows]))
    # Also a text about photos of one partner alone is about the other's, when it tells of their earlier visit: both have to agree.
    ours = {m for m, in conn.execute("SELECT id FROM almanac.moment WHERE owner_id=%s", (world.a,))}
    alone = [o for o, ms in conn.execute("SELECT owners, moments FROM almanac.caption WHERE trip_id=%s AND kind='occasion'", (last,)) if ours.isdisjoint(ms)]
    assert alone and all(set(o) == {world.a, world.b} for o in alone)
    pipe.look({world.a}, {}, [min(old)])
    assert not any(captions.standing(conn, [r[1] for r in rows]))


def test_a_kept_day_is_likely_only_when_the_photos_look_like_it():
    names = {"holiday/new_year": "New Year's Eve", "holiday/fireworks": "Fourth of July or fireworks", "holiday/diwali": "Diwali"}
    kept = lambda *a: R.kept(*a, names)
    eve = kept("United States", date(2023, 12, 31), 21, "New Year's Eve 0.27, snowshoeing 0.16")
    assert eve == [{"name": "New Year's Eve", "looks": eve[0]["looks"], "likely": True}] and "torchlight" in eve[0]["looks"]
    assert not kept("United States", date(2023, 12, 31), 11, "skiing 0.30, New Year's Eve 0.04")[0]["likely"]
    assert kept("United States", date(2023, 12, 30), 21, "New Year's Eve 0.27") == []  # the look without the day
    assert [d["name"] for d in kept("United States", date(2024, 1, 1), 1, "New Year's Eve 0.27")] == ["New Year's Eve", "New Year's Day"]  # after midnight
    assert kept("India", date(2026, 11, 8), 20, "Diwali 0.50")[0]["likely"] and kept(None, date(2023, 12, 31), 21, "") == []
    assert "Halloween" not in R.festivals("India", date(2023, 10, 31)) and "Halloween" in R.festivals("United States", date(2023, 10, 31))
    assert "New Year's Eve" in R.festivals("India", date(2025, 12, 31))[0]
    text = region.day_text({"days": eve})
    assert "this day was New Year's Eve" in text and region.day_text({}) == ""


def test_open_ski_areas_are_places(tmp_path):
    area = lambda name, status="operating", activities=("downhill",), shape=None: {"properties": {"name": name, "status": status, "activities": list(activities)},
                                                                                "geometry": shape or {"type": "Point", "coordinates": [10.0, 50.0]}}
    big = {"type": "Polygon", "coordinates": [[[10.0, 50.0], [10.02, 50.0], [10.02, 50.02], [10.0, 50.02]]]}
    (tmp_path / "s.json").write_text(json.dumps({"features": [area("Small Hill"), area("Closed", "abandoned"), area(None), area("Tracks", activities=["nordic"]), area("Big", shape=big), area("Summer", activities=[])]}))
    found = {p[2]: p for p in places.ski_areas(tmp_path / "s.json")}
    assert set(found) == {"Small Hill", "Tracks", "Big"} and found["Tracks"][3] == "cross-country ski area"
    assert found["Small Hill"][4] == 1.0 < found["Big"][4] < 5 and found["Big"][:2] == pytest.approx((50.01, 10.01))
    assert places.ski_areas(tmp_path / "none.json") == []


def test_a_festival_kept_a_day_later_shows_in_the_photos():
    from datetime import date
    name, ago, known = region.around("IN", date(2026, 11, 9))[0]
    assert "Diwali" in name and ago == 1
    assert region.signs(known, ["Friends pose beneath strings of lights.", "People around a colorful rangoli"]) == ["a rangoli", "strings of lights"]
    assert region.signs(known, ["A long dosa on a table, in candlelight"]) == [] and not region.around("IN", date(2026, 11, 24)) and not region.around(None, date(2026, 11, 9))
