"""Where Immich keys live: encrypted in Almanac's own database, so that nothing but Postgres is needed. The secret that opens them is not in
the database: ALMANAC_SECRET, or a file in the data folder made at first use. Whoever has a secrets manager can hand the worker
IMMICH_API_KEYS instead; that comes first. A key is never shown again, logged, or part of an error."""
from __future__ import annotations

import os
from uuid import UUID

import httpx
from cryptography.fernet import Fernet, InvalidToken

from almanac.config import Settings, immich_key, immich_people

ALBUMS = {"user.read", "album.create", "album.read", "album.update", "album.delete", "albumAsset.create", "albumAsset.delete", "albumUser.create", "asset.read", "asset.share", "activity.statistics"}
SCORES = {"tag.create", "tag.read", "tag.asset", "asset.update"}
NAMES = {"person.update"}  # names given on the page
FACES = {"person.create", "face.read", "face.update"}  # whom somebody named by hand becomes a person in Immich, see almanac.known
LINKS = {"albumUser.delete", "sharedLink.create", "sharedLink.read", "sharedLink.update", "sharedLink.delete"}  # links for guests, and taking somebody off an album again
STACKS = {"stack.create", "stack.read", "stack.delete", "asset.update"}


def _box(settings: Settings) -> Fernet:
    if secret := os.environ.get("ALMANAC_SECRET"):
        try:
            return Fernet(secret)
        except ValueError:
            raise RuntimeError("ALMANAC_SECRET is not 32 bytes in URL-safe base64") from None
    path = settings.data_dir / "vault.key"
    try:
        with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
            f.write(Fernet.generate_key())
    except FileExistsError:
        pass
    return Fernet(path.read_bytes())


def seal(settings: Settings, text: str) -> bytes:
    return _box(settings).encrypt(text.encode())


def unseal(settings: Settings, sealed: bytes) -> str | None:
    """None if it was sealed with another secret."""
    try:
        return _box(settings).decrypt(bytes(sealed)).decode()
    except InvalidToken:
        return None


def check(url: str | None, key: str, user: UUID, transport: httpx.BaseTransport | None = None) -> list[str]:
    """What this key may do. Refused: somebody else's, one that cannot make albums, and one that could do more than Almanac needs."""
    key = key.strip()
    if not url:
        raise ValueError("the settings do not say where Immich is (immich_url)")
    if not 20 <= len(key) <= 200 or not all("!" <= c <= "~" for c in key):
        raise ValueError("this does not look like an Immich key")
    try:
        with httpx.Client(base_url=url.rstrip("/") + "/api", headers={"x-api-key": key}, timeout=15, transport=transport) as immich:
            me, mine = (immich.get(p) for p in ("/users/me", "/api-keys/me"))
            if 401 in (me.status_code, mine.status_code):
                raise ValueError("Immich does not know this key")
            if me.status_code == 403:
                raise ValueError("this key also needs: user.read")
            who, may = UUID(me.raise_for_status().json()["id"]), set(mine.raise_for_status().json()["permissions"])
    except (httpx.HTTPError, KeyError, TypeError):
        raise ValueError("Immich did not answer") from None
    if who != user:
        raise ValueError("this key belongs to somebody else")
    if too := may - ALBUMS - STACKS - SCORES - NAMES - FACES - LINKS:
        raise ValueError(f"this key may do more than Almanac needs: make one without {', '.join(sorted(too)[:5])}")
    if missing := ALBUMS - may:
        raise ValueError(f"this key also needs: {', '.join(sorted(missing))}")
    return sorted(may)


def put(conn, settings: Settings, user: UUID, key: str, may: list[str]) -> None:
    conn.execute("INSERT INTO almanac.immich_key (user_id, sealed, may) VALUES (%s,%s,%s) ON CONFLICT (user_id) DO UPDATE SET sealed=excluded.sealed, may=excluded.may, added_at=now()",
                 (user, _box(settings).encrypt(key.strip().encode()), may))


def forget(conn, user: UUID) -> None:
    conn.execute("DELETE FROM almanac.immich_key WHERE user_id=%s", (user,))


REFUSED = "Immich does not accept the key kept here for this library, which happens until the worker is started again after new keys were made"


def key(conn, settings: Settings, user) -> str | None:
    """This person's own Immich key, or None."""
    if found := immich_key(settings, user):
        return found
    row = conn.execute("SELECT sealed FROM almanac.immich_key WHERE user_id=%s", (user,)).fetchone()
    if not row:
        return None
    try:
        return _box(settings).decrypt(bytes(row[0])).decode()
    except InvalidToken:
        raise RuntimeError("the stored Immich key cannot be opened: the secret has changed. Add the key again") from None


def people(conn) -> list[str]:
    """Whose keys are here, for the worker to say."""
    return sorted({*immich_people(), *(str(u) for u, in conn.execute("SELECT user_id FROM almanac.immich_key"))})


def state(conn, user: UUID) -> dict:
    """For the page: whether albums can be made in this person's name, and where the key came from."""
    row = conn.execute("SELECT added_at, may FROM almanac.immich_key WHERE user_id=%s", (user,)).fetchone()
    told = conn.execute("SELECT about->'albums' ? %s FROM almanac.alive WHERE name='worker'", (str(user),)).fetchone()
    return {"here": bool(row), "since": row and row[0].isoformat(), "stacks": bool(row and STACKS <= set(row[1])), "ready": bool(row or told and told[0]), "needs": sorted(ALBUMS), "for_stacks": sorted(STACKS), "names": bool(row and NAMES <= set(row[1])), "for_names": sorted(NAMES), "faces": bool(row and FACES | NAMES <= set(row[1])), "for_faces": sorted(FACES), "scores": bool(row and SCORES <= set(row[1])), "for_scores": sorted(SCORES)}
