import io
import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import UUID

import jsonschema
import numpy as np
import pytest
from PIL import Image, ImageFilter
from test_pipeline import World, world  # noqa: F401

from almanac import profile, quality
from almanac.config import ModelSpec
from almanac.quality import ask, critic, facts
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
        assert set(k["weigh"]) <= set(quality.DIMENSIONS) and k.get("who", "people") in quality.CONTRACT["who"]
    assert all(len(q["options"]) <= 4 for q in quality.QUESTIONS.values())
    assert [int(n) for n in quality.SCALE] == list(range(11)) and all(quality.SCALE.values())
    for d in quality.DIMENSIONS.values():
        assert d["name"] and d["low"] and d["high"] and d["part"] in ("craft", "light", "picture", "meaning")
        assert not set(d.get("faults", {})) & set(d.get("strengths", {}))  # one list of marks for both


def test_a_herd_is_no_group_of_people():
    looks = [(k, x) for k, v in quality.KINDS.items() for x in v["looks"]]
    names, who = list(quality.KINDS), list(quality.CONTRACT["who"])
    def text(asked):
        of = [names.index(k) for k, _ in looks] if len(asked) == len(looks) else [12 + who.index(k) for k, v in quality.CONTRACT["who"].items() for _ in v]
        return np.eye(15)[of]
    herd = np.zeros(15)
    herd[names.index("group")], herd[names.index("animal")], herd[12 + who.index("animal")] = 0.30, 0.27, 0.30  # posing together, but of animals
    family = herd.copy()
    kind, _ = quality.kinds(np.stack([herd, family]), text, np.array([0, 4]), np.array([np.nan, np.nan]))
    assert kind == ["animal", "group"]  # recognised faces are people


def test_the_technical_score_follows_sharpness_and_needs_its_own_model(shots):
    look = np.zeros(512)
    look[0] = 1
    sharp, soft = (quality.technical(look, quality.measure(shots[k])) for k in ("sharp", "soft"))
    assert 0 <= soft < sharp <= 10
    assert quality.technical(look, quality.measure(shots["sharp"]), "stars") is None and quality.technical(look, quality.measure(shots["sharp"]), "animal") == sharp
    assert quality.technical(np.ones(768), quality.measure(shots["sharp"])) is None and quality.technical(np.zeros(512), quality.measure(shots["sharp"])) is None


def test_the_file_tells_what_the_photo_can_be_used_for():
    file = {"camera": "Maker One", "f": 2.8, "shutter": "1/20", "iso": 6400, "focal": 100, "width": 6000, "height": 4000, "lat": 0.0, "lon": 0.0, "utc": datetime(2024, 3, 20, 18, 0, tzinfo=UTC)}
    said = facts.of_file(file)
    assert said[0] == "Maker One, 100 mm, f/2.8, 1/20 s, ISO 6400" and "24 megapixels: enough for 51 x 34 cm in the hand, 102 x 68 cm on a wall" in said
    assert any("longer than a hand" in x for x in said) and any("golden hour" in x for x in said) and any("ISO" in x and "grain" in x for x in said)
    assert facts.of_file(dict.fromkeys(file)) == []
    assert not facts.shaky(100, 1 / 200) and not facts.shaky(5, 1 / 30) and facts.shaky(5, 0.5) and not facts.shaky(5, None)


def test_measurements_are_told_where_they_belong(shots):
    m = quality.measure(shots["black"], [(0.0, 0.2, 0.3, 0.6)])
    said = facts.of_pixels("portrait", m)
    assert set(said) <= set(quality.DIMENSIONS) and "A face touches the edge" in said["composition"] and any("black" in x for x in said["exposure"])
    lean = {**m, "lean": 3.0}
    assert any("horizon" in x for x in facts.of_pixels("landscape", lean)["composition"]) and not any("horizon" in x for x in facts.of_pixels("action", lean)["composition"])
    best = facts.of_pixels("landscape", {**quality.measure(shots["sharp"])}, sorted([0.1] * 40))
    assert "Sharper than 100% of your photos of this kind" in best["sharpness"]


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
    assert all(set(t) == {"id", "photos", "kind", "answer", "allowed", "open", "draft", "file", "measured", "technical", "worth"} for t in said["tasks"])  # not how the server ranked them
    task = said["tasks"][0]
    photo = task["photos"][0]
    assert site.picture(f"quality/{photo}.jpg") and not other.picture(f"quality/{photo}.jpg")
    unasked = next(str(a) for a, in world.conn.execute("SELECT asset_id FROM almanac.moment_asset") if str(a) not in json.dumps(said["tasks"]))
    assert site.picture(f"quality/{unasked}.jpg") is None
    good = {"kind": "landscape", "score": 7, "keep": "album", "scores": {"light": 9, "composition": 6}, "marks": {"light": ["golden"], "composition": ["crooked", "lines"]}}
    for bad in ({**good, "keep": "super"}, {"best": [0]}, {**good, "more": 1}, {}, {**good, "score": 11}, {**good, "score": True}, {**good, "scores": {"smell": 3}}, {**good, "scores": {"light": 7.5}},
                {**good, "marks": {"light": ["crooked"]}}, {**good, "marks": {"light": "golden"}}, {**good, "marks": {"light": [["golden"]]}}, {k: v for k, v in good.items() if k != "score"}):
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


def said_by(score, mark, kind="animal"):
    return {"feeling": 7 if score > 6 else 4, "expresses": ["nothing", "funny", "cute"] if score > 6 else ["funny"], "why": "Fence in front, good light.", "kind": kind, "score": score, **{k: {"score": score, "marks": ["golden", *mark] if k == "light" else []} for k in quality.DIMENSIONS}}


def test_critics_draft_and_a_person_corrects(world):  # noqa: F811
    vec = np.zeros(512, np.float32)
    vec[0] = 1
    noise((400, 300)).save(world.folder / "small.jpg")
    world.pipe.tagger.text = lambda phrases: np.eye(512, dtype=np.float32)[: len(phrases)] * 0.5
    for g in world.pipe.groups_of(world.a):
        world.pipe.build(g, 0)
    for owner in (world.a, world.b):
        world.pipe.library(owner).vecs[:] = vec
    ask.prepare(world.pipe, world.a, each=8, bursts=0)
    ids = [t["photos"][0] for t in ask.tasks(world.pipe, world.a)]
    assert len(ids) > 4
    world.conn.execute("UPDATE almanac.moment_asset SET left_out='maybe private' WHERE asset_id=%s", (UUID(ids[0]),))
    sent = []

    class Two:
        conn = world.conn

        def run(self, model, request, owners):
            sent.append((model.id, request, owners))
            if model.id == "two" and len(sent) == 2:  # while it runs, somebody refuses the next one
                world.conn.execute("INSERT INTO almanac.refused_asset SELECT a.asset_id, m.owner_id FROM almanac.moment_asset a JOIN almanac.moment m ON m.id = a.moment_id WHERE a.asset_id=%s", (UUID(ids[3]),))
            return said_by(6, ["dull"]) if model.id == "one" else said_by(7, [])
    spec = lambda i: ModelSpec(provider="x", id=i, usd_per_mtok_in=1, usd_per_mtok_out=1, tokens_per_image=1)
    world.pipe.settings = replace(world.pipe.settings, critics=["one", "two"], models={"one": spec("one"), "two": spec("two")})
    assert ask.draft(world.pipe, world.a, Two, workers=1) == {} and not sent  # laid out is not allowed
    site, other = Site(world.pipe, world.a), Site(world.pipe, world.stranger)
    tasks = [t["id"] for t in ask.tasks(world.pipe, world.a)]
    assert site.quality()["critics"] == ["x"] and other.post("drafts", {"tasks": tasks, "to": ["x"], "what": ask.WHAT}) == {"allowed": 0}
    with pytest.raises(ValueError):
        site.post("drafts", {"tasks": tasks, "to": ["y"], "what": ask.WHAT})  # the page named somebody else
    assert site.post("drafts", {"tasks": tasks[:-1], "to": ["x"], "what": ask.WHAT}) == {"allowed": len(tasks) - 1}  # one stays here
    world.conn.execute("UPDATE almanac.moment_asset SET left_out='maybe private' WHERE asset_id=%s", (UUID(ids[1]),))
    for less in (None, "photo, measurements"):  # an older page, which said less
        with pytest.raises(ValueError):
            site.post("drafts", {"tasks": tasks, "to": ["x"], "what": less})
    world.conn.execute("UPDATE almanac.quality_task SET allowed_what=NULL")
    assert ask.draft(world.pipe, world.a, Two, workers=1) == {} and not sent and not any(t["allowed"] for t in site.quality()["tasks"])  # an old go-ahead does not cover more
    world.conn.execute("UPDATE almanac.quality_task SET allowed_what=%s WHERE allowed_by IS NOT NULL", (ask.WHAT,))
    done = ask.draft(world.pipe, world.a, Two, workers=1)
    assert done == {"not sent": 2, "drafted": len(tasks) - 3} and len(sent) == 2 * (len(tasks) - 3)  # not the held back, the refused, the one kept here
    n = len(sent)
    small = Image.open(io.BytesIO(sent[0][1].images[0]))
    assert max(small.size) <= 768 and not small.getexif() and all(len(o) == 1 for _, _, o in sent)
    for _, r, _ in sent:  # nothing of the file but what was measured
        assert not any(x in r.prompt for x in ("Sun ", "ISO 1", "f/", *ids))
    first = next(t for t in site.quality()["tasks"] if t["draft"])
    assert first["draft"]["score"] == 6.5 and first["draft"]["marks"] == {"light": ["golden"]} and first["draft"]["kind"] == "animal"
    good = {"kind": "animal", "score": 8, "keep": "album", "scores": {k: 7 for k in quality.DIMENSIONS} | {"light": 3}}
    shown = {"score": 7} | {k: 7 for k in quality.DIMENSIONS}
    say = lambda answer, shown=None, moved=None: site.post("quality", {"id": first["id"], "answer": answer, "shown": shown, "moved": moved})["shift"]
    assert say(good) == {}  # nothing is known of what was shown
    same = good | {"score": 7, "scores": {k: 7 for k in quality.DIMENSIONS}}
    assert set(say(same, shown).values()) == {0}  # the draft was 6.5: agreeing with a rounded number moves nothing
    assert say(same, shown, {"score": 0.4})["score"] < 0.4  # nor does agreeing with a moved one move it further
    shift = say(good, shown)
    assert shift["score"] == 0.2 and shift["light"] == -0.8 and shift["story"] == 0  # one correction moves the drafts a little
    assert say(good | {"score": 9})["score"] == 0.4  # changed later: still against what was shown first
    for bad in ({"score": 7.5}, {"other": 3}, [1]):
        with pytest.raises(ValueError):
            say(good, bad)
    ask.draft(world.pipe, world.a, Two, workers=1)
    assert len(sent) == n  # nothing is paid for twice
    # A draft made without knowing the occasion may be made again, after a new go-ahead, unless the person has answered.
    world.conn.execute("UPDATE almanac.quality_task SET drafted_by='one+two', allowed_by=NULL WHERE draft IS NOT NULL")
    again = [t["id"] for t in site.quality()["tasks"] if t["open"] and t["draft"]]
    assert first["id"] not in again and again
    assert "drafted" not in ask.draft(world.pipe, world.a, Two, workers=1) and len(sent) == n
    assert site.post("drafts", {"tasks": [*again, first["id"]], "to": ["x"], "what": ask.WHAT}) == {"allowed": len(again)}


def test_critics_are_told_the_occasion_as_far_as_the_owner_allows():
    c = {"taken": "Taken: Sunday, December, from 21:00, over 9 minutes; 8 photos.", "towns": ["Hilltown, United States"], "tags": "New Year's Eve 0.27", "spot": [1.23, 4.56],
         "places": [{"name": "Hill Field", "kind": "small airfield", "km": 1.0}, {"name": "Hill Resort", "kind": "ski resort", "km": 1.4}],
         "days": [{"name": "New Year's Eve", "looks": "fireworks", "likely": True}]}
    full, kind, off = (ask.about(c, x) for x in ("coordinates", "kind", "off"))
    assert "New Year's Eve." in full and "Hill Resort" in full and "Hilltown" in full and "1.23" in full
    assert "ski resort" in kind and not any(x in kind for x in ("Hill", "1.23"))
    assert not any(x in off for x in ("ski", "Hill", "United", "calendar", "1.23")) and "December" in off
    assert ask.occasion(c) == ["New Year's Eve, and the photos look like it", "At or near Hilltown, United States, Hill Resort (ski resort), Hill Field (small airfield)"]
    assert "Hill Resort" in critic.request(b"x", {}, None, full).prompt and "ABOUT THE PHOTO" not in critic.request(b"x", {}, None).prompt
    assert "Zoe" not in ask.about(c | {"tags": "climbing with Zoe 0.40, New Year's Eve 0.27"}, "coordinates")  # a tag somebody added
    assert ask.about({"photos": 2}, "coordinates") == "" and ask.occasion({"photos": 2}) == []


def test_critics_who_disagree_leave_the_kind_to_the_server():
    a, b = critic.draft(said_by(4, [])), critic.draft(said_by(6, [], "group"))
    assert critic.together([a, b], "landscape")["kind"] == "landscape" and critic.together([a, b], "landscape")["score"] == 5 and critic.together([a], "landscape") == a
    r = critic.request(b"x", {"light": ["Faces are very dark"]}, 5.5)
    jsonschema.validate(said_by(4, ["dull"]), r.schema)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(said_by(11, []), r.schema)
    both = critic.together([critic.draft(said_by(4, [])), critic.draft(said_by(7, []))], "animal")
    assert both["feeling"] == 5.5 and both["expresses"] == ["funny"] and critic.draft(said_by(7, []))["expresses"] == ["funny", "cute"]  # what they agree on; nothing stands alone
    assert "Light: Faces are very dark" in r.prompt and "5.5 of 10" in r.prompt


def test_the_strictest_place_setting_counts_when_a_photo_is_sent(world):  # noqa: F811
    for g in world.pipe.groups_of(world.a):
        world.pipe.build(g, 0)
    photo, owner, context = world.conn.execute("SELECT a.asset_id, m.owner_id, m.context FROM almanac.moment_asset a JOIN almanac.moment m ON m.id = a.moment_id WHERE m.context ? 'taken' AND m.context->'towns' <> '[]' LIMIT 1").fetchone()
    town = context["towns"][0]
    world.conn.execute("UPDATE almanac.moment SET context = context - 'tags' || '{\"tags\": \"\"}' WHERE owner_id=%s", (owner,))
    settings, other = world.pipe.settings, world.b if owner == world.a else world.a
    def level(who, x):
        p = profile.load(world.conn, who)
        p.places = x
        profile.save(world.conn, who, p)
    level(owner, "name")
    level(other, "name")
    assert town in ask._now(world.conn, settings, photo, [owner])
    level(other, "off")
    assert town not in ask._now(world.conn, settings, photo, [owner, other]) and town in ask._now(world.conn, settings, photo, [owner])
    level(owner, "off")
    assert "Place" not in ask._now(world.conn, settings, photo, [owner])


def test_what_a_photo_expresses_is_said_apart_from_its_score():
    said = {"kind": "animal", "score": 5, "keep": "album"}
    assert ask.judged(said) and ask.judged(said | {"feeling": 8, "expresses": ["funny"]})
    for bad in ({"feeling": 11}, {"feeling": 7.5}, {"feeling": None}, {"expresses": ["sad"]}, {"expresses": "funny"}, {"expresses": ["funny", "funny"]}, {"expresses": [["funny"]]}):
        assert not ask.judged(said | bad)


def test_judges_know_first_names_only_if_everybody_concerned_agreed(world):  # noqa: F811
    for g in world.pipe.groups_of(world.a):
        world.pipe.build(g, 0)
    photo, owner = world.conn.execute("SELECT a.asset_id, m.owner_id FROM almanac.moment_asset a JOIN almanac.moment m ON m.id = a.moment_id WHERE a.left_out IS NULL AND NOT a.print LIMIT 1").fetchone()
    other = world.b if owner == world.a else world.a
    world.pipe.db = SimpleNamespace(face_boxes=lambda ids, said=None: [(ids[0], "Zoe Miller", 0.2), (ids[0], None, 0.4), (ids[0], "Zoe Miller", 0.6), (ids[0], "Ben", 0.8)])
    who = lambda user=owner: ask.who(world.conn, world.pipe, user, photo, [owner])
    def level(person, x):
        p = profile.load(world.conn, person)
        p.judge_names = x
        profile.save(world.conn, person, p)
    assert who() == []  # off unless somebody turns it on
    level(owner, "names")
    assert who() == ["Zoe", "Ben"] and who(other) == []
    level(other, "names")
    assert who(other) == ["Zoe", "Ben"]
    world.conn.execute("UPDATE almanac.moment_asset SET print=true WHERE asset_id=%s", (photo,))
    assert who() == []
    told = critic.request(b"x", {}, None, "", ["Zoe", "Ben"]).prompt
    assert "Zoe, Ben" in told and "PEOPLE" not in critic.request(b"x", {}, None).prompt
    assert critic.nameless("Zoe laughs, ben's hat is Benign.", ["Zoe", "Ben"]) == "somebody laughs, somebody's hat is Benign."
    assert critic.nameless("_Zoe_ and Bens, (jr) Al", ["Zoe,", "Ben", "\"Al\"", "-"]) == "_somebody_ and somebody, (jr) somebody"
    assert critic.nameless("Zoe\u0308 waves", ["Zo\u00eb"]) == "somebody waves"  # the same letter, written in two ways
    long = critic.draft(said_by(6, []) | {"why": "x" * 237 + " Zoe smiles"}, ["Zoe"])["why"]
    assert len(long) == 240 and "Zo" not in long  # taken out before the text is cut


def test_names_go_only_with_a_go_ahead_that_said_so(world, monkeypatch):  # noqa: F811
    noise((400, 300)).save(world.folder / "small.jpg")
    world.pipe.tagger.text = lambda phrases: np.eye(512, dtype=np.float32)[: len(phrases)] * 0.5
    for g in world.pipe.groups_of(world.a):
        world.pipe.build(g, 0)
    for owner in (world.a, world.b):
        world.pipe.library(owner).vecs[:] = np.eye(512, dtype=np.float32)[0]
    ask.prepare(world.pipe, world.a, each=8, bursts=0)
    sent = []

    class One:
        conn = world.conn

        def run(self, model, request, owners):
            sent.append(request.prompt)
            return said_by(6, [])
    world.pipe.settings = replace(world.pipe.settings, critics=["one"], models=world.pipe.settings.models | {"one": ModelSpec(provider="x", id="one", usd_per_mtok_in=1, usd_per_mtok_out=1, tokens_per_image=1)})
    monkeypatch.setattr(ask, "who", lambda *_: ["Zoe"])
    site = Site(world.pipe, world.a)
    assert site.quality()["what"] == ask.WHAT and not site.quality()["names"]
    tasks = [t["id"] for t in site.quality()["tasks"]]
    site.post("drafts", {"tasks": tasks[::2], "to": ["x"], "what": ask.WHAT})
    done = ask.draft(world.pipe, world.a, One, workers=1)
    assert done.get("drafted"), done
    n = len(sent)
    assert n and not any("Zoe" in x for x in sent)
    site.post("drafts", {"tasks": tasks[1::2], "to": ["x"], "what": ask.NAMED})
    ask.draft(world.pipe, world.a, One, workers=1)
    assert len(sent) > n and all("Zoe" in x for x in sent[n:])
    site.post("profile", {"judge_names": "names"})
    assert site.quality()["what"] == ask.NAMED and profile.load(world.conn, world.a).judge_names == "names"
    site.post("profile", {"hobbies": []})
    assert profile.load(world.conn, world.a).judge_names == "names"  # an older page does not reset it
    with pytest.raises(ValueError):
        site.post("profile", {"judge_names": "everything"})
