"""What is known about countries, and a person's own graph."""
from datetime import date, timedelta

import numpy as np
import pytest
from test_pipeline import FAR, START, work, world  # noqa: F401

from almanac import detect, graph, profile, region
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
    assert "Food: dosa. Customs: havan." in detect.request(context, b"", {}, "kind").prompt
    assert "dosa" not in detect.request(context, b"", {}, "off").prompt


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


def test_an_earlier_visit_is_told_only_from_photos_everybody_on_the_trip_may_see(world):  # noqa: F811
    pipe, conn = world.pipe, world.conn
    pipe.build(world.group(), 0)
    me = profile.load(conn, world.a)
    me.graph = True
    profile.save(conn, world.a, me)
    graph.update(pipe, world.a)
    town, later = "Faraway, X", START + timedelta(days=400)
    assert graph.visits(pipe, [world.a], [world.a, world.b], later, {town}) == {town: (1, "June 2023")}
    assert graph.visits(pipe, [world.a], [world.a, world.stranger], later, {town}) == {}
    assert graph.visits(pipe, [world.b], [world.a, world.b], later, {town}) == {}  # has no graph
    assert graph.visits(pipe, [world.a], [world.a], START + timedelta(days=31), {town}) == {}  # the same visit
