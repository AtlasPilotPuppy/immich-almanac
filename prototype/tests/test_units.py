import json
from pathlib import Path

import httpx
import jsonschema
import pytest

from almanac.config import ConsentMode, ModelSpec, ProviderSpec, Settings, cloud_allowed
from almanac.models import Request, RequestRejected
from almanac.models.chat import Chat
from almanac.source.paths import map_path

ROOT = Path(__file__).resolve().parents[2]
MODEL = ModelSpec("m", 1.0, 2.0, 100)
HOST = ProviderSpec("https://models.test/chat", "KEY")
REQ = Request("t1", "hi", {"type": "object"}, images=(b"x",))


def test_example_settings_load():
    s = Settings.load(ROOT / "deploy" / "almanac.example.toml")
    assert s.consent_mode is ConsentMode.OPT_IN and s.date_floor.year == 1900


def test_unknown_setting_is_an_error(tmp_path):
    (tmp_path / "s.toml").write_text("budget = 5\n")
    with pytest.raises(ValueError):
        Settings.load(tmp_path / "s.toml")


@pytest.mark.parametrize("mode,choice,allowed", [
    (ConsentMode.OPT_IN, None, False), (ConsentMode.OPT_IN, True, True),
    (ConsentMode.OPT_OUT, None, True), (ConsentMode.OPT_OUT, False, False)])
def test_consent(mode, choice, allowed):
    assert cloud_allowed(mode, choice) is allowed


def test_path_mapping():
    m = {"/usr/src/app/upload": "/immich"}
    assert map_path("/usr/src/app/upload/thumbs/a.webp", m) == "/immich/thumbs/a.webp"
    assert map_path("/usr/src/app/upload-other/a", m) is None
    assert map_path("/usr/src/app/upload/../../etc/passwd", m) is None


def test_contract_schemas_are_valid():
    files = sorted((ROOT / "contracts" / "schemas").glob("*.json"))
    assert len(files) == 5
    for f in files:
        jsonschema.Draft202012Validator.check_schema(json.loads(f.read_text()))


def _client(handler):
    return Chat(HOST, "k", transport=httpx.MockTransport(handler), sleep=lambda s: None)


def test_chat_retries_then_parses():
    seen = []

    def handler(request):
        seen.append(json.loads(request.content))
        if len(seen) == 1:
            return httpx.Response(429, headers={"retry-after": "1"})
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}],
                                         "usage": {"prompt_tokens": 7, "completion_tokens": 3}})

    reply = _client(handler).complete(MODEL, REQ)
    assert (reply.input_tokens, reply.output_tokens, len(seen)) == (7, 3, 2)
    assert seen[0]["messages"][0]["content"][1]["image_url"]["url"].startswith("data:image/jpeg;base64,")


def test_chat_client_error_is_not_billed():
    with pytest.raises(RequestRejected):
        _client(lambda r: httpx.Response(400)).complete(MODEL, REQ)


def test_a_refusal_says_why_but_shows_no_key():
    why = {"error": {"code": "invalid_prompt", "type": "invalid_request_error", "message": "refused for sk-abcdefghijklmnop1234 by policy"}}
    with pytest.raises(RequestRejected) as e:
        _client(lambda r: httpx.Response(400, json=why)).complete(MODEL, REQ)
    assert "invalid_prompt" in str(e.value) and "by policy" in str(e.value) and "abcdefghij" not in str(e.value)


@pytest.mark.parametrize("status", [408, 500, 502, 504, 520])
def test_possibly_billed_failures_are_not_retried_or_called_free(status):
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(status)

    with pytest.raises(httpx.HTTPStatusError):
        _client(handler).complete(MODEL, REQ)
    assert len(calls) == 1


@pytest.mark.parametrize("key", ["sk-se\ncret", "sk se", "sk-\u00e9", "   "])
def test_bad_key_is_rejected_without_echoing_it(key):
    with pytest.raises(ValueError) as error:
        Chat(HOST, key)
    assert "sk" not in str(error.value)


def test_a_drive_is_named_from_where_it_set_out_but_a_flight_from_where_the_plane_was():
    from almanac.moments import describe
    stops = [(d, 5, f"T{d}", s, "X", [], [lat, 0.0]) for d, s, lat in ((1, "Middle", 45), (2, "Further", 52), (3, "Far", 60))]
    title = lambda start, seen=(): describe.title(describe.facts(stops, seen, start=start))
    assert title(None) == "Middle to Far" and title("Home") == "Home to Far" and title("Far") == "Middle to Far"
    assert title("Home", [{next(iter(describe.FLYING))}]) == "Flying from Middle to Far"


def test_reused_and_kept_tokens_have_their_own_price():
    m = ModelSpec("m", 1, 5, 0, usd_per_mtok_cached=0.05, usd_per_mtok_write=1.25)
    assert m.cost(1000, 100) == pytest.approx(0.0015) and m.cost(1000, 100, cached=600, written=300) == pytest.approx((100 + 600 * 0.05 + 300 * 1.25 + 500) / 1e6)
    assert ModelSpec("m", 1, 5, 0).cost(1000, 100, 600, 300) == pytest.approx(0.0015)
