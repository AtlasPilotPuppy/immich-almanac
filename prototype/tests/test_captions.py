"""Facts for captions, the check of what was written, and the whole way from allowed sets to an album's words."""
import json
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import httpx
import numpy as np
import pytest

from almanac.web import Site
from almanac import captions, compose, context, detect, weather
from almanac.jobs import Queue
from almanac.models import Reply
from test_pipeline import START, world  # noqa: F401  (a fixture)

UTC = timezone.utc
TRAVEL = ("travel", captions.VOICES["travel"]["prompt"])


def test_the_sun_is_where_it_should_be():
    assert context.sun(datetime(2024, 6, 20, 12, 0, tzinfo=UTC), 23.4, 0) > 88         # overhead on the tropic at noon
    assert context.sun(datetime(2024, 12, 21, 12, 0, tzinfo=UTC), 70, 0) < 0           # polar night
    day = datetime(2024, 3, 20, tzinfo=UTC)
    assert "sunrise" in context.daylight(day + timedelta(hours=6), day + timedelta(hours=6, minutes=20), 0, 0)
    assert "sunset" in context.daylight(day + timedelta(hours=18), day + timedelta(hours=18, minutes=20), 0, 0)
    assert context.daylight(day, day, 0, 0) == "night"


def test_light_and_movement_are_measured_not_guessed():
    assert context.light([(100, 16, 1 / 100)]) == "measured light: full sun" and "dim" in context.light([(1600, 1.8, 1 / 50)])
    assert context.light([(None, 2, 1)]) is None and context.seconds("1/250") == 1 / 250 and context.seconds("x") is None
    t = np.arange(4) * 600.0
    assert context.movement(t, np.array([[10, 10]] * 4, float)) == "stayed within a kilometre"
    assert "km/h" in context.movement(t, np.array([[10 + k * .1, 10] for k in range(4)], float))
    assert context.movement(t, np.full((4, 2), np.nan)) is None
    assert context.movement(t / 60, np.array([[10 + k * .1, 10] for k in range(4)], float)) is None  # a lost signal


def test_people_are_numbered_and_signs_lose_private_text():
    who = context.cast(["Ann Lee", "Bo", "ann", "Bo", "Bo"])
    assert who == {"bo": "P1", "ann": "P2"}
    assert context.positions([("Bo", .9), ("Ann Lee", .1), (None, .5)], who) == "P2 left, P1 right, 1 other"
    got = context.signs([("SUMMIT TRAIL", .99), ("Ann", .99), ("call 5551234", .99), ("a@b.example", .99), ("blurry", .5)], ["Ann Lee"])
    assert got == ["SUMMIT TRAIL"]
    private = [("Call 98-76 54", .99), ("12 Oak Street", .99), ("OAK STREET 12", .99), ("Lee family", .99), ("wifi guest", .99), ("CAFE 24", .99)]
    assert context.signs(private, context.name_words(["Ann Lee"])) == ["CAFE 24"]
    assert context.coded("Ann Lee and the Lees, Carl", who, context.name_words(["Ann Lee", "Carl Moe"])) == "P2 and the Lees, –"
    assert context.coded("A sign: 'Ann will you?' by Annabel", who) == "A sign: 'P2 will you?' by Annabel"


CARD = {"measured": ["Friday, 07:00"], "matched": ["place: Smallville, Norway", "people recognised: P1 in 3, P2 in 1 of 4 pictures"], "hints": ["the birthday of P9"], "plain": "Smallville, 3 May, morning"}


@pytest.mark.parametrize("text, fault", [
    ("P1 and P2 on the ridge above Smallville.", None),
    ("P1's first turns of the day. Snow on Friday.", None),
    ("P1 and P7 on the ridge.", "P7"),
    ("P9 has a birthday.", "P9"),                      # a hint is not a fact
    ("Lunch in Oslo with P1.", "Oslo"),
    ("P1 after 12 kilometres.", "12"),
    ("P1 captured at sunrise.", "captured"),
    ("An adventure for P1.", None),
    ("P1 lost her hat.", "her"),
    ("word " * 95, "longer"),
    ("", "empty"),
])
def test_a_caption_says_only_what_is_on_its_card(text, fault):
    found = captions.problems("occasion", CARD, {"caption": text})
    assert not found if fault is None else fault in " ".join(found)


def test_a_name_the_writer_may_know_is_a_flag_and_not_worth_another_call():
    found = captions.problems("occasion", CARD, {"caption": "P1 below the Jotunheimen, after 12 kilometres."})
    assert found == ["numbers that are not in the facts: 12", "the name 'Jotunheimen'"] and captions.must_fix(found) == found[:1]


def test_another_form_of_a_known_name_is_no_flag():
    card = {**CARD, "matched": ["place: Arica, Chile; Banff, Canada; Nairobi, Kenya; Turin, Italy"], "true": ["Alberta"]}
    names = lambda text: captions.problems("occasion", card, {"caption": text})
    assert not names("A Chilean lunch, a Canadian lake, a Kenyan road, an Italian square, all Alberta-style, in an SUV.")
    assert names("A Peruvian lunch and a Greek one.") == ["the name 'Peruvian'", "the name 'Greek'"]
    assert "Alberta" not in captions.request("occasion", card).text + captions.request("occasion", card).about  # it is for the check alone


def test_signs_and_names_are_told_only_when_approved():
    texts = [("Ann, call 5551234", .99), ("12 Oak Street", .99), ("wifi password abcd", .99), ("PASSPORT Lee", .99), ("CAFE", .99)]
    assert context.signs(texts, ["Ann Lee"]) == ["CAFE"]
    assert context.signs(texts, ["Ann Lee"], every=True) == ["Ann, call 5551234", "12 Oak Street", "CAFE"]
    for secret in ("Password:", "WiFi", "wi fi", "passwords", "PIN 1", "4111 1111 1111 1111", "1234 5678 9012", "ABCDE1234F", "DRIVER LICENSE", "Driving Licence", "License Number: D1234567", "VISA"):
        assert context.signs([(secret, .99)], every=True) == [], secret
        assert context.unsecret([(secret, .4), ("hunter two", .99)]) == [], secret       # and nothing else from that picture
    assert context.unsecret([("Spinning wheel, call +1 555 123 4567", .99)])
    made = compose.Composer.__new__(compose.Composer)
    made.known, made.names, made.signs = context.name_words(["Ann Lee", "Carl Moe"]), True, False
    assert made._said("Ann Lee and Carl", {"ann": "P1"}) == "P1 and –"                    # P1 then becomes a first name
    card = captions.with_names(CARD, {"P1": "Ann", "P2": "Bo"})
    assert "people recognised: Ann in 3, Bo in 1 of 4 pictures" in card["matched"] and card["plain"] == CARD["plain"]
    assert not captions.problems("occasion", card, {"caption": "Ann and Bo on the ridge."})
    from almanac.config import Settings
    from almanac.profile import Profile, told
    yes = Settings(names_level="names", signs_level="all")
    assert told([Profile()], Settings()) == (False, False) and told([Profile(), Profile()], yes) == (True, True)
    assert told([Profile(), Profile(names="codes", signs="some")], yes) == (False, False)  # the most careful one decides


def test_own_writers_are_about_style_and_come_after_the_rules():
    from almanac.profile import Profile, choose_voice
    p = Profile()
    assert choose_voice(p, "", "Grandmother", "Writes letters, always notices the food.\x00") == "own_grandmother" == p.voice
    prompt = captions.request("photo", CARD, voice=p.voices["own_grandmother"]["prompt"]).text
    assert prompt.index("wins over the voice") < prompt.index("always notices the food.") < prompt.index("FACTS") and "\x00" not in prompt
    for bad in (("nobody",), ("", "X", "short"), ("", "", "a long enough description of it")):
        with pytest.raises(ValueError):
            choose_voice(p, *bad)
    assert len({captions.version("photo", v["prompt"]) for v in captions.VOICES.values()}) == len(captions.VOICES)


def test_names_are_put_in_here_and_never_sent():
    assert captions.named("P1 and P12's dog, P3", {"P1": "Ann", "P12": "Bo"}) == "Ann and Bo's dog, somebody"
    r = captions.request("photo", {**CARD, "written": ["On the ridge."]}, b"x", fault="the name 'Oslo'")
    assert "HINTS: the birthday of P9" in r.text and "On the ridge." in r.text and "Oslo" in r.text and r.images == (b"x",)


def test_partners_at_one_event_make_one_occasion():
    at = lambda who, m, spot=(1.0, 1.0): {"owner": who, "start": START + timedelta(minutes=m), "end": START + timedelta(minutes=m + 10), "spot": spot}
    size = lambda *sets: [len(o) for o in compose.occasions(list(sets))]
    assert size(at("a", 0), at("b", 25)) == [2]
    assert size(at("a", 0), at("b", 60)) == [1, 1] and size(at("a", 0), at("a", 15)) == [1, 1]
    assert size(at("a", 0), at("b", 5, (1.5, 1.0))) == [1, 1]
    assert size(at("a", 0), at("b", 5, None)) == [2] and size(at("a", 0), at("b", 15, None)) == [1, 1]  # without a place they must overlap


def test_key_pictures_are_spread_and_need_a_vote():
    got = compose.key_pictures([("a", 3, 1, 1), ("b", 3, 1, 1), ("c", 2, 2, 1), ("d", 1, 3, 2), ("e", 0, 4, 3)], 3)
    assert got[0] == "a" and set(got) == {"a", "c", "b"} or set(got) == {"a", "c", "d"}
    assert "e" not in compose.key_pictures([("e", 0, 4, 3)], 3)


def test_what_is_seen_and_which_tiles_stand_out_are_no_labels():
    answers = {"x": {"activity": ["trail/camping"], "seen": "A tent.", "best": [2, 1]}, "y": {"activity": ["trail/camping"], "seen": "", "best": [2]}}
    assert set(detect.labels(answers)) == {"activity"} and detect.seen(answers) == ["A tent."] and detect.best(answers) == {1: 2, 0: 1}


def test_weather_that_cannot_be_kept_stops_nobody(tmp_path):
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(404)))
    fixed, own, at = tmp_path / "fixed", tmp_path / "own", datetime(2024, 1, 5, 12, tzinfo=timezone.utc)
    fixed.mkdir()
    (fixed / "area.json").write_text('{"a": 1}')
    fixed.chmod(0o500)  # as in a container that may only read it
    try:
        area = weather.Area(fixed, client, own=own)
        area._read = lambda item: {"b": 2}
        area.fetch([(at, at, 40.0, 10.0)])
        assert weather.Area(fixed, client, own=own).known == {"a": 1, "b": 2} and (fixed / "area.json").read_text() == '{"a": 1}'
        lone = weather.Area(fixed, client)
        lone._read = lambda item: {"b": 2}
        lone.fetch([(at, at, 40.0, 10.0)])
        assert lone.known == {"a": 1, "b": 2} and [f.name for f in fixed.iterdir()] == ["area.json"]
    finally:
        fixed.chmod(0o700)


def test_weather_asks_for_hours_of_the_whole_world_and_never_for_a_place(tmp_path):
    from numcodecs import Blosc
    asked, value = [], {weather.TEMP: 280.0, weather.GUST: 20.0, weather.CLOUD: 1.0, weather.RAIN: 0.0, weather.SNOW: .002, weather.LYING: .1, weather.GROUND: 9806.65}

    def answer(request):
        asked.append(str(request.url))
        what = request.url.path.split("/")[-2]
        return httpx.Response(200, content=Blosc().encode(np.full((721, 1440), value[what], "<f4").tobytes()))
    area = weather.Area(tmp_path, httpx.Client(transport=httpx.MockTransport(answer)))
    t = datetime(2024, 1, 5, 10, tzinfo=UTC)
    area.fetch([(t, t, 12.34, 56.78)])
    assert not any("12.3" in u or "56.7" in u for u in asked) and (area.files[0].stat().st_mode & 0o77) == 0
    said = area.line(t, t, 12.34, 56.78, height=2000)
    assert said.startswith("cold, very windy, gusts to 72 km/h") and "fresh snow" in said and "snow lying" in said
    assert area.line(t, t, -40, 10) is None
    asked.clear()
    area.fetch([(t, t, 12.34, 56.78)])
    assert not asked


class Writer:
    """Labels for sheets, and captions that first name a place nobody knows."""

    def __init__(self):
        self.asked = []

    def complete(self, model, request):
        self.asked.append((model.id, request))
        if request.tier == "detect":
            text = {"activity": ["trail/camping"], "scene": ["lake"], "subject": ["group"], "light": [], "matters": "nice", "seen": "Tents by a lake.", "best": [1]}
        elif request.tier == "album":
            text = {"title": "Tents at the lake", "text": "Three days of tents by the lake."}
        else:
            text = {"caption": "Tents by the lake near Atlantis." if "refused" in request.text else "Tents he put up."}
        return Reply(json.dumps(text), 100, 20)


def written(world):
    from dataclasses import replace
    models = {m: replace(world.settings.models["x"], id=m) for m in ("x", "y", "mid", "top")}
    for m in (world.a, world.b):
        world.pipe.build_moments(m)
    group = world.group()
    world.pipe.build_trips(group)
    world.settings = world.pipe.settings = replace(world.settings, models=models, writers={"occasion": ["mid"], "photo": ["top"], "album": ["top"]})
    world.consent(world.a, world.b)
    world.pipe.prepare(world.pipe.choose(group, 50))
    allow = dict(world.conn.execute("SELECT id, sheet_sha FROM almanac.moment WHERE sheet_sha IS NOT NULL").fetchall())
    world.pipe.look({world.a, world.b}, allow, [], by=world.a)
    return world.pipe.trips(group.members, "partners")[0]["id"]


def run(world, provider):
    from almanac import worker
    queue = Queue(world.conn)
    for _ in range(60):
        world.conn.execute("UPDATE almanac.job SET run_after=now() WHERE state='queued'")
        job = queue.claim("detect") or queue.claim("caption") or queue.claim("weigh")
        if not job:
            return
        worker.handle(world.conn, world.settings, {"p": provider}, queue, job)


def test_laying_out_again_writes_only_what_differs(world):
    tid, rows = written(world), lambda: dict(world.conn.execute("SELECT id, xmin::text FROM almanac.caption").fetchall())
    composer = compose.Composer(world.pipe)
    composer.compose(tid)
    before = rows()
    composer.compose(tid)
    assert len(before) > 1 and rows() == before
    one = min(before)
    world.conn.execute("UPDATE almanac.caption SET stopped='settings' WHERE id=%s", (one,))
    marked = rows()
    composer.compose(tid)
    assert {i for i, x in rows().items() if marked[i] != x} == {one}, "what stopped it is forgotten, so that it is tried again"
    assert world.conn.execute("SELECT stopped FROM almanac.caption WHERE id=%s", (one,)).fetchone()[0] is None


def test_from_allowed_sets_to_the_words_of_an_album(world):
    tid, writer = written(world), Writer()
    run(world, writer)
    made = compose.Composer(world.pipe)
    count = made.compose(tid)
    assert count["occasion"] >= 3 and count["photo"] >= 2 and count["album"] >= 1
    assert {m for *_, m in made.missing(tid, *TRAVEL)} == {"mid"}  # a short trip is not worth the dearest writer
    made.settings = replace(made.settings, special=0)
    made.ask(tid, *TRAVEL)
    run(world, writer)
    rows = world.conn.execute("SELECT c.kind, t.variant, t.answer, t.problems FROM almanac.caption c JOIN almanac.caption_text t ON t.caption_id=c.id").fetchall()
    assert {(k, v) for k, v, *_ in rows} == {("occasion", "mid:travel"), ("photo", "top:travel"), ("album", "top:travel")}
    assert {tuple(bad) for k, *_, bad in rows if k != "album"} == {("the name 'Atlantis'",)}  # "he" was sent back; the name is kept, with a flag that later texts inherit
    assert any("Tents by the lake near Atlantis." in q.text for _, q in writer.asked if q.tier == "album")
    trip = world.pipe.trip(tid)
    assert trip["title"].startswith("Tents at the lake, ") and trip["description"] == "Three days of tents by the lake."
    sent = " ".join(r.text for _, r in writer.asked if r.tier != "detect")
    assert "Test User" not in sent and str(world.a) not in sent and "Faraway" not in sent  # this family shares no places here
    world.conn.execute("UPDATE almanac.caption_text SET verdict='wrong' WHERE variant='top:travel'")
    assert "Tents" not in world.pipe.trip(tid)["title"]
    before = len(writer.asked)
    made.compose(tid)
    assert made.ask(tid, *TRAVEL) == 0 and len(writer.asked) == before                 # nothing changed: nothing is written again


def test_nothing_is_written_about_a_set_whose_go_ahead_was_taken_back(world):
    tid, writer = written(world), Writer()
    run(world, writer)
    made = compose.Composer(world.pipe)
    made.compose(tid)
    made.ask(tid, *TRAVEL)
    world.conn.execute("UPDATE almanac.moment SET upload='refused', allowed_sha=NULL")
    n = len(writer.asked)
    run(world, writer)
    assert len(writer.asked) == n and not world.conn.execute("SELECT 1 FROM almanac.caption_text").fetchone()
    assert made.compose(tid) == {}


def test_voices_are_compared_chosen_and_written(world):
    from almanac.web import Site
    tid, writer = written(world), Writer()
    run(world, writer)
    made = compose.Composer(world.pipe)
    made.compose(tid)
    made.ask(tid, *TRAVEL)
    run(world, writer)
    assert made.ask(tid, "photographer", captions.VOICES["photographer"]["prompt"], {"occasion": 2, "photo": 1, "album": 1}) == 4
    run(world, writer)
    site = Site(world.pipe, world.a)
    got = site.captions()
    several = sorted((c for c in got["captions"] if len(c["texts"]) == 2), key=lambda c: not c["picture"])
    assert len(several) == 4 and [x["voice"] for x in several[0]["texts"]] == ["Travel writer", "Photographer"] and got["voice"] == "travel" and got["trips"][0]["missing"] == 0
    assert any("Atlantis" in f for c in got["captions"] for x in c["texts"] for f in x["flags"])
    got = site.post("caption", {"id": several[0]["id"], "which": 1, "better": True})
    assert got["caption"]["texts"][1]["better"] and site.captions()["picked"] == {"Travel writer": 0, "Photographer": 1}
    assert site.post("caption", {"id": several[0]["id"], "which": 1, "verdict": "wrong"}) and site.picture(f"caps/{several[0]['id']}.jpg")
    got = site.post("voice", {"name": "Grandmother", "prompt": "Writes letters and always notices the food."})
    assert got == {"voice": "own_grandmother"}
    got = site.captions()
    assert got["voice"] == "own_grandmother" and got["trips"][0]["missing"] == len(got["captions"])
    assert site.post("write", {"trip": tid, "voice": "own_grandmother"})["queued"] == len(got["captions"])
    run(world, writer)
    assert "always notices the food" in writer.asked[-1][1].text and site.captions()["trips"][0]["missing"] == 0
    site.post("profile", {k: v for k, v in site.state()["profile"].items()})                # saving the other answers keeps the writers
    assert site.captions()["voice"] == "own_grandmother"
    other = Site(world.pipe, world.c)
    assert not other.captions()["captions"] and other.picture(f"caps/{several[0]['id']}.jpg") is None
    for path, body in (("caption", {"id": several[0]["id"], "which": 0, "better": True}), ("write", {"trip": tid, "voice": "travel"}), ("voice", {"voice": "own_grandmother"})):
        with pytest.raises(ValueError):
            other.post(path, body)
    world.conn.execute("UPDATE public.asset SET visibility='locked'")
    assert not site.captions()["captions"] and site.picture(f"caps/{several[0]['id']}.jpg") is None


def test_names_reach_the_writer_only_while_everybody_agrees(world, monkeypatch):
    from dataclasses import replace
    tid, writer = written(world), Writer()
    run(world, writer)
    photo = world.conn.execute("SELECT photos[1] FROM almanac.answer LIMIT 1").fetchone()[0]
    monkeypatch.setattr(world.pipe.db, "face_boxes", lambda ids: [(a, "Zelda Moe", .5) for a in ids])
    made = compose.Composer(world.pipe)
    made.compose(tid)
    made.ask(tid, *TRAVEL)
    run(world, writer)
    assert photo and "Zelda" not in " ".join(q.text for _, q in writer.asked)
    world.settings = world.pipe.settings = replace(world.settings, names_level="names")
    made = compose.Composer(world.pipe)
    made.compose(tid)
    world.conn.execute("DELETE FROM almanac.caption_text")
    made.ask(tid, *TRAVEL)
    n = len(writer.asked)
    run(world, writer)
    assert "people recognised: Zelda" in " ".join(q.text for _, q in writer.asked[n:]) and "Moe" not in " ".join(q.text for _, q in writer.asked[n:])
    world.conn.execute("DELETE FROM almanac.caption_text")
    made.ask(tid, *TRAVEL)
    world.conn.execute("""UPDATE almanac.user_setting SET profile = profile || '{"names": "codes"}' WHERE owner_id=%s""", (world.b,))
    n = len(writer.asked)
    run(world, writer)
    from almanac.web import Site
    assert len(writer.asked) == n and Site(world.pipe, world.a).captions()["stopped"]["settings"] > 3  # and the page says why


def test_words_about_a_photo_that_was_taken_out_are_not_used_again(world):
    from almanac.web import Site
    tid, writer = written(world), Writer()
    run(world, writer)
    made = compose.Composer(world.pipe)
    made.compose(tid)
    made.ask(tid, "plain", "")
    run(world, writer)
    site = Site(world.pipe, world.a)
    mid, sha = world.conn.execute("SELECT m.id, m.sheet_sha FROM almanac.moment m JOIN almanac.answer a ON a.moment_id = m.id WHERE a.source='x' AND m.owner_id=%s LIMIT 1", (world.a,)).fetchone()
    resting = {r[0] for r in world.conn.execute("SELECT id FROM almanac.caption WHERE sheets ? %s", (mid,))}
    texts = lambda: {c["id"] for c in site.captions()["captions"]}
    assert resting & texts()
    photo = world.conn.execute("SELECT asset_id FROM almanac.moment_asset WHERE moment_id=%s AND left_out IS NULL ORDER BY position DESC LIMIT 1", (mid,)).fetchone()[0]
    world.conn.execute("UPDATE almanac.answer SET answer = answer || '{\"seen\": \"A purple kite.\"}' WHERE moment_id=%s", (mid,))
    world.pipe.review({world.a}, [], [str(photo)])
    # Even if the new sheet looks the same, as with a large set, and is allowed again.
    world.conn.execute("UPDATE almanac.moment SET upload='allowed', sheet_sha=%s, allowed_sha=%s WHERE id=%s", (sha, sha, mid))
    assert not resting & texts()
    compose.Composer(world.pipe).compose(tid)
    assert "purple kite" not in str(world.conn.execute("SELECT card FROM almanac.caption WHERE trip_id=%s", (tid,)).fetchall())


def test_a_text_goes_with_the_set_it_was_written_from_even_if_its_card_stays_the_same(world):
    tid, writer = written(world), Writer()
    run(world, writer)
    made = compose.Composer(world.pipe)
    made.compose(tid)
    made.ask(tid, "plain", "")
    run(world, writer)
    texts = lambda: {r[0] for r in world.conn.execute("SELECT caption_id FROM almanac.caption_text")}
    cards = lambda: dict(world.conn.execute("SELECT id, card FROM almanac.caption").fetchall())
    before, had = cards(), texts()
    made.compose(tid)
    assert had and texts() == had                                                    # nothing changed, nothing is written again
    mid = world.conn.execute("SELECT moments[1] FROM almanac.caption WHERE kind='occasion' ORDER BY position LIMIT 1").fetchone()[0]
    resting = {r[0] for r in world.conn.execute("SELECT id FROM almanac.caption WHERE sheets ? %s", (mid,))}
    assert {r[0] for r in world.conn.execute("SELECT kind FROM almanac.caption WHERE id = ANY(%s)", (list(resting),))} == {"occasion", "photo", "album"}
    world.pipe._void([mid])
    made.compose(tid)
    assert cards() == before and texts() == had - resting


def test_the_same_labels_in_another_order_are_no_new_facts():
    card = {"measured": ["a, b"], "matched": ["scene: lake, trail", "places in order: B; A"], "hints": ["x, y"], "whole": True}
    assert compose._facts(card) == compose._facts({**card, "matched": ["scene: lake, trail", "places in order: B; A"], "hints": ("y, x",)})
    assert compose._facts(card) != compose._facts({**card, "matched": ["scene: lake, trail", "places in order: A; B"]})
    assert compose._facts(card) != compose._facts({**card, "matched": ["scene: lake", "places in order: B; A"]})
    assert compose._facts(card) != compose._facts({**card, "measured": ["b, a"]})


def test_labels_come_in_the_order_they_were_given(world):
    from almanac import detect
    tid = written(world)
    run(world, Writer())
    mid = world.conn.execute("SELECT moment_id FROM almanac.answer LIMIT 1").fetchone()[0]
    world.conn.execute("DELETE FROM almanac.answer WHERE moment_id=%s", (mid,))
    for n, who in ((3, "a"), (1, "z"), (2, "m")):
        world.conn.execute("INSERT INTO almanac.answer (moment_id, source, answer, photos, created_at) SELECT %s, %s, '{}', array_agg(asset_id), now() + %s * interval '1 second' "
                           "FROM almanac.moment_asset WHERE moment_id=%s AND left_out IS NULL", (mid, who, n, mid))
    assert tid and list(detect.current(world.conn, mid)) == ["z", "m", "a"]


def test_a_caption_whose_picture_cannot_be_made_loses_its_text(world):
    tid, writer = written(world), Writer()
    run(world, writer)
    made = compose.Composer(world.pipe)
    made.compose(tid)
    made.ask(tid, "plain", "")
    run(world, writer)
    one = lambda q, *x: world.conn.execute(q, x).fetchone()
    cid, album = one("SELECT c.id, a.id FROM almanac.caption c JOIN almanac.caption a ON a.kind='album' AND c.id = ANY(a.builds_on) WHERE c.kind='occasion' ORDER BY c.position LIMIT 1")
    has = lambda i: one("SELECT count(*) FROM almanac.caption_text WHERE caption_id=%s", i)[0]
    assert has(cid) and has(album)
    made._save(tid, *remade(world, made, tid, without=cid))
    assert not one("SELECT 1 FROM almanac.caption WHERE id=%s", cid) and not has(cid)
    assert not has(album) and cid not in one("SELECT builds_on FROM almanac.caption WHERE id=%s", album)[0]    # nor what was written from it
    made.compose(tid)
    assert one("SELECT 1 FROM almanac.caption WHERE id=%s", cid) and not has(cid) and not has(album)            # it does not come back


def remade(world, made, tid, without):
    """The rows compose() would save, one of them without a picture."""
    rows = [{"id": i, "part": part, "kind": kind, "position": n, "moments": moments, "photos": photos, "owners": owners, "on": on, "card": card, "names": people,
             "sha": None if i == without else sha, "basis": set(sheets)} for i, part, kind, n, moments, photos, owners, on, card, people, sha, sheets in world.conn.execute(
        "SELECT id, part_id, kind, position, moments, photos, owners, builds_on, card, people, sha, sheets FROM almanac.caption WHERE trip_id=%s", (tid,))]
    return rows, dict(world.conn.execute("SELECT id, sheet_sha FROM almanac.moment WHERE sheet_sha IS NOT NULL")), "name"


def test_a_text_is_not_stored_if_a_photo_was_taken_out_while_it_was_written(world):
    from almanac import worker
    tid, writer = written(world), Writer()
    run(world, writer)
    made = compose.Composer(world.pipe)
    made.compose(tid)
    made.ask(tid, "plain", "")
    cid, mid = world.conn.execute("SELECT id, moments[1] FROM almanac.caption WHERE kind='occasion' ORDER BY position LIMIT 1").fetchone()

    class Slow(Writer):
        def complete(self, model, request):
            if not self.asked:  # meanwhile a person says no, and the trip is laid out anew
                photo = world.conn.execute("SELECT asset_id FROM almanac.moment_asset WHERE moment_id=%s AND left_out IS NULL ORDER BY position DESC LIMIT 1", (mid,)).fetchone()[0]
                world.pipe.review({world.a, world.b}, [], [str(photo)])
            return super().complete(model, request)

    slow, queue = Slow(), Queue(world.conn)
    world.conn.execute("UPDATE almanac.job SET priority=0 WHERE kind='caption'")
    world.conn.execute("UPDATE almanac.job SET priority=9 WHERE kind='caption' AND payload->>'caption'=%s", (cid,))
    job = queue.claim("caption")
    assert job.payload["caption"] == cid
    worker.handle(world.conn, world.settings, {"p": slow}, queue, job)
    assert slow.asked and not world.conn.execute("SELECT 1 FROM almanac.caption_text WHERE caption_id=%s", (cid,)).fetchone()
    assert "changed while" in world.conn.execute("SELECT last_error FROM almanac.job WHERE id=%s", (job.id,)).fetchone()[0]
    n = len(slow.asked)
    world.conn.execute("UPDATE almanac.job SET run_after=now() WHERE id=%s", (job.id,))
    worker.handle(world.conn, world.settings, {"p": slow}, queue, queue.claim("caption"))
    assert len(slow.asked) == n                                                       # and without a new go-ahead nothing is sent again


def test_medical_care_is_held_back_and_never_written_about(world):
    tid, writer = written(world), Writer()
    run(world, writer)
    mid = world.conn.execute("SELECT moment_id FROM almanac.answer WHERE source='x' LIMIT 1").fetchone()[0]
    world.conn.execute("""UPDATE almanac.answer SET answer = answer || '{"seen": "Someone has blood drawn."}' WHERE moment_id=%s AND source='x'""", (mid,))
    made = compose.Composer(world.pipe)
    made.compose(tid)
    assert not world.conn.execute("SELECT 1 FROM almanac.caption WHERE %s = ANY(moments)", (mid,)).fetchone()
    owner = world.conn.execute("SELECT owner_id FROM almanac.moment WHERE id=%s", (mid,)).fetchone()[0]
    for _ in range(2):                                                         # and it stays so
        world.pipe.build_moments(owner)
        assert {r[0] for r in world.conn.execute("SELECT left_out FROM almanac.moment_asset WHERE moment_id=%s", (mid,))} == {"maybe private"}


def test_a_set_that_became_small_can_still_be_labelled_and_written_about(world, monkeypatch):
    """Its sheet is still on the page. Once, a yes to it stopped the whole run, as its place and time were gone."""
    from almanac import pipeline
    tid = written(world)
    monkeypatch.setattr(pipeline, "ENOUGH", 1000)
    for m in (world.a, world.b):
        world.pipe.build_moments(m)
    small = world.conn.execute("SELECT context ? 'towns', sheet_sha IS NOT NULL FROM almanac.moment").fetchall()
    assert (True, True) in small and all(told == drawn for told, drawn in small)
    writer = Writer()
    run(world, writer)
    assert not world.conn.execute("SELECT 1 FROM almanac.job WHERE last_error IS NOT NULL").fetchone()
    compose.Composer(world.pipe).compose(tid)
    assert world.conn.execute("SELECT 1 FROM almanac.caption WHERE trip_id=%s", (tid,)).fetchone()


def test_without_a_place_the_writer_is_told_the_nearest_known_one(world):
    tid = written(world)
    run(world, Writer())
    ids = [m for m, in world.conn.execute("SELECT m.id FROM almanac.moment m JOIN almanac.trip_moment x ON x.moment_id = m.id WHERE x.trip_id=%s AND upload='allowed' ORDER BY starts_at", (tid,))]
    world.conn.execute("""UPDATE almanac.moment SET context = context || '{"towns": []}' WHERE id = ANY(%s)""", (ids[1:],))
    world.conn.execute("""UPDATE almanac.moment SET context = context || '{"towns": ["Smallville, Norway"]}' WHERE id=%s""", (ids[0],))
    compose.Composer(world.pipe).compose(tid)  # these people let no writer know any place
    assert "Smallville" not in str(world.conn.execute("SELECT array_agg(card) FROM almanac.caption").fetchone())
    world.pipe.settings = replace(world.pipe.settings, places_level="name")
    compose.Composer(world.pipe).compose(tid)
    cards = world.conn.execute("SELECT c.card, c.sheets, c.moments, (SELECT min(starts_at) FROM almanac.moment WHERE id = ANY(c.moments)) "
                               "FROM almanac.caption c WHERE trip_id=%s AND kind='occasion' ORDER BY position", (tid,)).fetchall()
    known, told = next(n for n, row in enumerate(cards) if ids[0] in row[2]), 0
    for n, (card, basis, _, at) in enumerate(cards):
        hint = [h for h in card["hints"] if h.startswith("where this was is not known")]
        assert not any(t.startswith("place: ") for t in card["matched"]) or n == known  # never as a fact
        assert bool(hint) == (abs(n - known) > 1 and abs(at - cards[known][3]) <= timedelta(days=2))  # its neighbours are told of it anyway
        assert not hint or "Smallville" in hint[0] and ids[0] in basis                  # and it goes when the go-ahead for that one goes
        told += bool(hint)
    assert told


def test_a_photo_without_a_file_does_not_stop_the_run(world, monkeypatch):
    """Immich can list a photo of which the preview is gone from the disk."""
    tid = written(world)
    run(world, Writer())
    made, keys = compose.Composer(world.pipe), "SELECT photos[1] FROM almanac.caption WHERE kind='photo'"
    made.compose(tid)
    first = {a for a, in world.conn.execute(keys)}
    real = world.pipe.db.previews
    monkeypatch.setattr(world.pipe.db, "previews", lambda ids: ["/up/gone.webp" if a in first else x for a, x in zip(ids, real(ids))])
    made.compose(tid)
    assert first and not first & {a for a, in world.conn.execute(keys)}
    assert world.conn.execute("SELECT 1 FROM almanac.caption WHERE kind='occasion'").fetchone()
    assert made._draw("0" * 16, list(first)[:1], one=True) is None  # also if it goes just then


def test_every_set_keeps_its_own_place(world):
    """Once, the place of the last set was given to all of them."""
    made = compose.Composer(world.pipe)
    shot = lambda state, lat: {"iso": None, "f": None, "shutter": None, "lat": lat, "lon": 10.0, "utc": START, "path": "/nowhere/x.jpg", "state": state}
    one = lambda n, town: {"photos": [n], "start": START + timedelta(days=n), "towns": [f"{town}, X"], "context": {}}
    sets = [one(1, "Mitte"), one(2, "Smallville"), one(3, "Wedding")]
    made._measure(sets, {1: shot("Berlin", 52.5), 2: shot("Elsewhere", 48.0), 3: shot("Berlin", 52.6)}, "name")
    assert [s["village"] for s in sets] == ["Berlin, X", None, "Berlin, X"]


def test_a_go_ahead_for_another_sheet_does_not_cover_a_caption(world):
    tid, writer = written(world), Writer()
    run(world, writer)
    made = compose.Composer(world.pipe)
    made.compose(tid)
    made.ask(tid, *TRAVEL)
    world.conn.execute("UPDATE almanac.moment SET sheet_sha='new', allowed_sha='new'")  # redrawn, and allowed again
    n = len(writer.asked)
    run(world, writer)
    assert len(writer.asked) == n


def test_words_of_an_album_go_when_a_photo_or_go_ahead_behind_them_does(world):
    tid, writer = written(world), Writer()
    run(world, writer)
    made = compose.Composer(world.pipe)
    made.compose(tid)
    made.ask(tid, *TRAVEL)
    run(world, writer)
    title = lambda: world.pipe.trip(tid)["title"]
    assert "Tents" in title()
    one = world.conn.execute("SELECT moments[1] FROM almanac.caption WHERE kind='album'").fetchone()[0]
    photo = world.conn.execute("SELECT asset_id FROM almanac.moment_asset WHERE moment_id=%s LIMIT 1", (one,)).fetchone()[0]
    world.conn.execute("UPDATE public.asset SET visibility='locked' WHERE id=%s", (photo,))
    assert "Tents" not in title()
    world.conn.execute("UPDATE public.asset SET visibility='timeline' WHERE id=%s", (photo,))
    assert "Tents" in title()
    world.conn.execute("UPDATE almanac.moment SET upload='waiting', allowed_sha=NULL WHERE id=%s", (one,))
    from almanac.web import Site
    assert "Tents" not in title() and one not in {m for r in Site(world.pipe, world.a)._written() for m in r[9]}


def test_only_text_on_the_sheet_and_birthdays_of_own_people_are_used(world, monkeypatch):
    tid, asked = written(world), []
    run(world, Writer())
    monkeypatch.setattr(world.pipe.db, "birthdays", lambda owners: asked.append(set(owners)) or [])
    monkeypatch.setattr(world.pipe.db, "signs", lambda ids: {a: [(f"SIGN {'ABCDEFGHIJ'[k % 10]}WORD", .99)] for k, a in enumerate(ids)})
    monkeypatch.setattr(compose.Composer, "_tiles", lambda self, o: o[0]["photos"][:1])  # one picture of each set was seen
    compose.Composer(world.pipe).compose(tid)
    cards = [r[0] for r in world.conn.execute("SELECT card->'matched' FROM almanac.caption WHERE kind='occasion'")]
    signs = [x for card in cards for x in card if x.startswith("readable")]
    assert signs and all(x.count("SIGN") == 1 for x in signs) and asked == [{world.a, world.b}]


def stops(world, change):
    """Lay out captions, change something, and see that nothing is written any more."""
    tid, writer = written(world), Writer()
    run(world, writer)
    made = compose.Composer(world.pipe)
    made.compose(tid)
    made.ask(tid, *TRAVEL)
    n = len(writer.asked)
    change()
    run(world, writer)
    return len(writer.asked) == n


def test_a_stricter_place_setting_stops_what_was_laid_out_before(world):
    from dataclasses import replace
    world.settings = world.pipe.settings = replace(world.settings, places_level="name")
    assert stops(world, lambda: world.conn.execute("""UPDATE almanac.user_setting SET profile = profile || '{"places": "off"}' WHERE owner_id=%s""", (world.b,)))


def test_a_provider_the_page_did_not_name_gets_nothing(world):
    assert stops(world, lambda: world.conn.execute("UPDATE almanac.moment SET allowed_to='{q}'"))


def test_a_caption_rests_on_everything_its_card_tells(world):
    """The occasions before and after are named in the hints: taking one of those back stops it too."""
    tid = written(world)
    run(world, Writer())
    compose.Composer(world.pipe).compose(tid)
    rows = world.conn.execute("SELECT moments, sheets, owners, kind, builds_on, id FROM almanac.caption ORDER BY position").fetchall()
    assert any(set(s) > set(m) for m, s, *_ in rows)
    whose = dict(world.conn.execute("SELECT id, owner_id FROM almanac.moment").fetchall())
    assert all(set(o) == {whose[m] for m in s} for _, s, o, *_ in rows)
    by = {i: set(s) for _, s, _, _, _, i in rows}
    assert all(by[b] <= set(s) for _, s, _, _, on, _ in rows for b in on)


def test_a_medical_hold_survives_an_earlier_photo(world):
    written(world)
    run(world, Writer())
    mid, owner, photos = world.conn.execute("SELECT m.id, m.owner_id, a.photos FROM almanac.answer a JOIN almanac.moment m ON m.id = a.moment_id "
                                            "WHERE a.source='x' AND m.owner_id=%s ORDER BY m.starts_at LIMIT 1", (world.a,)).fetchone()
    world.conn.execute("""UPDATE almanac.answer SET answer = answer || '{"seen": "A nurse gives an injection."}' WHERE moment_id=%s AND source='x'""", (mid,))
    world.pipe.build_moments(owner)
    world.conn.execute("DELETE FROM almanac.moment WHERE id=%s", (mid,))  # as when its first photo changes: another id, and the answers are gone
    world.pipe.build_moments(owner)
    assert {r[0] for r in world.conn.execute("SELECT left_out FROM almanac.moment_asset WHERE asset_id = ANY(%s)", (photos,))} == {"maybe private"}


def test_a_go_ahead_covers_only_the_providers_that_were_shown(world):
    from almanac.web import Site
    written(world)
    world.conn.execute("UPDATE almanac.moment SET upload='waiting', allowed_sha=NULL")
    site, sheets = Site(world.pipe, world.a), dict(world.conn.execute("SELECT id, sheet_sha FROM almanac.moment WHERE sheet_sha IS NOT NULL").fetchall())
    for told in ([], ["another"]):
        with pytest.raises(ValueError):
            site.post("look", {"to": told, "allow": sheets, "refuse": []})
    writer = Writer()
    world.conn.execute("UPDATE almanac.moment SET upload='allowed', allowed_sha=sheet_sha, allowed_to='{another}', checked_at=now()")
    run(world, writer)
    assert not writer.asked


def test_a_caption_with_an_incomplete_record_is_not_shown(world):
    from almanac.web import Site
    tid, writer = written(world), Writer()
    run(world, writer)
    made = compose.Composer(world.pipe)
    made.compose(tid)
    made.ask(tid, *TRAVEL)
    run(world, writer)
    world.conn.execute("UPDATE almanac.caption SET sheets = sheets - moments[1]")
    assert "Tents" not in world.pipe.trip(tid)["title"] and not Site(world.pipe, world.a).captions()["captions"]


def test_a_text_written_with_names_goes_to_no_writer_once_names_are_off(world, monkeypatch):
    from dataclasses import replace

    class Namer(Writer):
        def complete(self, model, request):
            reply = super().complete(model, request)
            return Reply(json.dumps({"caption": "Zelda by the lake."}), 100, 20) if request.tier == "occasion" and "Zelda" in request.text else reply
    tid, writer = written(world), Namer()
    run(world, writer)
    monkeypatch.setattr(world.pipe.db, "face_boxes", lambda ids: [(a, "Zelda Moe", .5) for a in ids])
    careful, open_ = world.settings, replace(world.settings, names_level="names")
    for settings in (open_, careful):
        world.settings = world.pipe.settings = settings
        made = compose.Composer(world.pipe)
        made.compose(tid)
        world.conn.execute("DELETE FROM almanac.caption_text t USING almanac.caption c WHERE c.id = t.caption_id AND c.kind <> 'occasion'")
        n = len(writer.asked)
        made.ask(tid, *TRAVEL)
        run(world, writer)
        sent = [q for _, q in writer.asked[n:]]
        assert {q.tier for q in sent} == {"occasion", "photo", "album"}               # with names off, the occasions are written again first
        assert ("Zelda" in " ".join(q.text for q in sent if q.tier == "album")) == (settings is open_)
    assert "Zelda" not in " ".join(q.text for q in sent)


def test_nothing_waits_for_an_occasion_that_was_given_up(world):
    """Its picture was drawn anew while the run went on: what is written from it would keep the run open for ever."""
    tid, writer = written(world), Writer()
    run(world, writer)
    made = compose.Composer(world.pipe)
    made.compose(tid)
    made.ask(tid, *TRAVEL)
    one, = world.conn.execute("SELECT c.id FROM almanac.caption c WHERE c.trip_id=%s AND c.kind='occasion' AND EXISTS (SELECT 1 FROM almanac.caption a WHERE a.kind='album' AND c.id = ANY(a.builds_on)) LIMIT 1", (tid,)).fetchone()
    world.conn.execute("UPDATE almanac.caption SET sha=repeat('0', 64) WHERE id=%s", (one,))
    run(world, writer)
    assert not world.conn.execute("SELECT kind, last_error FROM almanac.job WHERE state IN ('queued','running')").fetchall()
    assert dict(world.conn.execute("SELECT kind, stopped FROM almanac.caption WHERE trip_id=%s AND stopped IS NOT NULL AND kind <> 'photo'", (tid,)).fetchall()) == {"occasion": "redrawn", "album": "occasions"}


def test_an_airport_is_the_place_only_when_a_terminal_was_seen(world):
    made = compose.Composer(world.pipe)
    near = [{"name": "Big Airport", "kind": "large airport", "km": 3.0}]
    one = lambda scene: {"photos": [1], "start": START, "towns": ["Smallville, X"], "context": {"places": near}, "labels": {"scene": {"yes": [scene]}}}
    for level, scene, want in (("name", "transit", "Big Airport, X"), ("name", "home", None), ("kind", "transit", None)):
        sets = [one(scene)]
        made._measure(sets, {}, level)
        assert sets[0]["village"] == want


def test_a_stock_joke_is_sent_back():
    for text in ("Not a bad way to start.", "It gave the hills some competition.", "The dog stole the whole show.", "The sky put on quite a show."):
        assert "stock joke" in captions.must_fix(captions.problems("occasion", CARD, {"caption": text}))[0]


def test_an_album_may_not_leave_out_the_milestone_of_its_occasions():
    card = {"matched": ["mountain range Himalayas"], "written": ["Monday: They sat by the fire for the havan.", "Tuesday: Tea."]}
    text = lambda t: captions.must_fix(captions.problems("album", card, {"title": "Hills", "text": t}))
    assert text("Tea in the hills.") == ["the havan is missing, and it belongs in this album"] and not text("After the puja there was tea.")
    assert not captions.problems("album", card, {"title": "Hills", "text": "A very Himalayan tea after the havan."})


class Judge(Writer):
    """Finds one sentence of the first try unsupported, and weighs the second occasion highest."""

    def complete(self, model, request):
        if not request.questions:
            text = "They saw a bear. Tents by the lake." if "refused" not in request.text else "Tents by the lake, three of them." if self.learns else "They saw a bear. Tents again."
            self.asked.append((model.id, request))
            return Reply(json.dumps({"title": "Lake", "text": text} if request.tier == "album" else {"caption": text}), 100, 20) if request.tier != "detect" else super().complete(model, request)
        self.asked.append((model.id, request))
        bear = lambda q: 0.9 if "bear" in q["instructions"] else 0.1
        return Reply(json.dumps({q["name"]: {"o2": 2.9}.get(q["name"], 0.5) if request.tier == "weight" else 2.0 if q["name"] == "quality" else bear(q) for q in request.questions}), 100, 0)

    def __init__(self, learns=True):
        super().__init__()
        self.learns = learns


def judged(world, learns, voice="plain"):
    trip = written(world)
    spec = replace(world.settings.providers["p"], decisions_url="https://d")
    world.settings = world.pipe.settings = replace(world.settings, judge="x", providers={"p": spec})
    judge_, prompt = Judge(learns), captions.VOICES[voice]["prompt"]
    run(world, judge_)
    composer = compose.Composer(world.pipe)
    composer.compose(trip)
    composer.ask(trip, voice, prompt)
    run(world, judge_)
    return trip, judge_, composer, prompt


def test_the_judge_sends_a_text_back_once_and_flags_what_stays(world):
    trip, asked, *_ = judged(world, learns=True)
    rows = world.conn.execute("SELECT answer, problems, judged FROM almanac.caption_text").fetchall()
    assert rows and all("bear" not in captions.words(a) and not bad and j["quality"] == 2.0 for a, bad, j in rows)
    weighed = [q for _, q in asked.asked if q.tier == "weight"]
    n = world.conn.execute("SELECT count(*) FROM almanac.caption WHERE kind='occasion'").fetchone()[0]
    assert len(weighed) == 1 and not weighed[0].images and len(weighed[0].questions) == n > 1
    assert [w for w, in world.conn.execute("SELECT weight FROM almanac.caption WHERE kind='occasion' ORDER BY position, id")][:2] == pytest.approx([0.5, 2.9])


def test_what_the_judge_still_doubts_is_a_flag_for_a_person(world):
    trip, asked, composer, prompt = judged(world, learns=False)
    rows = world.conn.execute("SELECT answer, problems FROM almanac.caption_text").fetchall()
    assert rows and all("bear" in captions.words(a) and any("They saw a bear" in x for x in bad) for a, bad in rows)
    # Looked at later: a text is judged where it stands, and one that a person picked is not written again.
    world.conn.execute("UPDATE almanac.caption_text SET judged=NULL, problems='{}', better=true")
    n = len(asked.asked)
    assert composer.check(trip, "plain", prompt) == len(rows)
    run(world, asked)
    assert {q.tier for _, q in asked.asked[n:]} <= {"judge", "weight"}
    assert all(j and bad and better for j, bad, better in world.conn.execute("SELECT judged, problems, better FROM almanac.caption_text"))


def test_weighing_waits_for_a_new_look_at_the_sharing_and_gets_one(world):
    trip, asked, *_ = judged(world, learns=True)
    weighed = lambda: world.conn.execute("SELECT count(weight) FROM almanac.caption WHERE kind='occasion'").fetchone()[0]
    n = weighed()
    world.conn.execute("UPDATE almanac.caption SET weight=NULL")
    world.conn.execute("UPDATE almanac.moment SET checked_at = now() - interval '1 hour'")  # the last caption is long done
    Queue(world.conn).enqueue("weigh", trip, {"trip": trip, "voice": "plain"}, again=True)
    run(world, asked)
    assert n > 1 and not weighed()
    world.pipe.recall(world.a, {world.a, world.b})
    run(world, asked)
    assert weighed() == n


def test_the_days_that_mattered_are_the_big_ones():
    from types import SimpleNamespace
    from almanac.moments import chapters
    day = [d for d in range(8) for _ in range(12 if d != 3 else 90)]
    lib = lambda o: SimpleNamespace(day=day, rows={"id": [str(i) for i in range(len(day))]})
    kept = [("a", i) for i in range(len(day))]
    days = lambda **k: [day[v[0][1]] for v in chapters.big_days(kept, lib, **k)]
    assert days() == [3]  # by number of photos, while nothing was weighed
    weights = {str(i): {2: 2.9, 5: 1.9, 3: 1.0}.get(d, 0.5) for i, d in enumerate(day)}
    assert days(weights=weights) == [2, 5] and days(weights=weights, fewest=13) == []


def test_captions_of_a_partners_own_trip_can_be_read_and_not_changed(world):
    from almanac.web import Site
    trip = written(world)
    prompt, composer = captions.VOICES["plain"]["prompt"], compose.Composer(world.pipe)
    run(world, Writer())
    composer.compose(trip)
    composer.ask(trip, "plain", prompt)
    run(world, Writer())
    world.conn.execute("UPDATE almanac.trip SET members=%s, source='own' WHERE id=%s OR parent=%s", ([world.b], trip, trip))
    a, b = Site(world.pipe, world.a), Site(world.pipe, world.b)
    seen = a.captions()
    assert seen["captions"] and not any(c["mine"] for c in seen["captions"]) and not seen["trips"]
    assert all(c["mine"] for c in b.captions()["captions"])
    cid = seen["captions"][0]["id"]
    for path, body in (("caption", {"id": cid, "which": 0, "verdict": "wrong"}), ("write", {"trip": trip, "voice": "plain"})):
        with pytest.raises(ValueError):
            a.post(path, body)
    b.post("caption", {"id": cid, "which": 0, "verdict": "right"})
    # What its owner typed stays out of the texts, also when they share with nobody yet.
    world.conn.execute('DELETE FROM public.partner')
    world.conn.execute("UPDATE almanac.trip SET title='Dear diary', typed=true, typed_by=%s WHERE id=%s", (world.b, trip))
    composer.compose(trip)
    assert "diary" not in json.dumps([r[0] for r in world.conn.execute("SELECT card FROM almanac.caption")])


def test_the_number_of_key_pictures_follows_how_special_a_trip_is_and_a_persons_wish(world):
    base = {"days": 2, "big": 0, "feasts": 0, "standout": 0, "people": 0, "chosen": 40, "wish": None}
    s, n = world.settings, lambda **k: compose.keys({**base, **k}, world.settings)
    assert n()[0] <= 2 and not n()[2]                                          # a quiet weekend
    assert n(days=3, feasts=2, standout=4)[0] >= 7 and n(days=3, feasts=2, standout=4)[2]  # a wedding weekend
    assert n(days=40)[0] < n(days=10, big=4, standout=9, chosen=200)[0] <= 30    # long is not special
    assert n(days=26, big=7, feasts=5, standout=61, chosen=400)[0] == 30 and n(days=20, big=5, chosen=8)[0] == 2
    assert n(wish=0)[:2] == (0, n()[0]) and n(wish=45)[0] == 45 and n(wish=5)[2]
    assert compose.keys(base, replace(s, keys=0))[0] <= 1

    tid = written(world)
    site = Site(world.pipe, world.a)
    run(world, Writer())
    compose.Composer(world.pipe).compose(tid)
    count = lambda: world.conn.execute("SELECT count(*) FROM almanac.caption WHERE trip_id=%s AND kind='photo'", (tid,)).fetchone()[0]
    most = count()
    assert most >= 1 and site.post("keys", {"trip": tid, "n": 1})["trip"]["keys"]["n"] == 1 and count() == 1
    assert site.post("keys", {"trip": tid, "n": 0}) and count() == 0
    assert site.post("keys", {"trip": tid, "n": None})["trip"]["keys"]["wish"] is None and count() == most
    for bad in (-1, 61, True, "3"):
        with pytest.raises(ValueError):
            site.post("keys", {"trip": tid, "n": bad})
    with pytest.raises(ValueError):
        Site(world.pipe, world.stranger).post("keys", {"trip": tid, "n": 3})
