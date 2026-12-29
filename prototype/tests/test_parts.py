"""Lists that come a page at a time: together they are the whole list, and nobody gets to see more than before."""
import io
import os
import time

import pytest
from PIL import Image

from almanac.web import TILE, Site, _apart
from almanac.web.small import KEPT, SIDE, Small
from test_captions import Writer, compose, run, written  # noqa: F401
from test_captions import TRAVEL
from test_pipeline import world  # noqa: F401


def pages(ask, make, key):
    out, skip = [], 0
    while skip is not None:
        got = make({**ask, "skip": str(skip)})
        out, skip = out + got[key], got["next"]
    return out


def many(world):  # noqa: F811
    """The trip of the test world, and copies of it on other days."""
    trip = written(world)
    for n in range(7):
        world.conn.execute("INSERT INTO almanac.trip (id, members, source, first_day, last_day, status, kind, facts, title, typed) SELECT %s, members, source, first_day - %s, last_day - %s, %s, kind, facts || %s::jsonb, %s, true FROM almanac.trip WHERE id=%s",
                           (f"{n:016x}", 40 * n + 40, 40 * n + 40, ["proposed", "refused", "approved"][n % 3], '{"near": null}', f"Lake {n}", trip))
        world.conn.execute("INSERT INTO almanac.trip_asset (trip_id, asset_id, position, short, chosen, value) SELECT %s, asset_id, position, short, chosen, value FROM almanac.trip_asset WHERE trip_id=%s ORDER BY position LIMIT %s", (f"{n:016x}", trip, n + 1))
    return trip


def test_the_pages_of_trips_are_the_whole_list(world):  # noqa: F811
    many(world)
    site = Site(world.pipe, world.a)
    whole = {t["id"]: t for t in site.trips()}
    first = site.listed({})
    assert sum(first["counts"].values()) >= 7 and first["counts"]["done"] == 2
    for view, n in first["counts"].items():
        for by in ("new", "new~", "big", "prints", "photos"):
            got = pages({"view": view, "by": by, "n": "2"}, site.listed, "trips")
            assert len(got) == n == len({t["id"] for t in got})
            for t in got:
                w = whole[t["id"]]
                assert {k: t[k] for k in TILE} == {k: w[k] for k in TILE} and t["cover"] == _apart(w["cover"], 4)
        dates = [t["first"] for t in pages({"view": view, "n": "2"}, site.listed, "trips")]
        assert dates == sorted(dates, reverse=True)
    assert [t["title"] for t in site.listed({"view": "done", "find": "LAKE 4"})["trips"]] == ["Lake 4"]
    assert site.listed({"find": "no such place"})["trips"] == []
    assert first["counts"]["every"] == sum(t["status"] != "refused" for t in whole.values() if t["parent"] not in whole and t["beside"] not in whole)
    for wrong in ({"view": "all"}, {"by": "name"}, {"skip": "x"}):
        with pytest.raises(ValueError):
            site.listed(wrong)
    assert {t["id"] for t in site.titles()} == set(whole)


def test_one_trip_comes_with_its_parts_and_only_to_those_who_may_see_it(world):  # noqa: F811
    trip = many(world)
    world.conn.execute("UPDATE almanac.trip SET parent=%s, kind='chapter' WHERE id=%s", (trip, f"{0:016x}"))
    site = Site(world.pipe, world.a)
    whole = {t["id"]: t for t in site.trips()}
    got = site.one({"id": trip})
    assert got["trip"] == whole[trip] and [p["id"] for p in got["parts"]] == [f"{0:016x}"] and got["up"] is None
    part = site.one({"id": f"{0:016x}"})
    assert part["up"] == {"id": trip, "title": whole[trip]["title"]} and part["trip"] == whole[f"{0:016x}"]
    assert site.one({"id": "ffffffffffffffff"}) == site.one({}) == {"trip": None} == Site(world.pipe, world.c).one({"id": trip})
    assert not Site(world.pipe, world.c).listed({})["trips"] and Site(world.pipe, world.c).waits() == {"trips": 0, "sheets": 0}


def test_the_pages_of_captions_are_all_of_them(world):  # noqa: F811
    trip, writer = written(world), Writer()
    run(world, writer)
    made = compose.Composer(world.pipe)
    made.compose(trip)
    made.ask(trip, *TRAVEL)
    run(world, writer)
    site = Site(world.pipe, world.a)
    whole, first = site.captions(), site.written({"n": "1"})
    assert first["voice"] == whole["voice"] and sum(first["counts"].values()) == len(whole["captions"])
    got = [c for view in first["counts"] for c in pages({"view": view, "n": "1"}, site.written, "captions")]
    assert sorted(c["id"] for c in got) == sorted(c["id"] for c in whole["captions"]) and all(c in whole["captions"] for c in got)
    assert "voices" not in site.written({"view": first["view"], "skip": "1", "n": "1"})  # it came with the first page
    world.conn.execute("UPDATE almanac.moment SET upload='refused'")
    assert not any(site.written({})["counts"].values())


def test_a_medium_picture_is_made_once_and_made_anew_when_the_photo_changes(tmp_path):
    file, small = tmp_path / "a.jpg", Small(tmp_path / "kept")
    Image.new("RGB", (1440, 1080), "red").save(file)
    first = small.get(file)
    im = Image.open(io.BytesIO(first))
    assert im.format == "WEBP" and max(im.size) == SIDE and len(first) < file.stat().st_size
    (kept,) = (tmp_path / "kept").iterdir()
    kept.write_bytes(b"the copy")
    assert small.get(file) == b"the copy"
    os.utime(kept, (time.time() - KEPT - 9,) * 2)
    assert small.get(file) == first
    Image.new("RGB", (1000, 1000), "blue").save(file)
    assert small.get(file) != first
    (tmp_path / "b.jpg").write_bytes(b"no picture")
    assert small.get(tmp_path / "b.jpg") == b"no picture" and small.get(tmp_path / "none.jpg") is None
