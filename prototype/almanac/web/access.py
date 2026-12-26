"""Who may use the page. The first person (`serve --user`) always may, and lets others in by name. They sign in with their Immich
login, which Immich itself checks: the password goes to Immich and nowhere else, and is not kept. There is one kind of access.
Everybody still sees only the photos they can open in Immich."""
from __future__ import annotations

import hashlib
import secrets
import threading
import time
from uuid import UUID

import httpx

DAYS, TRIES, ALL_TRIES, WAIT = 30, 5, 40, 300  # a session; wrong passwords for one login and in all, within so many seconds


class NoAccess(ValueError):
    pass


class Access:
    def __init__(self, db, conn, first: UUID, immich_url: str | None = None, transport: httpx.BaseTransport | None = None):
        """db and conn belong to this object alone, so that nobody waits at the door for a long question of somebody else."""
        self.db, self.conn, self.first, self.lock = db, conn, first, threading.Lock()
        self.url, self.transport, self._wrong = (immich_url or "").rstrip("/"), transport, []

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

    def sign_in(self, email: str, password: str) -> str:
        """A new session, as the token for the browser."""
        email = email.strip().casefold()
        if not email or not password:
            raise NoAccess("Please enter your email and password.")
        with self.lock:
            now = time.monotonic()
            self._wrong = [(t, e) for t, e in self._wrong if now - t < WAIT]
            if len(self._wrong) >= ALL_TRIES or sum(e == email for _, e in self._wrong) >= TRIES:
                raise NoAccess("Too many tries. Please wait five minutes.")
            self._wrong.append((now, email))  # counted before Immich answers, so that many at once do not slip through
        user = self._ask_immich(email, password)
        with self.lock:
            self._wrong = [(t, e) for t, e in self._wrong if e != email]
        if not self.may(user):
            raise NoAccess(f"Your Immich login is right, but you have no access to this page yet. Ask {self.db.user_names().get(self.first, 'the person who runs it')}.")
        token = secrets.token_urlsafe(32)
        self.conn.execute("DELETE FROM almanac.session WHERE seen_at < now() - make_interval(days => %s)", (DAYS,))
        self.conn.execute("INSERT INTO almanac.session (token_sha, user_id) VALUES (%s,%s)", (_sha(token), user))
        return token

    def _ask_immich(self, email: str, password: str) -> UUID:
        if not self.url:
            raise NoAccess("The settings file does not say where Immich is (immich_url).")
        try:
            with httpx.Client(base_url=self.url + "/api", timeout=15, transport=self.transport) as immich:
                r = immich.post("/auth/login", json={"email": email, "password": password})
                if r.status_code in (400, 401, 403):
                    if "disabled" in r.text:
                        raise NoAccess("Your Immich does not let people sign in with a password.")
                    raise NoAccess("Immich does not know this email and password. If you use another button to sign in to Immich, set a password there first.")
                r.raise_for_status()
                said = r.json()
                user = UUID(said["userId"])
                try:  # it was only a question: leave no open session behind in Immich
                    immich.post("/auth/logout", headers={"Authorization": f"Bearer {said['accessToken']}"})
                except httpx.HTTPError:
                    pass
                return user
        except NoAccess:
            raise
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            raise NoAccess("Immich did not answer. Please try again.") from None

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
