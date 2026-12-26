import json
from pathlib import Path

import pytest

from almanac import detect, profile, taxonomy
from almanac.config import ModelSpec, ProviderSpec, Route, Settings
from almanac.models import InvalidModelOutput, RequestRejected
from almanac.models.chat import Chat

CONTEXT = {"taken": "Taken: Friday.", "towns": ["Smallville, Norway"], "tags": "skiing 0.9",
           "places": [{"name": "Strip", "kind": "small airfield", "km": 0.3}], "spot": [44.5, -110.2]}
OWN = {"air": {"name": "x", "activities": {"wing_foil": "wing foiling"}}, "@scene": {"name": None, "activities": {"our_cabin": "our cabin"}}}


def test_a_request_holds_own_names_and_only_the_agreed_place_detail():
    texts = {level: detect.request(CONTEXT, b"x", OWN, level) for level in ("off", "kind", "name", "coordinates")}
    assert len({(r.prompt, json.dumps(r.schema)) for r in texts.values()}) == 1  # the same for every set, so providers can reuse it
    assert "Norway" not in texts["off"].about and "airfield nearby" not in texts["off"].about
    assert "Norway" in texts["kind"].about and "Smallville" not in texts["kind"].about and "Strip" not in texts["kind"].about
    assert "Smallville" in texts["name"].about and "44.5" not in texts["name"].about
    assert "44.50" in texts["coordinates"].about
    schema = texts["off"].schema["properties"]
    assert "air/wing_foil" in schema["activity"]["items"]["enum"] and "our_cabin" in schema["scene"]["items"]["enum"]
    assert "company" not in schema  # who someone was with never leaves the server


def test_two_models_or_a_hobby_or_a_person_decide():
    answers = {"a": {"activity": ["air/skydiving", "trail/camping"], "matters": "nice"},
               "b": {"activity": ["air/paragliding", "trail/camping"], "matters": "nice"}, "c": {"activity": [], "matters": "special"}}
    got = detect.labels(answers)
    assert got["activity"] == {"yes": ["trail/camping"], "maybe": ["air/skydiving", "air/paragliding"]} and got["matters"]["yes"] == ["nice"]
    assert set(detect.labels(answers, ["air/paragliding"])["activity"]["yes"]) == {"trail/camping", "air/paragliding"}
    assert detect.labels({**answers, "person": {"activity": ["air/base_jumping"]}})["activity"]["yes"] == ["air/base_jumping"]
    assert detect.labels({"a": answers["a"]})["activity"]["yes"] == ["air/skydiving", "trail/camping"]  # only one was asked


class Fake:
    def __init__(self, replies):
        self.replies, self.asked = replies, []

    def run(self, model, request, owners):
        self.asked.append(model.id)
        reply = self.replies[model.id]
        if isinstance(reply, Exception):
            raise reply
        return reply


def ask(how, replies, known=None):
    models = {m: ModelSpec(m, 1, 1, 1, "p") for m in replies}
    s = Settings(models=models, providers={"p": ProviderSpec("u", "K")}, routes={"r": Route(tuple(models), how)})
    s.check()
    fake = Fake(replies)
    return [m for m, _ in detect.ask(fake, s, "r", None, "owner", known)], fake.asked


def test_routes_vote_cascade_and_fall_back():
    yes, unsure, bad = {"activity": ["trail/hiking"]}, {"activity": ["other/other"]}, InvalidModelOutput("x")
    assert ask("vote", {"a": yes, "b": yes})[1] == ["a", "b"]
    assert ask("cascade", {"a": yes, "b": yes})[1] == ["a"]
    assert ask("cascade", {"a": unsure, "b": yes})[1] == ["a", "b"]
    assert ask("first", {"a": bad, "b": yes, "c": yes}) == (["b"], ["a", "b"])
    assert ask("vote", {"a": bad, "b": yes})[0] == ["b"]
    assert ask("vote", {"a": yes, "b": yes}, known={"a": yes})[1] == ["b"]  # an answer is never paid for twice
    with pytest.raises(RequestRejected):
        ask("vote", {"a": RequestRejected("401"), "b": RequestRejected("401")})


def test_settings_name_only_what_exists():
    with pytest.raises(ValueError):
        Settings(models={"m": ModelSpec("m", 1, 1, 1, "nowhere")}).check()
    with pytest.raises(ValueError):
        Settings(routes={"r": Route(("ghost",))}).check()
    s = Settings.load(Path(__file__).resolve().parents[2] / "deploy" / "almanac.example.toml")
    assert s.usd_per_set("cheapest") < s.usd_per_set("balanced") < s.usd_per_set("thorough") < 0.003


def test_provider_quirks_come_from_the_settings_and_a_router_may_report_its_price():
    import httpx
    seen = {}

    def handler(request):
        seen.update(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}],
                                         "usage": {"prompt_tokens": 1, "completion_tokens": 1, "cost": 0.004}})
    from almanac.models import Request
    chat = Chat(ProviderSpec("https://router.test/x", "K", {"route": "cheap"}, "max_completion_tokens"), "k", httpx.MockTransport(handler))
    reply = chat.complete(ModelSpec("auto", 1, 1, 1, "router", {"reasoning_effort": "low"}), Request("t", "p", {}, max_tokens=9))
    assert (seen["max_completion_tokens"], seen["route"], seen["reasoning_effort"], reply.cost) == (9, "cheap", "low", 0.004)
    assert "max_tokens" not in seen


def test_a_profile_accepts_only_what_fits():
    s = Settings.load(Path(__file__).resolve().parents[2] / "deploy" / "almanac.example.toml")
    p = profile.clean({"hobbies": ["air/paragliding", "own_racing/drone_racing", "nonsense"], "consent": True, "route": "cheapest",
                       "own": {"own_racing": {"name": "Racing", "activities": {"whatever": "Drone\nracing"}},
                               "@scene": {"activities": {"x": "our cabin"}}}}, s)
    assert p.hobbies == ["air/paragliding", "own_racing/drone_racing"] and p.done
    assert taxonomy.names(p.own)["own_racing/drone_racing"] == "Drone racing"
    for bad in ({"route": "gold"}, {"places": "street"}, {"consent": "yes"}, {"own": {"@secret": {"activities": {"a": "b"}}}}):
        with pytest.raises(ValueError):
            profile.clean(bad, s)


def test_the_setup_page_is_told_what_is_still_missing():
    s = Settings.load(Path(__file__).resolve().parents[2] / "deploy" / "almanac.example.toml")
    fresh = profile.alerts(profile.Profile(), s, allowed=False)
    assert any("Cloud detection is off" in a for a in fresh) and any("No hobbies" in a for a in fresh)
    done = profile.Profile(hobbies=["air/paragliding"], household=["x"], route="cheapest", done=True, consent=True)
    assert profile.alerts(done, s, allowed=True) == []
