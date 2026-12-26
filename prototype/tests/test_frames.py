"""Frames of one picture are put together before anything else, and one of them stands for all."""
from types import SimpleNamespace

import numpy as np
from PIL import ImageFilter
from test_pipeline import FAR, work, world  # noqa: F401
from test_quality import noise
from test_raw import Immich, pair

from almanac import worker
from almanac.jobs import Queue
from almanac.similarity import frames
from almanac.web import Site


def person(when, vecs, camera=None):
    ids = [str(n) for n in range(len(when))]
    return SimpleNamespace(rows={"id": ids, "camera": camera or ["Cam"] * len(when)}, when=when, vecs=np.asarray(vecs, np.float32), finished=dict)


def test_frames_of_one_picture_are_near_in_time_alike_and_from_one_camera():
    a, b = np.eye(4)[0], np.eye(4)[1]
    p = person([0, 5, 8, 200, 400, 410, 420], [a, a, b, a, a, a, np.zeros(4)], ["Cam"] * 5 + ["Other", "Cam"])
    assert frames.stacked(p, range(7)) == [[0, 1, 3], [2], [4], [5], [6]]  # turned away and back; too late; another camera; no vector yet
    assert frames.stacked(p, [1, 2, 3]) == [[1, 3], [2]]                   # what is held back is in no stack
    turn = [[np.cos(x), np.sin(x), 0, 0] for x in (0, 0.25, 0.5)]
    assert frames.stacked(person([0, 1, 2], turn), range(3)) == [[0, 1], [2]]  # compared with the first, not with the one before


def test_the_marked_frame_wins_then_the_clearly_sharper_one_then_the_first():
    said = lambda sharp: {"part": sharp, "all": sharp, "whole": sharp, "faces": []}
    assert frames.best_first([3, 4, 5], [0] * 6, "landscape", [said(1), said(2), said(1)]) == [4, 3, 5]
    assert frames.best_first([3, 4, 5], [0, 0, 0, 0, 0, 1], "landscape", [said(1), said(2), said(1)]) == [5, 3, 4]
    assert frames.best_first([3, 4], [0] * 6, "landscape", [said(1), said(1.05)]) == [3, 4]
    assert frames.best_first([3, 4], [0] * 6, "landscape", [said(1), None]) == [3, 4]
    assert frames.best_first([3, 4], [0] * 6, "stars", [said(1), said(2)]) == [3, 4]  # blur says nothing there


def burst(world, minutes=100):  # noqa: F811
    """Three frames of one view, the second one sharp, the first also saved as RAW, and four other pictures."""
    raw, first = pair(world, 31, minutes, "PXL_20230601_111112123")
    rest = [world.photo(world.a, 31, FAR, "Faraway", "Beyond", minutes=minutes + n) for n in (1, 2)]
    others = [world.photo(world.a, 31, FAR, "Faraway", "Beyond", minutes=minutes + n) for n in (3, 4, 5, 6)]
    noise((400, 300)).save(world.folder / "sharp.jpg")
    noise((400, 300)).filter(ImageFilter.GaussianBlur(5)).save(world.folder / "soft.jpg")
    for i in (raw, first, *rest):
        world.conn.execute("UPDATE public.asset_file SET path=%s WHERE \"assetId\"=%s", ("/up/sharp.jpg" if i == rest[0] else "/up/soft.jpg", i))
    world.pipe.tagger.text = lambda phrases: np.eye(512, dtype=np.float32)[: len(phrases)] * 0.5
    p = world.pipe.library(world.a)
    p.vecs = np.eye(512, dtype=np.float32)[100 + np.arange(len(p))]
    for i in (raw, first, *rest):
        p.vecs[p.rows["id"].index(str(i))] = np.eye(512)[99]
    return raw, first, rest, others


def test_one_frame_stands_for_a_picture_on_the_sheet_in_the_album_and_in_the_votes(world, dsn):  # noqa: F811
    raw, first, (sharp, last), others = burst(world)
    world.consent(world.a, world.b)
    world.pipe.build(world.group(), 20)
    behind = {a: b for a, b in world.conn.execute("SELECT asset_id, behind FROM almanac.moment_asset WHERE behind IS NOT NULL")}
    assert behind == {raw: sharp, first: sharp, last: sharp}
    album = {a for a, in world.conn.execute("SELECT asset_id FROM almanac.trip_asset")}
    assert sharp in album and not album & {raw, first, last} and set(others) <= album
    mid, tiles, context, sha = world.conn.execute("SELECT m.id, m.tiles, m.context, m.sheet_sha FROM almanac.moment m JOIN almanac.moment_asset a ON a.moment_id=m.id WHERE a.asset_id=%s", (sharp,)).fetchone()
    assert [t for t in tiles if t in {raw, first, sharp, last}] == [sharp] and context["pictures"] == context["photos"] - 3
    assert len(set(tiles)) == len(tiles) == min(12, context["pictures"])
    # The sheet somebody allowed stays, and an answer keeps the tiles it speaks of.
    world.pipe.look({world.a}, {mid: sha}, [])
    work(world, dsn)
    assert {tuple(t) for t, in world.conn.execute("SELECT tiles FROM almanac.answer WHERE moment_id=%s", (mid,))} == {tuple(tiles)}
    world.conn.execute("UPDATE almanac.moment SET tiles=%s WHERE id=%s", (tiles[::-1], mid))
    world.pipe.prepare([mid])
    assert world.conn.execute("SELECT upload, sheet_sha, tiles FROM almanac.moment WHERE id=%s", (mid,)).fetchone() == ("allowed", sha, tiles[::-1])


def test_another_frame_takes_over_when_the_best_one_is_kept_private(world):  # noqa: F811
    raw, first, (sharp, last), _ = burst(world)
    world.pipe.build(world.group(), 0)
    vecs = world.pipe.library(world.a).vecs
    world.conn.execute("INSERT INTO almanac.reviewed_asset (asset_id, owner_id, fine) VALUES (%s,%s,false)", (sharp, world.a))
    world.pipe._libraries.clear()
    world.pipe.library(world.a).vecs = vecs
    world.pipe.build(world.group(), 0)
    album = {a for a, in world.conn.execute("SELECT asset_id FROM almanac.trip_asset")}
    assert sharp not in album and first in album and not album & {raw, last}
    assert not world.conn.execute("SELECT 1 FROM almanac.moment_asset WHERE behind=%s", (sharp,)).fetchone()


def test_bursts_go_to_immich_only_when_asked_for_and_the_old_stacks_go_first(world, monkeypatch):  # noqa: F811
    raw, first, (sharp, last), others = burst(world)
    world.pipe.build(world.group(), 0)
    site, queue, immich = Site(world.pipe, world.a), Queue(world.conn), Immich(world.a)
    for i in (raw, first, sharp, last, *others):
        immich.add(str(i))
    monkeypatch.setattr(worker, "ImmichAPI", lambda url, key: immich)
    monkeypatch.setenv("IMMICH_API_KEYS", '{"%s": "k"}' % world.a)

    def run():
        world.conn.execute("UPDATE almanac.job SET run_after=now() WHERE state='queued'")
        while job := queue.claim("stack"):
            worker.handle(world.conn, world.settings, {}, queue, job)
    said = site.stacks()
    assert (said["shots"], said["bursts"], said["frames"], said["on"]) == (1, 1, 4, False)
    site.post("stacks", {"on": True})
    run()
    assert list(immich.stacks.values()) == [[str(first), str(raw)]] and not site.stacks()["with_bursts"]
    site.post("stacks", {"on": True, "bursts": True})
    for _ in range(3):
        run()
    one, = immich.stacks.values()
    assert one[0] == str(sharp) and set(one) == {str(x) for x in (raw, first, sharp, last)} and one[-1] == str(raw)
    assert site.stacks()["with_bursts"] and site.stacks()["made"] == 1
    site.post("profile", {"consent": True})
    assert site.stacks()["with_bursts"]
    site.post("stacks", {"on": False})
    run()
    assert not immich.stacks and not site.stacks()["on"]
