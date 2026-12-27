"""Why a photo stayed out, what is in instead, and taking another one in its place."""
import numpy as np
import pytest

from almanac import choose, left
from almanac.web import Site

from test_pipeline import world  # noqa: F401
from test_tags import laid


def row(id, in_=False, value=7.0, moment="m", said=False, kind="candid", quality=6, by="models"):
    return {"id": id, "moment": moment, "in": in_, "said": said, "kind": kind, "quality": quality, "by": by, "value": value}


def test_every_photo_that_stays_out_has_its_reason_and_the_one_that_is_in_instead():
    a, near, far = np.array([1.0, 0, 0]), np.array([0.99, 0.141, 0]), np.array([0, 1.0, 0])
    rows = [row("in", True), row("twin"), row("dull twin", value=4), row("dull", value=5.9), row("guess", value=5.5, by="server"), row("sign", kind="record", quality=5),
            row("mine", said=True), row("elsewhere", moment="other"), row("blind")]
    vecs = {"in": a, "twin": near, "dull twin": near, "dull": far, "guess": near, "sign": far, "mine": near, "elsewhere": near}
    out = left.lost(rows, vecs)
    assert {k: (v["why"], v["to"]) for k, v in out.items()} == {
        "twin": ("better", "in"), "dull twin": ("line", "in"), "dull": ("line", None), "guess": ("better", "in"), "sign": ("paper", None), "mine": ("you", "in"), "elsewhere": ("again", None), "blind": ("again", None)}


def test_the_page_tells_the_reason_and_shows_the_frames_behind(world, monkeypatch):  # noqa: F811
    trip, mid, raw, first, sharp, last, others = laid(world)
    site, conn = Site(world.pipe, world.a), world.conn
    conn.execute("UPDATE almanac.trip_asset SET chosen=NULL, value=5, facts=jsonb_build_object('quality', 5, 'by', 'models', 'kind', 'candid') WHERE trip_id=%s", (trip,))
    conn.execute("UPDATE almanac.trip_asset SET chosen='album', value=7 WHERE trip_id=%s AND asset_id=%s", (trip, sharp))
    now = {x["id"]: x for x in site.post("picks", {"trip": trip})["photos"]}
    assert set(now[str(sharp)]["frames"]) == {str(first), str(last)}, "and not the RAW file"
    assert "lost" not in now[str(sharp)] and now[str(sharp)]["by"] == "like", "no model looked at it itself"
    assert now[str(others[0])]["lost"]["why"] == "line"
    assert site._shown_tag(first), "a frame that is listed may be looked at"
    site.post("pick", {"photo": str(others[0]), "chosen": None})
    assert {x["id"]: x for x in site.post("picks", {"trip": trip})["photos"]}[str(others[0])]["lost"]["why"] == "you"


def test_another_photo_takes_the_place_of_the_one_that_is_in(world):  # noqa: F811
    trip, mid, raw, first, sharp, last, others = laid(world)
    site, conn = Site(world.pipe, world.a), world.conn
    state = lambda a: conn.execute("SELECT chosen FROM almanac.trip_asset WHERE trip_id=%s AND asset_id=%s", (trip, a)).fetchone()
    conn.execute("UPDATE almanac.trip_asset SET chosen='print', value=8 WHERE trip_id=%s AND asset_id=%s", (trip, sharp))
    conn.execute("UPDATE almanac.trip_asset SET chosen=NULL, value=5 WHERE trip_id=%s AND asset_id=%s", (trip, others[0]))
    ask = lambda who, photo, instead: who.post("swap", {"trip": trip, "photo": str(photo), "instead": str(instead)})
    ask(site, sharp, others[0])
    assert state(sharp) == (None,) and state(others[0]) == ("print",)
    with pytest.raises(ValueError, match="not in the album"):
        ask(site, sharp, others[1])
    with pytest.raises(ValueError):
        ask(site, others[0], first)  # a frame of another shot
    assert state(others[0]) == ("print",), "nothing is done by halves"
    with pytest.raises(ValueError):
        ask(Site(world.pipe, world.stranger), others[0], sharp)


def test_another_frame_stands_for_the_shot_at_once_and_after_the_next_sorting(world):  # noqa: F811
    trip, mid, raw, first, sharp, last, others = laid(world)
    site, conn = Site(world.pipe, world.a), world.conn
    vecs = world.pipe.library(world.a).vecs
    behind = lambda: dict(conn.execute("SELECT asset_id, behind FROM almanac.moment_asset WHERE behind IS NOT NULL").fetchall())
    site.post("pick", {"photo": str(sharp), "chosen": "print"})
    site.post("swap", {"trip": trip, "photo": str(sharp), "instead": str(first)})
    assert behind() == {raw: first, sharp: first, last: first} and world.pipe.library(world.a).behind[str(sharp)] == str(first)
    there = lambda: {a: c for a, c in conn.execute("SELECT asset_id, chosen FROM almanac.trip_asset")}
    assert there()[first] == "print" and sharp not in there()
    world.pipe._libraries.clear()
    world.pipe.library(world.a).vecs = vecs
    world.pipe.build(world.group(), 0)
    assert behind() == {raw: first, sharp: first, last: first} and first in there() and sharp not in there()
    choose.run(world.pipe, [t for t, in conn.execute("SELECT id FROM almanac.trip")])
    assert there()[first] == "print", "what was said of the shot goes with it"
