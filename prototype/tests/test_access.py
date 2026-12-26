"""The door: the first person lets others in, Immich checks their password, and everybody keeps their own eyes."""
import http.client
import json
import threading
import uuid

import httpx
import pytest

from almanac import instance
from almanac.web import People, access, server
from almanac.web.access import Access, NoAccess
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
        said = json.loads(request.content)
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
def ask(world, door):  # noqa: F811
    page = server(People(world.pipe, door), port=0, token="secret")
    threading.Thread(target=page.serve_forever, daemon=True).start()
    host = f"127.0.0.1:{page.server_address[1]}"

    def ask(path, body=None, cookie=None, origin=f"http://{host}"):
        c = http.client.HTTPConnection(host, timeout=30)
        head = {k: v for k, v in (("Cookie", cookie), ("Origin", origin if body is not None else None)) if v}
        c.request("GET" if body is None else "POST", path, None if body is None else json.dumps(body), head)
        r = c.getresponse()
        return r.status, r.read(), r.getheader("Set-Cookie")
    yield ask
    page.shutdown()
    page.server_close()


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


def test_guessing_passwords_is_slow_and_a_silent_immich_lets_nobody_in(world, door, immich, monkeypatch):  # noqa: F811
    for _ in range(access.TRIES):
        with pytest.raises(NoAccess, match="does not know"):
            door.sign_in(str(world.a), "wrong")
    n = len(immich.asked)
    with pytest.raises(NoAccess, match="Too many"):
        door.sign_in(str(world.a), "right")
    assert len(immich.asked) == n
    monkeypatch.setattr(access, "WAIT", 0)
    assert door.sign_in(str(world.a), "right")
    immich.down = True
    with pytest.raises(NoAccess, match="did not answer"):
        door.sign_in(str(world.a), "right")


def test_the_page_over_http(world, door, ask):  # noqa: F811
    assert b"Sign in with your Immich account" in ask("/")[1] and ask("/home")[0] == ask("/state")[0] == ask("/x.jpg")[0] == ask("/wrong/home")[0] == 401
    assert ask("/run", {"do": "stop", "id": 1})[0] == 401
    mine = json.loads(ask("/secret/home")[1])
    assert mine["user"] == str(world.a) and mine["access"] == {"first": str(world.a), "allowed": [str(world.a)]}
    login = {"email": str(world.b), "password": "right"}
    assert ask("/signin", login)[0] == 403
    assert ask("/secret/access", {"user": str(world.b), "yes": True}, origin="http://elsewhere")[0] == 403
    assert json.loads(ask("/secret/access", {"user": str(world.b), "yes": True})[1])["access"]["allowed"] == [str(world.a), str(world.b)]
    assert ask("/signin", login, origin="http://elsewhere")[0] == ask("/signin", login, origin=None)[0] == 403
    status, _, cookie = ask("/signin", login)
    assert status == 200 and "HttpOnly" in cookie and "SameSite=Strict" in cookie
    cookie = cookie.split(";")[0]
    theirs = json.loads(ask("/home", cookie=cookie)[1])
    assert theirs["user"] == str(world.b)  # their own eyes, not the first person's
    assert json.loads(ask("/state", cookie=cookie)[1])["user"] == str(world.b) and json.loads(ask("/secret/state")[1])["user"] == str(world.a)
    assert ask("/access", {"user": str(world.c), "yes": True}, cookie)[0] == 403
    assert ask("/spending", {"budget": 7, "auto": None}, cookie, origin="http://127.0.0.1:1")[0] == 403
    assert ask("/spending", {"budget": 7, "auto": None}, cookie)[0] == 200 and instance.over(world.settings, world.conn).budget_usd == 7
    assert ask("/signout", {}, cookie)[0] == 200 and ask("/home", cookie=cookie)[0] == 401
