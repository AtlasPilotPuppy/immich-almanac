"""Who may use the page. The first person (`serve --user`) always may, and lets others in by name. They sign in the
way they sign in to Immich, and Immich itself checks it: a password goes to Immich and nowhere else, and is not kept; the button of a provider
(OAuth) leads there and back. There is one kind of access.
Everybody still sees only the photos they can open in Immich."""
from __future__ import annotations

import base64
import hashlib
import secrets
import threading
import time
from contextlib import contextmanager
from uuid import UUID

import httpx

EVERYWHERE, CEILING, AWAY = 50, 400, 8  # wrong passwords for one login from all places, and for all logins; sign-ins at the provider from one place
DAYS, TRIES, ALL_TRIES, WAIT, ASKING = 30, 5, 20, 300, 4  # a session; wrong passwords from one place for one login and in all, within so many seconds; questions to Immich at once


class NoAccess(ValueError):
    pass


class Access:
    def __init__(self, db, conn, first: UUID, immich_url: str | None = None, transport: httpx.BaseTransport | None = None):
        """db and conn belong to this object alone, so that nobody waits at the door for a long question of somebody else."""
        self.db, self.conn, self.first, self.lock = db, conn, first, threading.Lock()
        self.url, self.transport, self._wrong = (immich_url or "").rstrip("/"), transport, []
        self._away: dict[str, tuple[float, str, str, str, str]] = {}  # people who are at the provider Immich uses
        self._asking, self._leaving = threading.BoundedSemaphore(ASKING), threading.BoundedSemaphore(ASKING)
        self._known: dict[tuple[str, str], None] = {}  # who has signed in from where: strangers' guesses elsewhere do not count against them there
        self._left: list[tuple[float, str]] = []
        self._ways: tuple[float, dict] = (0.0, {})
        self._address = ""

    def may(self, user: UUID) -> bool:
        """Asked again at every request: access and accounts can end at any moment."""
        if user not in self.db.user_names():
            return False
        return user == self.first or bool(self.conn.execute("SELECT 1 FROM almanac.access WHERE user_id=%s", (user,)).fetchone())

    def allow(self, by: UUID, user: UUID, yes: bool) -> None:
        if by != self.first:
            raise NoAccess("only the person who set up this page can let others in")
        if user == self.first or user not in self.db.user_names():
            raise ValueError("choose somebody else who has an account in Immich")
        with self.conn.transaction():
            if yes is True:
                self.conn.execute("INSERT INTO almanac.access (user_id, allowed_by) VALUES (%s,%s) ON CONFLICT DO NOTHING", (user, by))
            else:
                self.conn.execute("DELETE FROM almanac.access WHERE user_id=%s", (user,))
                self.conn.execute("DELETE FROM almanac.session WHERE user_id=%s", (user,))

    def allowed(self) -> list[str]:
        return [str(self.first), *(str(u) for u, in self.conn.execute("SELECT user_id FROM almanac.access WHERE user_id <> %s ORDER BY allowed_at", (self.first,)))]

    def sign_in(self, email: str, password: str, place: str = "") -> str:
        """A new session, as the token for the browser. place: where it comes from, so that a stranger's wrong guesses lock out nobody else."""
        email = email.strip().casefold()
        if not email or not password:
            raise NoAccess("Please enter your email and password.")
        with self.lock:
            now = time.monotonic()
            self._wrong = [w for w in self._wrong if now - w[0] < WAIT]
            here = [e for _, e, p in self._wrong if p == place]
            if len(here) >= ALL_TRIES or here.count(email) >= TRIES or (email, place) not in self._known and (sum(w[1] == email for w in self._wrong) >= EVERYWHERE or len(self._wrong) >= CEILING):
                raise NoAccess("Too many tries. Please wait five minutes.")
            self._wrong.append((now, email, place))  # counted before Immich answers, so that many at once do not slip through
        with self._turn(self._asking):
            user = self._ask_immich(email, password)
        with self.lock:
            self._wrong = [w for w in self._wrong if w[1:] != (email, place)]
        token = self.open(user)
        with self.lock:
            self._known = dict.fromkeys([*[k for k in self._known if k != (email, place)][-999:], (email, place)])
        return token

    @staticmethod
    @contextmanager
    def _turn(gate: threading.BoundedSemaphore):
        """A few questions to Immich at once, and nobody waits long for a turn."""
        if not gate.acquire(timeout=10):
            raise NoAccess("Too many people are signing in at the moment. Please try again.")
        try:
            yield
        finally:
            gate.release()

    def open(self, user: UUID) -> str:
        """A session for somebody Immich, or the secret address, has vouched for."""
        if not self.may(user):
            raise NoAccess(f"Your Immich login is right, but you have no access to this page yet. Ask {self.db.user_names().get(self.first, 'the person who runs it')}.")
        token = secrets.token_urlsafe(32)
        self.conn.execute("DELETE FROM almanac.session WHERE seen_at < now() - make_interval(days => %s)", (DAYS,))
        self.conn.execute("INSERT INTO almanac.session (token_sha, user_id) VALUES (%s,%s)", (_sha(token), user))
        return token

    def _immich(self) -> httpx.Client:
        if not self.url:
            raise NoAccess("The settings file does not say where Immich is (immich_url).")
        return httpx.Client(base_url=self.url + "/api", timeout=15, transport=self.transport)

    def _vouched(self, immich: httpx.Client, r: httpx.Response) -> UUID:
        r.raise_for_status()
        said = r.json()
        user = UUID(said["userId"])
        try:  # it was only a question: leave no open session behind in Immich
            immich.post("/auth/logout", headers={"Authorization": f"Bearer {said['accessToken']}"})
        except httpx.HTTPError:
            pass
        return user

    def _ask_immich(self, email: str, password: str) -> UUID:
        try:
            with self._immich() as immich:
                r = immich.post("/auth/login", json={"email": email, "password": password})
                if r.status_code in (400, 401, 403):
                    raise NoAccess("Immich does not know this email and password.")
                return self._vouched(immich, r)
        except NoAccess:
            raise
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            raise NoAccess("Immich did not answer. Please try again.") from None

    def ways(self) -> dict:
        """How one signs in to this Immich: with a password, with the button of its provider, or both. Asked once a minute."""
        at, known = self._ways
        if known and time.monotonic() - at < 60:
            return known
        try:
            with self._immich() as immich:
                can, how = (immich.get(p).raise_for_status().json() for p in ("/server/features", "/server/config"))
                known = {"password": bool(can.get("passwordLogin")), "button": str(how.get("oauthButtonText") or "Sign in")[:60] if can.get("oauth") else None}
                self._address = str(how.get("externalDomain") or "").rstrip("/")
        except (httpx.HTTPError, ValueError, AttributeError):
            return {"password": True, "button": None, "silent": True}
        self._ways = (time.monotonic(), known)
        return known

    def address(self) -> str:
        """Under which Immich says it is reached from outside; empty if it does not say."""
        if not self._address:
            self.ways()
        return self._address if self._address.startswith(("https://", "http://")) else ""

    def leave(self, back: str, place: str = "") -> tuple[str, str]:
        """Off to the provider Immich uses. back: our address the provider sends people to, which it has to know. Returns where to go, and the
        browser's own mark, without which an answer from there is worth nothing."""
        with self.lock:
            now = time.monotonic()
            self._left = [x for x in self._left if now - x[0] < WAIT]
            if sum(p == place for _, p in self._left) >= ALL_TRIES:
                raise NoAccess("Too many tries. Please wait five minutes.")
            self._left.append((now, place))
        mark, state, proof = (secrets.token_urlsafe(32) for _ in range(3))
        challenge = base64.urlsafe_b64encode(hashlib.sha256(proof.encode()).digest()).rstrip(b"=").decode()
        try:
            with self._turn(self._leaving), self._immich() as immich:
                url = immich.post("/oauth/authorize", json={"redirectUri": back, "state": state, "codeChallenge": challenge}).raise_for_status().json()["url"]
        except NoAccess:
            raise
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            raise NoAccess("Immich did not answer. Please try again.") from None
        if not str(url).startswith(("https://", "http://")):
            raise NoAccess("Immich gave no address to sign in at.")
        with self.lock:
            now = time.monotonic()
            self._away = {k: v for k, v in self._away.items() if now - v[0] < 2 * WAIT}
            for old in [k for k, v in self._away.items() if v[4] == place][:-(AWAY - 1)]:  # one's own oldest, never somebody else's
                del self._away[old]
            self._away[mark] = (now, state, proof, back, place)
        return url, mark

    def back(self, mark: str | None, query: str) -> str:
        """Somebody comes back with an answer. Immich checks it, and tells who it is."""
        with self.lock:
            at, state, proof, back, _ = self._away.pop(mark or "", (0.0, "", "", "", ""))
        if not state or time.monotonic() - at > 2 * WAIT:
            raise NoAccess("This sign-in took too long, or began in another browser. Please try again.")
        try:
            with self._turn(self._asking), self._immich() as immich:
                r = immich.post("/oauth/callback", json={"url": f"{back}?{query}", "state": state, "codeVerifier": proof})
                if r.status_code in (400, 401, 403):
                    raise NoAccess("Immich did not accept this sign-in.")
                user = self._vouched(immich, r)
        except NoAccess:
            raise
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            raise NoAccess("Immich did not answer. Please try again.") from None
        return self.open(user)

    def who(self, token: str | None) -> UUID | None:
        if not token:
            return None
        row = self.conn.execute("SELECT user_id, seen_at < now() - interval '1 hour' FROM almanac.session WHERE token_sha=%s AND seen_at > now() - make_interval(days => %s)", (_sha(token), DAYS)).fetchone()
        if not row or not self.may(row[0]):
            return None
        if row[1]:
            self.conn.execute("UPDATE almanac.session SET seen_at=now() WHERE token_sha=%s", (_sha(token),))
        return row[0]

    def sign_out(self, token: str | None) -> None:
        if token:
            self.conn.execute("DELETE FROM almanac.session WHERE token_sha=%s", (_sha(token),))


def _sha(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()
