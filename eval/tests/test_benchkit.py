import io
import json

import httpx
import numpy as np
import pytest
from PIL import Image

from benchkit import data, family, report, run, tasks
from benchkit.arms import Arm, body, parse
from benchkit.tasks import Item, Question

CHOICE = Question("event", "choice", "What?", options=(("Zoo", "a zoo"), ("Show", "a show")))
SCORE = Question("quality", "score", "How good?", levels=("bad", "fair", "good"))
ITEM = Item("x", "Some text.", [b"\xff\xd8jpeg"], [CHOICE, SCORE])


def arm(wire, **kw):
    return Arm("a", wire, "https://example.test/x", "BENCH_TEST_KEY", "m", 1.0, 2.0, **kw)


def test_decision_answers_in_both_vendor_shapes_agree():
    openai = {"answers": [{"type": "choice", "name": "event", "choice": "Zoo",
                           "probabilities": [{"value": "Zoo", "probability": .8}, {"value": "Show", "probability": .2}]},
                          {"type": "score", "name": "quality", "score": 1.5,
                           "probabilities": [{"value": 1, "label": "fair", "probability": .5},
                                             {"value": 2, "label": "good", "probability": .5}]}],
              "usage": {"input_tokens": 9, "output_tokens": 0}}
    systemone = {"answers": {"event": {"type": "choice", "choice": "Zoo", "probabilities": {"Zoo": .8, "Show": .2}},
                             "quality": {"type": "score", "score": 1.5, "probabilities": {"fair": .5, "good": .5}}},
                 "usage": {"input_tokens": 9, "output_tokens": 0, "cost": 0.5}}
    a, *_ = parse(arm("openai_decisions"), ITEM, openai)
    b, _, _, cost = parse(arm("systemone"), ITEM, systemone)
    assert a == b == {"event": {"Zoo": .8, "Show": .2}, "quality": {"value": .75}}
    assert cost == 0.5


def test_refusal_and_off_list_answers():
    refused = {"answers": [{"type": "refusal", "name": "event"}, {"type": "score", "name": "quality", "score": 2}]}
    assert parse(arm("openai_decisions"), ITEM, refused)[0] == {"event": None, "quality": {"value": 1.0}}
    chat = {"choices": [{"message": {"content": '{"event": "Circus", "quality": 5}'}}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1}}
    with pytest.raises(ValueError):
        parse(arm("chat"), ITEM, chat)


@pytest.mark.parametrize("wire", ["openai_decisions", "systemone", "chat"])
def test_body_carries_image_and_questions(wire):
    text = json.dumps(body(arm(wire, extra=(("flag", 1),)), ITEM))
    assert "data:image/jpeg;base64," in text and "What?" in text and '"flag": 1' in text


def _run(monkeypatch, tmp_path, handler, cap):
    monkeypatch.setenv("BENCH_TEST_KEY", "sekret")
    monkeypatch.setattr(run, "RESULTS", tmp_path)
    monkeypatch.setitem(run.TASKS, "t", lambda: [Item(str(i), "", [], [SCORE]) for i in range(20)])
    budget = run.Budget(cap)
    run.run(arm("chat"), "t", budget, workers=1, client=httpx.Client(transport=httpx.MockTransport(handler)))
    path = tmp_path / "a__t.jsonl"
    return budget, path.read_text() if path.exists() else ""


OK = {"choices": [{"message": {"content": '{"quality": 50}'}}], "usage": {"prompt_tokens": 100, "completion_tokens": 10}}


def test_run_caches_and_counts_cost(monkeypatch, tmp_path):
    calls = []
    handler = lambda r: calls.append(1) or httpx.Response(200, json=OK)
    budget, _ = _run(monkeypatch, tmp_path, handler, 1.0)
    assert len(calls) == 20 and budget.spent == pytest.approx(20 * 120e-6)
    _run(monkeypatch, tmp_path, handler, 1.0)
    assert len(calls) == 20


def test_run_stops_at_budget_and_on_a_dead_arm(monkeypatch, tmp_path):
    calls = []
    _run(monkeypatch, tmp_path / "a", lambda r: calls.append(1) or httpx.Response(200, json=OK), 0.001)
    assert calls == []
    _, text = _run(monkeypatch, tmp_path / "b", lambda r: calls.append(1) or httpx.Response(401, text="bad sekret"), 1.0)
    assert len(calls) == 10 and "sekret" not in text


def test_metrics():
    assert report.pick_quality([1, 2, 3, 4, 5, 6, 7, 8], [1, 2, 3, 4, 5, 6, 7, 8]) == 1
    assert report.pick_quality([0] * 8, [1, 2, 3, 4, 5, 6, 7, 8]) == pytest.approx(0)
    assert report.auc([3, 2, 1], [True, False, False]) == 1
    assert report.spearman([1, 2, 3], [9, 5, 1]) == pytest.approx(-1)
    s = report.bradley_terry("abc", {("a", "b"): 3, ("b", "c"): 3, ("a", "c"): 3})
    assert s["a"] > s["b"] > s["c"]


@pytest.mark.parametrize("name", ["../x.jpg", "/etc/x.jpg", "1/../../x", "1_2@N03/../4", "a\n.jpg", ""])
def test_dataset_names_cannot_escape_the_data_folder(name):
    for pattern in (data.CUFED_KEY, data.KONIQ_NAME):
        with pytest.raises(ValueError):
            data._checked(pattern, name)


def test_only_explicitly_approved_family_moments_are_returned(monkeypatch, tmp_path):
    monkeypatch.setattr(tasks, "FAMILY", tmp_path)
    (tmp_path / "sheets").mkdir()
    picture = io.BytesIO()
    Image.new("RGB", (1024, 768)).save(picture, "JPEG")
    ids = ["yes", "no", "odd", "unseen"]
    for i in ids:
        (tmp_path / "sheets" / f"{i}.jpg").write_bytes(picture.getvalue())
    (tmp_path / "moments.json").write_text(json.dumps(
        [{"id": i, "stages": ["event"], "photos": [], "context": "Place: X", "picked_by": "random"} for i in ids]))
    assert list(tasks.TASKS['family_flat']()) == []
    (tmp_path / "labels.json").write_text(json.dumps({
        "event:yes": {"send": True, "labels": ["home/pets"]}, "event:no": {"send": False},
        "event:odd": {"send": "true", "labels": ["home/pets"]}}))
    for name in ("family_flat", "family_group", "family_group_text", "family_specific_context"):
        assert [i.id.split("/")[0] for i in tasks.TASKS[name]()] == ["yes"]


FACETS = {"scene": ["lake", "mountains"], "subject": ["dog"], "light": [], "company": [], "matters": ["nice"]}


def test_review_answers_default_to_not_sending(monkeypatch, tmp_path):
    monkeypatch.setattr(family, "FAMILY", tmp_path)
    monkeypatch.setattr(tasks, "FAMILY", tmp_path)
    known = {"event:a": {"id": "a", "photos": []}, "best:a": {"id": "a", "photos": ["a_1", "a_2", "a_3", "a_4", "a_5"]}}
    assert family.clean({"key": "event:a", "send": "yes", "labels": ["home/pets"]}, known)[1] == {"send": False}
    assert family.clean({"key": "event:a", "send": True, "labels": ["home/pets", "junk"],
                         "facets": FACETS}, known)[1]["labels"] == ["home/pets"]
    skipped = {"key": "event:a", "send": True, "labels": ["home/pets"], "facets": {**FACETS, "scene": []}}
    assert family.clean(skipped, known)[1]["facets"]["scene"] == []
    for bad in ({"key": "event:zzz", "send": True}, {"key": "event:a", "send": True, "labels": []},
                {"key": "event:a", "send": True, "labels": ["home/pets"], "facets": {**FACETS, "matters": ["nice", "special"]}},
                {"key": "best:a", "send": True, "best": ["a_1", "../x", "a_2", "a_3"], "shown": ["a_1", "../x", "a_2", "a_3"]}):
        with pytest.raises((ValueError, KeyError)):
            family.clean(bad, known)


def test_people_can_extend_both_layers(monkeypatch, tmp_path):
    for module in (tasks, family):
        monkeypatch.setattr(module, "FAMILY", tmp_path)
    assert family.add_own({"group": "snow", "activity": " Ski  joring "}) == "snow/ski_joring"
    assert family.add_own({"group": None, "new_group": "Beekeeping", "activity": "Hive check"}) == "own_beekeeping/hive_check"
    assert family.add_own({"group": "snow", "activity": "snowboarding"}) == "snow/snowboarding"
    groups = tasks.taxonomy()
    assert groups["snow"]["activities"]["ski_joring"] == "Ski joring" and groups["own_beekeeping"]["name"] == "Beekeeping"
    # Own names reach a provider only once an approved label uses them.
    (tmp_path / "moments.json").write_text(json.dumps([{"id": i, "stages": ["event"]} for i in "ab"]))

    def sent():
        return str([tasks.flat_question(), tasks.group_question(), tasks.specific_question("snow")])
    label = {"labels": ["snow/ski_joring", "own_beekeeping/hive_check"]}
    (tmp_path / "labels.json").write_text(json.dumps({"event:a": {"send": False, **label}}))
    assert "joring" not in sent() and "eekeeping" not in sent() and "Hive" not in sent()
    (tmp_path / "labels.json").write_text(json.dumps({"event:a": {"send": True, "labels": ["snow/ski_joring"]}}))
    assert "Ski joring" in sent() and "eekeeping" not in sent() and "Hive" not in sent()
    with pytest.raises(ValueError):
        family.add_own({"group": "snow", "activity": "../"})


def test_two_layers_needs_both_answers_right():
    def row(i, answer, labels):
        return {"id": i, "meta": {"labels": labels, "groups": [x.split("/")[0] for x in labels]}, "answers": {"event": {answer: 1.0}}}
    first = [row("a", "snow", ["snow/sledding"]), row("b", "snow", ["snow/sledding"]), row("c", "air", ["snow/sledding"]),
             row("d", "snow", ["snow/"])]
    second = [row("a/snow", "snow/sledding", ["snow/sledding"]), row("b/snow", "snow/snowboarding", ["snow/sledding"]),
              row("c/snow", "snow/sledding", ["snow/sledding"])]
    assert report.two_layers(first, second) == {"a": 1.0, "b": 0.0, "c": 0.0}


def test_earlier_answers_become_drafts(monkeypatch, tmp_path):
    for module in (tasks, family):
        monkeypatch.setattr(module, "FAMILY", tmp_path)
    (tmp_path / "resort.json").write_text(json.dumps({"tags": {"trail/lake": {"scene": "lake"}},
                                                      "words": {"cat": {"activity": "home/pets", "subject": "cat"}}}))
    d = family.draft({"labels": ["other/other", "trail/lake"], "place": "Cat, lake"})
    assert d["labels"] == ["home/pets"] and d["facets"]["scene"] == ["lake"] and d["facets"]["subject"] == ["cat"]


def test_dimensions_are_asked_together_and_private_ones_are_not_sent(monkeypatch, tmp_path):
    for module in (tasks, family):
        monkeypatch.setattr(module, "FAMILY", tmp_path)
    (tmp_path / "sheets").mkdir()
    Image.new("RGB", (1024, 768)).save(tmp_path / "sheets" / "a.jpg")
    (tmp_path / "moments.json").write_text(json.dumps([{"id": "a", "stages": ["event"], "context": ""}]))
    assert family.add_own({"facet": "scene", "activity": "Salt flats"}) == "@scene/salt_flats"
    label = {"send": True, "labels": ["home/pets"], "facets": FACETS}
    (tmp_path / "labels.json").write_text(json.dumps({"event:a": label}))
    item, = tasks.TASKS["family_facets"]()
    assert "light" in item.meta["truth"] and "scene" in item.meta["truth"]
    assert [q.name for q in item.questions] == ["scene", "subject", "light", "matters"]
    assert "alt flats" not in str(item.questions)  # added, but not used in an approved answer
    label["facets"] = {**FACETS, "scene": ["salt_flats"]}
    (tmp_path / "labels.json").write_text(json.dumps({"event:a": label}))
    item, = tasks.TASKS["family_facets"]()
    assert "Salt flats" in str(item.questions)


def test_all_that_apply_is_the_same_for_every_wire():
    q = Question("scene", "multi", "Which?", options=(("lake", "a lake"), ("snow", "snow")))
    item = Item("x", "", [], [q])
    openai = {"answers": [{"type": "predicate", "name": "scene.lake", "probability": .9},
                          {"type": "predicate", "name": "scene.snow", "probability": .1}]}
    chat = {"choices": [{"message": {"content": '{"scene": ["lake", "lake"]}'}}], "usage": {"prompt_tokens": 1, "completion_tokens": 1}}
    assert len(body(arm("openai_decisions"), item)["questions"]) == 2
    for wire, data in (("openai_decisions", openai), ("chat", chat)):
        assert report.agreement(parse(arm(wire), item, data)[0]["scene"], ["lake"]) == 1
    assert report.agreement({}, []) == 1 and report.agreement({"lake": 1.0}, ["snow"]) == 0


def test_first_guesses_use_only_allowed_sets_and_photos(monkeypatch, tmp_path):
    for module in (tasks, family):
        monkeypatch.setattr(module, "FAMILY", tmp_path)
    (tmp_path / "sheets").mkdir()
    page = Image.new("RGB", (1024, 256), "blue")
    page.paste("red", (256, 0, 512, 256))  # the second photo is a stray
    for i in "abcd":
        page.save(tmp_path / "sheets" / f"{i}.jpg", quality=95)
    (tmp_path / "moments.json").write_text(json.dumps([{"id": i, "stages": ["event"], "context": ""} for i in "abcd"]))
    (tmp_path / "tiles.json").write_text(json.dumps({i: {"n": 4, "odd": {"1": "from WhatsApp"}, "unfiltered": False} for i in "abcd"}))
    run_ = tasks.TASKS["family_suggest"]
    assert list(run_()) == []
    (tmp_path / "screened.json").write_text(json.dumps({"allowed": {i: tasks.fingerprint(i) for i in "ab"}}))
    (tmp_path / "labels.json").write_text(json.dumps({"event:b": {"send": False}, "event:c": {
        "send": True, "labels": ["home/pets"], "removed": [], "facets": FACETS}}))
    items = {i.id: i for i in run_()}
    assert set(items) == {"a", "c"}  # b was refused after screening, d was never allowed

    def has_red(item):
        colours = Image.open(io.BytesIO(item.images[0])).convert("RGB").getcolors(1 << 20)
        return any(r > 200 and b < 60 for _, (r, g, b) in colours)
    assert not has_red(items["a"]) and has_red(items["c"])  # c: the person put the photo back

    # The go-ahead is for what was seen: other pictures under the same id, or no filter data, stop it.
    Image.new("RGB", (1024, 256), "green").save(tmp_path / "sheets" / "a.jpg")
    assert {i.id for i in run_()} == {"c"}
    (tmp_path / "tiles.json").unlink()
    assert list(run_()) == []


def test_a_removed_photo_stays_out_of_the_highlight_question(monkeypatch, tmp_path):
    for module in (tasks, family):
        monkeypatch.setattr(module, "FAMILY", tmp_path)
    photos = [f"a_{k:02}" for k in range(16)]
    moment = {"id": "a", "stages": ["event", "best"], "photos": photos, "context": ""}
    (tmp_path / "moments.json").write_text(json.dumps([moment]))
    info = {"n": 12, "odd": {"3": "from WhatsApp"}, "unfiltered": False, "in_16": {"0": 0, "3": 4}, "odd_of_16": [4, 9]}
    (tmp_path / "tiles.json").write_text(json.dumps({"a": info}))

    def left(label):
        return {int(p[-2:]) for p in tasks.best_photos(moment, label)}
    assert {4, 9}.isdisjoint(left(None))
    assert 0 not in left({"send": True, "removed": [0, 3]}) and 4 not in left({"send": True, "removed": [0, 3]})
    assert 4 in left({"send": True, "removed": []}) and 9 not in left({"send": True, "removed": []})
    assert left({"send": False}) == set()
    labels = {"event:a": {"send": True, "labels": ["home/pets"], "removed": [0]}}
    (tmp_path / "labels.json").write_text(json.dumps(labels))
    with pytest.raises(ValueError):  # a removed photo cannot be picked
        family.clean({"key": "best:a", "send": True, "best": photos[:4], "shown": photos}, {"best:a": moment})
    _, labels["best:a"] = family.clean({"key": "best:a", "send": True, "best": photos[1:5], "shown": photos[:12]},
                                       {"best:a": moment})
    (tmp_path / "labels.json").write_text(json.dumps(labels))
    sent = [p["id"] for a in tasks._family_albums() for p in a["images"]]
    assert "a_00" not in sent and "a_01" in sent
    assert "a_12" not in sent  # was not on screen when the question was allowed
    labels["event:a"]["removed"] = [0, 3]  # photo 4, one of the picks, is taken out afterwards
    (tmp_path / "labels.json").write_text(json.dumps(labels))
    assert list(tasks._family_albums()) == []
    labels["event:a"]["removed"] = [0]
    labels["event:a"] = {"send": False}
    (tmp_path / "labels.json").write_text(json.dumps(labels))
    assert list(tasks._family_albums()) == []


def test_screening_allows_only_what_the_page_showed(monkeypatch, tmp_path):
    for module in (tasks, family):
        monkeypatch.setattr(module, "FAMILY", tmp_path)
    (tmp_path / "sheets").mkdir()
    for i in "abcd":
        Image.new("RGB", (8, 6), "blue").save(tmp_path / "sheets" / f"{i}.jpg")
    (tmp_path / "tiles.json").write_text(json.dumps({i: {"n": 1, "odd": {}, "unfiltered": False} for i in "abcd"}))
    shown = {i: tasks.fingerprint(i) for i in "abc"}
    Image.new("RGB", (8, 6), "red").save(tmp_path / "sheets" / "b.jpg")  # changed while the page was open
    refused, allowed = family.screen({"hold": ["c"], "allow": shown}, set("abcd"))
    assert refused == {"c"} and set(allowed) == {"a"}  # b changed, c was held back, d was never named
    with pytest.raises(KeyError):
        family.screen({"hold": []}, set("abcd"))


def test_own_names_carry_over_to_a_later_sample_only_once_allowed(monkeypatch, tmp_path):
    monkeypatch.setattr(tasks, "DATA", tmp_path)
    monkeypatch.setattr(tasks, "SAMPLE", "family-large")
    monkeypatch.setattr(tasks, "FAMILY", tmp_path / "family-large")
    (tmp_path / "family").mkdir()
    (tmp_path / "family" / "own.json").write_text(json.dumps(
        {"trail": {"name": "x", "activities": {"foraging": "foraging", "secret": "secret"}}}))
    (tmp_path / "family" / "labels.json").write_text(json.dumps({
        "event:a": {"send": True, "labels": ["trail/foraging"]}, "event:b": {"send": False, "labels": ["trail/secret"]}}))
    assert "secret" in tasks.taxonomy()["trail"]["activities"]
    sent = tasks.sendable()["trail"]["activities"]
    assert "foraging" in sent and "secret" not in sent


def test_moments_split_where_a_pause_changes_the_scene():
    beads, plane = np.array([1.0, 0.1]), np.array([0.1, 1.0])
    vecs = np.stack([beads / np.linalg.norm(beads)] * 4 + [plane / np.linalg.norm(plane)] * 4)
    ids = list(range(8))
    at = lambda pause: np.array([0, 10, 20, 30, 30 + pause, 40 + pause, 50 + pause, 60 + pause])
    assert family.split(ids, at(780), vecs) == [ids[:4], ids[4:]]
    assert family.split(ids, at(60), vecs) == [ids]  # no pause
    assert family.split(ids, at(780), np.stack([vecs[0]] * 8)) == [ids]  # same scene
    known = [("IMG_1.jpg", True)] * 3 + [("IMG-20220101-WA0001.jpg", False), ("Screenshot_1.png", False)]
    assert family.without_strays([0, 1, 2, 3, 4], known) == [0, 1, 2]
    assert family.without_strays([3, 4], known) == [3]
