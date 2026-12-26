"""Looking through tags and correcting them: a person's word wins, and only who was there may say it."""
from uuid import UUID

import numpy as np
import pytest
from test_frames import burst
from test_pipeline import world  # noqa: F401
from test_pipeline import work

from almanac import detect, tags
from almanac.similarity import frames
from almanac.web import Site


def laid(world):  # noqa: F811
    raw, first, (sharp, last), others = burst(world)
    world.consent(world.a, world.b)
    world.pipe.build(world.group(), 20)
    trip = world.pipe.trips(world.group().members, "partners")[0]["id"]
    mid = world.conn.execute("SELECT moment_id FROM almanac.moment_asset WHERE asset_id=%s", (sharp,)).fetchone()[0]
    return trip, mid, raw, first, sharp, last, others


def test_the_tags_of_a_trip_are_shown_with_who_said_so(world, dsn):  # noqa: F811
    trip, mid, raw, first, sharp, last, _ = laid(world)
    sheets = dict(world.conn.execute("SELECT id, sheet_sha FROM almanac.moment WHERE sheet_sha IS NOT NULL").fetchall())
    world.pipe.look({world.a, world.b}, sheets, [])
    work(world, dsn)
    site = Site(world.pipe, world.a)
    said = site.post("tags", {"trip": trip})
    assert said["change"] and said["all"] == said["found"] == len(said["sets"])
    one = next(s for s in said["sets"] if s["id"] == mid)
    assert one["asked"] == 2 and not one["typed"] and any(t["on"] and t["by"] == ["x", "y"] for t in one["tags"] if t["list"] == "activity")
    photo = next(x for x in one["photos"] if x["id"] == str(sharp))
    assert photo["frames"][0] == str(sharp) and set(photo["frames"]) == {str(sharp), str(first), str(last)} and photo["kind"]  # the RAW is not listed
    assert str(raw) not in str(one["photos"])
    # Corrected, it stands alone; taken back, the models count again.
    site.post("tag", {"set": mid, "labels": {"activity": ["trail/hiking"], "light": []}})
    now = next(s for s in site.post("tags", {"trip": trip})["sets"] if s["id"] == mid)
    assert now["typed"] and [t["key"] for t in now["tags"] if t["on"]] == ["trail/hiking"]
    assert detect.labels(detect.current(world.conn, mid))["activity"]["yes"] == ["trail/hiking"]
    site.post("tag", {"set": mid, "labels": None})
    assert not next(s for s in site.post("tags", {"trip": trip})["sets"] if s["id"] == mid)["typed"]
    for bad in ({}, {"activity": ["no/such"]}, {"nothing": []}, {"activity": "trail/hiking"}, {"seen": ["x"]}):
        with pytest.raises(ValueError):
            site.post("tag", {"set": mid, "labels": bad})


def test_marks_choose_the_frame_and_what_is_left_out(world):  # noqa: F811
    trip, mid, raw, first, sharp, last, others = laid(world)
    site = Site(world.pipe, world.a)
    album = lambda: {a for a, in world.conn.execute("SELECT asset_id FROM almanac.trip_asset WHERE trip_id=%s", (trip,))}

    def again():
        vecs = world.pipe.library(world.a).vecs
        world.pipe._libraries.clear()
        world.pipe.library(world.a).vecs = vecs
        world.pipe.build(world.group(), 0)
    assert sharp in album() and others[0] in album()
    site.post("mark", {"photo": str(first), "said": {"top": True}})
    site.post("mark", {"photo": str(last), "said": {"top": True}})  # only one frame can stand for a picture
    site.post("mark", {"photo": str(others[0]), "said": {"keep": "out", "kind": "landscape"}})
    again()
    assert last in album() and not album() & {raw, first, sharp, others[0]}
    assert world.conn.execute("SELECT count(*) FROM almanac.photo_mark WHERE said ? 'top'").fetchone()[0] == 1
    shown = {x["id"]: x for s in site.post("tags", {"trip": trip})["sets"] for x in s["photos"]}
    assert shown[str(others[0])]["kind"] == "landscape" and shown[str(others[0])]["said"]["keep"] == "out"  # still there to change one's mind
    site.post("mark", {"photo": str(last), "said": {"keep": "out"}})
    site.post("mark", {"photo": str(others[0]), "said": None})
    again()
    assert sharp in album() and last not in album() and others[0] in album()
    for bad in ({}, {"keep": "super"}, {"top": False}, {"kind": "x"}, {"more": 1}, []):
        with pytest.raises(ValueError):
            site.post("mark", {"photo": str(sharp), "said": bad})


def test_a_frame_to_leave_out_is_never_the_best_one():
    said = lambda x: {"part": x, "all": x, "whole": x, "faces": []}
    assert frames.best_first([0, 1, 2], [-1, 0, 0], "landscape", [said(9), said(1), said(2)]) == [2, 0, 1]
    assert frames.best_first([0, 1], [-1, -1], "landscape", [None, None]) == [0, 1]


def test_tags_are_only_for_who_may_see_the_photos(world):  # noqa: F811
    trip, mid, _, _, sharp, *_ = laid(world)
    partner = Site(world.pipe, world.b)
    assert partner.post("tags", {"trip": trip})["change"] and partner.picture(f"tag/{sharp}.jpg") and partner.picture(f"quality/{sharp}.jpg")
    for who in (world.c, world.stranger):
        other = Site(world.pipe, who)
        assert other.picture(f"tag/{sharp}.jpg") is None and other.picture(f"quality/{sharp}.jpg") is None
        for path, body in (("tags", {"trip": trip}), ("tag", {"set": mid, "labels": {"activity": []}}), ("mark", {"photo": str(sharp), "said": {"keep": "out"}})):
            with pytest.raises(ValueError):
                other.post(path, body)
    partner.post("tags", {"trip": trip})  # just listed: what may be seen is asked again all the same
    world.conn.execute("UPDATE almanac.moment_asset SET left_out='kept private' WHERE asset_id=%s", (sharp,))
    assert partner._listed[sharp] and partner.picture(f"tag/{sharp}.jpg") is None
    site = Site(world.pipe, world.a)
    assert site.picture(f"tag/{sharp}.jpg") is None and str(sharp) not in str(site.post("tags", {"trip": trip}))
    with pytest.raises(ValueError):
        site.post("mark", {"photo": str(sharp), "said": {"keep": "out"}})
    world.conn.execute('DELETE FROM public.partner WHERE "sharedById"=%s', (world.a,))
    assert Site(world.pipe, world.b).picture(f"tag/{sharp}.jpg") is None
    world.conn.execute("UPDATE almanac.moment_asset SET left_out=NULL WHERE asset_id=%s", (sharp,))
    assert partner.picture(f"tag/{sharp}.jpg") is None  # no longer shared


def test_the_server_says_soft_only_of_the_softest_of_a_kind():
    said = lambda x, light=0.5: {"part": x, "all": x, "whole": x, "faces": [], "light": light, "white": 0.0, "black": 0.0}
    assert tags.guess("landscape", said(1), {"landscape": 2.0}) == {"focus": "soft", "light": "good"}
    assert tags.guess("landscape", said(3, 0.1), {"landscape": 2.0}) == {"focus": "sharp", "light": "dark"}
    assert tags.guess("landscape", said(3), {}) == {"light": "good"} and tags.guess("stars", said(0, 0.01), {"stars": 5}) == {} and tags.guess(None, None, {}) == {}


def test_a_new_sheet_ends_the_go_ahead_and_the_models_are_asked_again(world, dsn):  # noqa: F811
    trip, mid, *_ = laid(world)
    conn, pipe = world.conn, world.pipe
    sha, tiles = conn.execute("SELECT sheet_sha, tiles FROM almanac.moment WHERE id=%s", (mid,)).fetchone()
    pipe.look({world.a}, {mid: sha}, [])
    work(world, dsn)
    assert set(detect.asked(conn, mid)) == {"x", "y"}
    conn.execute("UPDATE almanac.answer SET tiles=NULL")  # from the time before tiles were kept
    assert detect.asked(conn, mid) == {} and set(detect.current(conn, mid)) == {"x", "y"}
    assert pipe.prepare([mid]) == 0 and pipe.redraw([mid]) == 1
    assert conn.execute("SELECT upload, allowed_sha, sheet_sha IS NOT NULL FROM almanac.moment WHERE id=%s", (mid,)).fetchone() == ("waiting", None, True)
    assert mid in {s["id"] for s in Site(pipe, world.a).sets()}
