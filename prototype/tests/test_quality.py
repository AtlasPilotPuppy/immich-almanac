import json
from datetime import timedelta
from uuid import UUID

import numpy as np
import pytest
from PIL import Image, ImageFilter
from test_pipeline import World, world  # noqa: F401

from almanac import quality
from almanac.quality import ask
from almanac.web import Site


def noise(size=(1200, 900), seed=0):
    rng = np.random.default_rng(seed)
    small = Image.fromarray(rng.integers(0, 255, (size[1] // 6, size[0] // 6), np.uint8).astype(np.uint8))
    return small.resize(size, Image.Resampling.NEAREST)


@pytest.fixture
def shots(tmp_path):
    sharp = noise()
    soft = sharp.filter(ImageFilter.GaussianBlur(8))
    subject = soft.copy()
    subject.paste(sharp.crop((300, 200, 700, 700)), (300, 200))  # a sharp subject before a soft background
    out = {}
    for name, image in {"sharp": sharp, "soft": soft, "subject": subject, "black": Image.new("L", (1200, 900), 2)}.items():
        image.save(tmp_path / f"{name}.png")
        out[name] = tmp_path / f"{name}.png"
    return out


def test_blur_is_judged_where_it_matters_for_this_kind_of_photo(shots):
    said = {k: quality.measure(p) for k, p in shots.items()}
    # A soft background is no fault in a close-up, and is one in a landscape.
    assert quality.focus("detail", said["subject"]) == pytest.approx(quality.focus("detail", said["sharp"]), abs=0.1)
    assert quality.focus("landscape", said["subject"]) < quality.focus("landscape", said["sharp"]) - 0.5
    assert quality.focus("detail", said["soft"]) < quality.focus("detail", said["subject"]) - 0.5
    assert quality.focus("stars", said["soft"]) is None  # blur says nothing about the Milky Way
    assert said["black"]["black"] == 1 and said["sharp"]["black"] < 0.1


def test_a_missed_face_counts_although_the_background_is_sharp(shots, tmp_path):
    face, box = (0.25, 0.22, 0.58, 0.77), (300, 200, 700, 700)
    missed = Image.open(shots["sharp"]).copy()
    missed.paste(Image.open(shots["soft"]).crop(box), box[:2])
    missed.save(tmp_path / "missed.png")
    good, bad = quality.measure(shots["subject"], [face]), quality.measure(tmp_path / "missed.png", [face])
    assert quality.focus("portrait", good) > quality.focus("portrait", bad) + 0.5
    assert quality.focus("landscape", good) < quality.focus("landscape", bad)
    assert quality.sharpest("portrait", [bad, good]) == 1 and quality.sharpest("portrait", [good, good]) is None
    assert not quality.measure(shots["sharp"], [(0.5, 0.5, 0.51, 0.51)])["faces"]  # too small to say anything


def test_frames_are_compared_by_one_measure():
    face, none = {"faces": [[0.1, 3.0, 0.5]], "part": 2.0, "all": 1}, {"faces": [], "part": 2.05, "all": 1}
    assert quality.sharpest("portrait", [none, face]) is None  # a face score is not comparable with the rest of a photo


def test_the_kind_follows_faces_and_exposure_time():
    phrases = [(k, x) for k, v in quality.KINDS.items() for x in v["looks"]]
    text = lambda asked: np.stack([np.eye(12)[list(quality.KINDS).index(k)] for k, _ in phrases])
    vec = np.zeros((3, 12))
    vec[:, list(quality.KINDS).index("portrait")] = 0.60
    vec[:, list(quality.KINDS).index("group")] = 0.59
    vec[:, list(quality.KINDS).index("stars")] = 0.58
    kind, sure = quality.kinds(vec, text, np.array([1, 8, 0]), np.array([np.nan, 0.01, 20.0]))
    assert kind == ["portrait", "group", "stars"] and (sure <= 1).all()


def test_every_kind_and_question_can_be_shown():
    for k in quality.KINDS.values():
        assert k["name"] and k["good"] and k["looks"] and k["focus"] in ("face", "part", "all", "none")
    assert all(len(q["options"]) <= 4 for q in quality.QUESTIONS.values())


def test_a_person_judges_photos_that_stay_theirs_to_see(world):  # noqa: F811
    vec = np.zeros(512, np.float32)
    vec[0] = 1
    noise((400, 300)).save(world.folder / "small.jpg")
    world.pipe.tagger.text = lambda phrases: np.eye(512, dtype=np.float32)[: len(phrases)] * 0.5
    for g in world.pipe.groups_of(world.a):
        world.pipe.build(g, 0)
    for owner in (world.a, world.b):
        world.pipe.library(owner).vecs[:] = vec
    n = ask.prepare(world.pipe, world.a, each=4, bursts=0)
    site, other = Site(world.pipe, world.a), Site(world.pipe, world.stranger)
    said = site.quality()
    assert n == len(said["tasks"]) > 0 and not other.quality()["tasks"]
    assert "rank" not in json.dumps(said["tasks"]) and "sure" not in json.dumps(said["tasks"])  # its own idea is not told
    task = said["tasks"][0]
    photo = task["photos"][0]
    assert site.picture(f"quality/{photo}.jpg") and not other.picture(f"quality/{photo}.jpg")
    unasked = next(str(a) for a, in world.conn.execute("SELECT asset_id FROM almanac.moment_asset") if str(a) not in json.dumps(said["tasks"]))
    assert site.picture(f"quality/{unasked}.jpg") is None
    good = {"kind": "landscape", "focus": "sharp", "subject": "clear", "light": "mood", "keep": "album"}
    for bad in ({**good, "keep": "super"}, {"best": [0]}, {**good, "more": 1}, {}):
        with pytest.raises(ValueError):
            site.post("quality", {"id": task["id"], "answer": bad})
    with pytest.raises(ValueError):
        other.post("quality", {"id": task["id"], "answer": good})
    site.post("quality", {"id": task["id"], "answer": good})
    ask.prepare(world.pipe, world.a, each=4, bursts=0, seed=2)  # laid out again: the answer stays
    assert next(t for t in site.quality()["tasks"] if t["id"] == task["id"])["answer"] == good
    world.conn.execute("UPDATE almanac.moment_asset SET left_out='maybe private' WHERE asset_id=%s", (UUID(photo),))
    assert site.picture(f"quality/{photo}.jpg") is None and photo not in json.dumps(site.quality())


def test_bursts_are_frames_close_in_time_that_look_alike():
    vecs = np.array([[1, 0], [1, 0], [0, 1], [0, 1], [0, 1]], float)
    assert ask._bursts(np.array([0, 5, 8, 30, 33]), vecs, range(5)) == [[0, 1], [3, 4]]

