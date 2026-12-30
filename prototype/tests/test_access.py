"""The door: the first person lets others in, Immich checks their password, and everybody keeps their own eyes."""
import base64
import hashlib
import http.client
import json
import threading
import uuid

import httpx
import pytest

from almanac import instance
from almanac.web import People, access
from almanac.web.access import Access, NoAccess
from almanac.web.app import place, server
from test_pipeline import world  # noqa: F401


class Immich:
    """Knows one password for everybody; the email is the account's id."""

    def __init__(self):
        self.asked, self.down = [], False

    def __call__(self, request):
        if self.down:
            raise httpx.ConnectError("down")
        self.asked.append(request.url.path)
        if request.url.path.endswith("logout"):
            assert request.headers["authorization"] == "Bearer immich-token"
            return httpx.Response(200, json={"successful": True})
        if request.method == "GET":
            return httpx.Response(200, json={"passwordLogin": True, "oauth": True} if request.url.path.endswith("features") else {"oauthButtonText": "Login with Us"})
        said = json.loads(request.content)
        if request.url.path.endswith("authorize"):
            self.away = said
            return httpx.Response(201, json={"url": "https://provider/?state=" + said["state"]})
        if request.url.path.endswith("callback"):
            proof = base64.urlsafe_b64encode(hashlib.sha256(said["codeVerifier"].encode()).digest()).rstrip(b"=").decode()
            if proof != self.away["codeChallenge"] or said["state"] != self.away["state"] or not said["url"].startswith(self.away["redirectUri"] + "?code="):
                return httpx.Response(400, json={"message": "no"})
            return httpx.Response(201, json={"accessToken": "immich-token", "userId": said["url"].split("?code=")[1].split("&")[0]})
        if said["password"] != "right":
            return httpx.Response(401, json={"message": "Incorrect email or password"})
        return httpx.Response(201, json={"accessToken": "immich-token", "userId": said["email"], "isAdmin": False})


@pytest.fixture
def immich():
    return Immich()


@pytest.fixture
def door(world, immich):  # noqa: F811
    return Access(world.pipe.db, world.conn, world.a, "http://immich", httpx.MockTransport(immich))


@pytest.fixture
def ask(world, door, tmp_path):  # noqa: F811
    for name, text in (("web/index.html", "the console"), ("web/runs.html", "runs"), ("web/signin.html", "sign in here"), ("web/_next/static/a.js", "1"), ("private.js", "not yours")):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text)
    page, listens = server(People(world.pipe, door), port=0, token="secret", web=tmp_path / "web")
    runs = threading.Thread(target=page.run, kwargs={"sockets": [listens]}, daemon=True)
    runs.start()
    host = f"127.0.0.1:{listens.getsockname()[1]}"

    def ask(path, body=None, cookie=None, origin=f"http://{host}"):
        c = http.client.HTTPConnection(host, timeout=30)
        head = {k: v for k, v in (("Cookie", cookie), ("Origin", origin if body is not None else None)) if v}
        c.request("GET" if body is None else "POST", path, None if body is None else json.dumps(body), head)
        r = c.getresponse()
        return r.status, r.read(), r.getheader("Set-Cookie")
    ask.host = host
    yield ask
    page.should_exit = True
    runs.join(10)


def test_only_who_was_let_in_can_sign_in(world, door, immich):  # noqa: F811
    with pytest.raises(NoAccess, match="no access"):
        door.sign_in(str(world.b), "right")
    door.allow(world.a, world.b, True)
    token = door.sign_in(str(world.b), "right")
    assert door.who(token) == world.b and immich.asked[-2:] == ["/api/auth/login", "/api/auth/logout"]  # no session stays open in Immich
    assert world.conn.execute("SELECT count(*) FROM almanac.session WHERE token_sha = %s", (token.encode(),)).fetchone() == (0,)
    with pytest.raises(NoAccess, match="let others in"):
        door.allow(world.b, world.c, True)
    for nobody in (world.a, uuid.uuid4()):
        with pytest.raises(ValueError):
            door.allow(world.a, nobody, True)
    door.allow(world.a, world.b, False)
    assert door.who(token) is None and door.who("made up") is None and door.who(None) is None
    first = door.sign_in(str(world.a), "right")
    assert door.who(first) == world.a
    world.conn.execute("UPDATE almanac.session SET seen_at = now() - interval '31 days'")
    assert door.who(first) is None
    again = door.sign_in(str(world.a), "right")
    world.conn.execute('UPDATE public."user" SET "deletedAt" = now() WHERE id=%s', (world.a,))
    assert door.who(again) is None  # the account in Immich is gone


def test_a_page_can_ask_whether_another_is_there(ask):
    def head(path):
        c = http.client.HTTPConnection(ask.host, timeout=30)
        c.request("HEAD", path)
        r = c.getresponse()
        return r.status, r.read(), r.getheader("Set-Cookie")
    assert head("/runs?x=1") == (200, b"", None) and head("/nowhere")[0] == 404
    assert {head(x)[::2] for x in ("/secret/", "/signin/back?code=1", "/api/home", "/../private.js")} == {(404, None)}  # neither data nor a login


def test_guessing_passwords_is_slow_and_a_silent_immich_lets_nobody_in(world, door, immich, monkeypatch):  # noqa: F811
    for _ in range(access.TRIES):
        with pytest.raises(NoAccess, match="does not know"):
            door.sign_in(str(world.a), "wrong")
    n = len(immich.asked)
    with pytest.raises(NoAccess, match="Too many"):
        door.sign_in(str(world.a), "right")
    assert len(immich.asked) == n
    assert door.sign_in(str(world.a), "right", "elsewhere")  # a stranger's guesses lock out nobody but the stranger
    monkeypatch.setattr(access, "EVERYWHERE", 8)
    for i in range(8):  # but not from ever new places
        with pytest.raises(NoAccess):
            door.sign_in(str(world.a), "wrong", f"place {i}")
    with pytest.raises(NoAccess, match="Too many"):
        door.sign_in(str(world.a), "right", "one more")
    assert door.sign_in(str(world.a), "right", "elsewhere")  # where they signed in before, they still can
    for i in range(8):
        with pytest.raises(NoAccess):
            door.sign_in("somebody else", "wrong", f"place {i}")
    n = len(immich.asked)
    with pytest.raises(NoAccess, match="Too many"):
        door.sign_in("somebody else", "wrong", "elsewhere")  # but only they: it is no place to guess at others from
    assert len(immich.asked) == n
    monkeypatch.setattr(access, "WAIT", 0)
    assert door.sign_in(str(world.a), "right")
    immich.down = True
    with pytest.raises(NoAccess, match="did not answer"):
        door.sign_in(str(world.a), "right")


def test_the_page_over_http(world, door, ask):  # noqa: F811
    assert ask("/")[1] == ask("/runs")[1] == b"sign in here" and ask("/_next/static/a.js")[1] == b"1"
    for path in ("/api/home", "/api/state", "/api/x.jpg", "/api/trips", "/api/usage"):
        assert ask(path)[0] == 401
    assert ask("/../private.js")[0] == ask("/_next/../../private.js")[0] == ask("/wrong/x.js")[0] == 404
    assert ask("/api/run", {"do": "stop", "id": 1})[0] == 401
    status, page, cookie = ask("/secret/")
    me = cookie.split(";")[0]
    assert status == 200 and b"url=/" in page and ask("/", cookie=me)[1] == b"the console" and ask("/runs", cookie=me)[1] == b"runs"
    mine = json.loads(ask("/api/home", cookie=me)[1])
    assert mine["user"] == str(world.a) and mine["access"] == {"first": str(world.a), "allowed": [str(world.a)]}
    login = {"email": str(world.b), "password": "right"}
    assert ask("/api/signin", login)[0] == 403
    assert ask("/api/access", {"user": str(world.b), "yes": True}, me, origin="http://elsewhere")[0] == 403
    assert json.loads(ask("/api/access", {"user": str(world.b), "yes": True}, me)[1])["access"]["allowed"] == [str(world.a), str(world.b)]
    assert ask("/api/signin", login, origin="http://elsewhere")[0] == ask("/api/signin", login, origin=None)[0] == 403
    status, _, cookie = ask("/api/signin", login)
    assert status == 200 and "HttpOnly" in cookie and "SameSite=Strict" in cookie
    cookie = cookie.split(";")[0]
    theirs = json.loads(ask("/api/home", cookie=cookie)[1])
    assert theirs["user"] == str(world.b)  # their own eyes, not the first person's
    assert json.loads(ask("/api/state", cookie=cookie)[1])["user"] == str(world.b) and json.loads(ask("/api/state", cookie=me)[1])["user"] == str(world.a)
    assert ask("/api/access", {"user": str(world.c), "yes": True}, cookie)[0] == 403
    assert ask("/api/spending", {"budget": 7, "auto": None}, cookie, origin="http://127.0.0.1:1")[0] == 403
    assert ask("/api/spending", {"budget": 7, "auto": None}, cookie)[0] == 200 and instance.over(world.settings, world.conn).budget_usd == 7
    assert json.loads(ask("/api/usage", cookie=cookie)[1])["budget"] == 7
    assert ask("/api/signout", {}, cookie)[0] == 200 and ask("/api/home", cookie=cookie)[0] == 401


def test_the_button_immich_shows_works_here_too(world, door, immich, ask):  # noqa: F811
    assert json.loads(ask("/api/ways")[1]) == {"password": True, "button": "Login with Us", "signed_in": False}
    status, said, mark = ask("/api/signin/away", {})
    assert status == 200 and json.loads(said)["url"].startswith("https://provider/") and "SameSite=Lax" in mark
    assert immich.away["redirectUri"].endswith("/signin/back")
    state, mark = immich.away["state"], mark.split(";")[0]
    answer = f"/signin/back?code={world.b}&state={state}"
    assert b"/signin?why=" in ask(answer)[1]  # somebody else's browser
    assert b"no%20access" in ask(answer, cookie=mark)[1]  # it is them, but nobody let them in
    assert b"/signin?why=" in ask(answer, cookie=mark)[1]  # an answer counts once
    door.allow(world.a, world.b, True)
    mark = ask("/api/signin/away", {})[2].split(";")[0]
    status, page, cookie = ask(f"/signin/back?code={world.b}&state={immich.away['state']}", cookie=mark)
    assert b"url=/\"" in page and json.loads(ask("/api/home", cookie=cookie.split(";")[0])[1])["user"] == str(world.b)
    assert json.loads(ask("/api/ways", cookie=cookie.split(";")[0])[1])["signed_in"] is True
    assert ask("/api/signin/away", {}, origin="http://elsewhere")[0] == 403


def test_nobody_pushes_out_somebody_who_is_signing_in(world, door, immich):  # noqa: F811
    _, mark = door.leave("http://here/signin/back", "home")
    said, n = immich.away, 0
    with pytest.raises(NoAccess, match="Too many"):
        for n in range(300):
            door.leave("http://here/signin/back", "a stranger")
    assert n == access.ALL_TRIES
    assert len(door._away) == access.AWAY + 1
    immich.away = said
    assert door.who(door.back(mark, f"code={world.a}&state={said['state']}")) == world.a


def test_where_somebody_comes_from():
    ours = "10.0.0.0/8"
    assert place("10.0.0.2", ["1.1.1.1, 2.2.2.2", "3.3.3.3"], ours) == "3.3.3.3"  # what the proxy added last
    assert place("9.9.9.9", ["3.3.3.3"], ours) == place("9.9.9.9", ["3.3.3.3"], None) == "9.9.9.9"  # not our proxy
    assert place("::ffff:10.0.0.2", ["::ffff:3.3.3.3"], ours) == place("10.0.0.2", ["3.3.3.3:5123"], ours) == "3.3.3.3"
    assert place("10.0.0.2", ["[2001:db8::1]:443"], ours) == place("2001:db8::2", [], ours) == "2001:db8::/64"
    assert place("10.0.0.2", ["nonsense"], ours) == "unknown"
    for near in ("127.0.0.1", "172.28.0.9", "10.1.2.3", "::1", "fd00::2", "::ffff:10.0.0.2"):
        assert place(near, ["1.1.1.1, 3.3.3.3"], "private") == "3.3.3.3"
    assert place("9.9.9.9", ["3.3.3.3"], "private") == "9.9.9.9" and place("100.64.0.7", ["3.3.3.3"], "private") == "100.64.0.7"
    assert place("172.28.0.9", [], "private") == "172.28.0.9"
