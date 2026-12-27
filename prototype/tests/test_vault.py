"""Immich keys in Almanac's own database: checked, encrypted, never shown again."""
from uuid import uuid4

import httpx
import pytest

from almanac import store, vault
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Here:
    data_dir: Path
    immich_keys: dict


KEY = "a-key-of-somebody-in-immich"


def immich(user, may, status=200):
    said = {"/api/users/me": {"id": str(user)}, "/api/api-keys/me": {"permissions": sorted(may)}}
    return httpx.MockTransport(lambda r: httpx.Response(status if r.headers["x-api-key"] == KEY else 401, json=said[r.url.path]))


def test_a_key_is_stored_so_that_the_database_alone_opens_nothing(conn, tmp_path, monkeypatch):
    monkeypatch.delenv("ALMANAC_SECRET", raising=False), monkeypatch.delenv("IMMICH_API_KEYS", raising=False)
    store.migrate(conn)
    me, here = uuid4(), Here(tmp_path, {})
    assert vault.key(conn, here, me) is None and not vault.state(conn, me)["ready"]
    vault.put(conn, here, me, KEY, vault.check("http://immich", KEY, me, immich(me, vault.ALBUMS)))
    assert vault.key(conn, here, me) == KEY and vault.people(conn) == [str(me)] and vault.state(conn, me)["ready"] and not vault.state(conn, me)["stacks"]
    assert KEY.encode() not in bytes(conn.execute("SELECT sealed FROM almanac.immich_key").fetchone()[0]) and KEY not in str(vault.state(conn, me))
    assert (tmp_path / "vault.key").stat().st_mode & 0o777 == 0o600
    (tmp_path / "vault.key").unlink()
    with pytest.raises(RuntimeError, match="Add the key again"):
        vault.key(conn, here, me)
    monkeypatch.setenv("IMMICH_API_KEYS", '{"%s": "from the secrets manager"}' % me)
    assert vault.key(conn, here, me) == "from the secrets manager"
    vault.forget(conn, me)
    assert not vault.state(conn, me)["here"]


@pytest.mark.parametrize("may, whose, key, says", [
    (vault.ALBUMS | {"asset.delete"}, "me", KEY, "without asset.delete"), ({"all"}, "me", KEY, "without all"), (vault.ALBUMS - {"album.update"}, "me", KEY, "also needs: album.update"),
    (vault.ALBUMS, "other", KEY, "somebody else"), (vault.ALBUMS, "me", KEY + "x", "does not know"), (vault.ALBUMS, "me", "short", "does not look like")])
def test_only_a_key_that_fits_is_taken(may, whose, key, says):
    me = uuid4()
    with pytest.raises(ValueError, match=says) as e:
        vault.check("http://immich", key, me, immich(me if whose == "me" else uuid4(), may))
    assert KEY not in str(e.value)
