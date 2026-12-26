"""Makes approved trip albums through Immich's own API, with one member's key, and can take them back.

The key's owner owns the album and the other members join as editors. Immich checks every photo again: it adds only
what the key's owner may share. Every album is in the ledger before it is made.
"""
from __future__ import annotations

from uuid import UUID

import httpx
import psycopg
from psycopg.types.json import Jsonb

from almanac.ledger import Change, Ledger
from almanac.source.api import ImmichAPI
from almanac.source.db import SUPPORTED_VERSIONS, UnsupportedImmichVersion


class Changed(RuntimeError):
    """A person has worked on the album since, so it is theirs now."""


def _look(api: ImmichAPI, album: str) -> dict | None:
    """What a person could have changed about an album, or None if it is gone."""
    try:
        a = api.album(album)
    except httpx.HTTPStatusError as e:
        if e.response.status_code in (400, 404):  # Immich answers 400 for an album that does not exist
            return None
        raise
    return {"title": a["albumName"], "description": a.get("description") or "", "cover": a.get("albumThumbnailAssetId"),
            "link": bool(a.get("hasSharedLink")), "order": a.get("order"),
            "users": sorted([u["user"]["id"], u["role"]] for u in a["albumUsers"]), "said": api.reactions(album)}


def _half_made(conn, api, trip, ids):
    """(change id, album or None) left by a run that was cut off. Only an album that is exactly ours counts: a person may
    have made one with the same name meanwhile."""
    row = conn.execute("SELECT id, owner_id, target, after FROM almanac.change WHERE op='create_album' AND status='planned' "
                       "AND target->>'trip'=%s ORDER BY id DESC LIMIT 1", (trip,)).fetchone()
    if not row:
        return None, None
    change, _, target, after = row
    known = {r[0] for r in conn.execute("SELECT target->>'album_id' FROM almanac.change WHERE target ? 'album_id' AND id <> %s", (change,))}
    for a in [target["album_id"]] if "album_id" in target else [a["id"] for a in api.my_albums() if a["albumName"] == after["title"]]:
        now = _look(api, a) if a not in known else None
        if now and now["title"] == after["title"] and now["description"] == (after["description"] or "") and not now["link"] \
                and {u for u, role in now["users"]} == set(after["members"]) and api.album_assets(a) <= set(target["asset_ids"]) | set(ids):
            return change, a
    return change, None


def make(conn: psycopg.Connection, api: ImmichAPI, trip: str) -> str | None:
    """Create the album of an approved trip. Returns its id, or None if the trip is no longer approved.

    A trip cannot be reopened while its job runs (Pipeline.decide), so nothing changes underneath."""
    if (version := api.version()) not in SUPPORTED_VERSIONS:
        raise UnsupportedImmichVersion(f"Immich {version} has not been tested")
    owner, ledger = UUID(api.me()), Ledger(conn)
    row = conn.execute("SELECT title, description, members, approved_by FROM almanac.trip WHERE id=%s AND status='approved'", (trip,)).fetchone()
    if not row:
        return None
    title, text, members, by = row
    members = sorted({*members, *([by] if by else [])})  # a partner who asked for the album of a trip they were not on
    if by and owner != by:
        raise PermissionError("this key is not of the person who asked for the album")
    if owner not in members:
        raise PermissionError("this key belongs to somebody who is not part of the trip")
    ids = [str(r[0]) for r in conn.execute("SELECT asset_id FROM almanac.trip_asset WHERE trip_id=%s AND (chosen IS NOT NULL OR value IS NULL) "
                                           "ORDER BY position", (trip,))]
    if not ids:
        return None
    after = {"title": title, "description": text, "members": sorted(map(str, members))}
    change, album = _half_made(conn, api, trip, ids)
    if change:
        old, had = conn.execute("SELECT after, target->'asset_ids' FROM almanac.change WHERE id=%s", (change,)).fetchone()
        if album and (old != after or not set(had) <= set(ids)):  # the person changed the words or photos since
            api.delete_album(album)
            album = None
        if not album:
            conn.execute("UPDATE almanac.change SET status='failed' WHERE id=%s", (change,))
            change = None
    target = {"trip": trip, "asset_ids": ids}
    if not change:
        change = ledger.record(ledger.start_run("albums", dry_run=False), Change("create_album", owner, target, after=after))
    if not album:
        album = api.create_album(title, text, [str(m) for m in members if m != owner])
    target["album_id"] = album
    conn.execute("UPDATE almanac.change SET target=%s WHERE id=%s", (Jsonb(target), change))
    missing = api.add_assets(album, ids)
    with conn.transaction():
        ledger.applied(change, {**target, "not_added": missing, "made": _look(api, album)})
        conn.execute("UPDATE almanac.trip SET status='published', updated_at=now() WHERE id=%s", (trip,))
    return album


def take_back(conn: psycopg.Connection, api: ImmichAPI, trip: str) -> bool:
    """Delete an album Almanac made, unless somebody has changed it since. Photos are never deleted."""
    row = conn.execute("SELECT id, target, owner_id FROM almanac.change WHERE op='create_album' AND status='applied' "
                       "AND target->>'trip'=%s ORDER BY id DESC LIMIT 1", (trip,)).fetchone()
    if not row:
        return False
    change, target, owner = row
    if UUID(api.me()) != owner:
        raise PermissionError("only the album's owner can take it back")
    now = _look(api, target["album_id"])
    if now:
        if now != target["made"] or api.album_assets(target["album_id"]) != set(target["asset_ids"]) - set(target["not_added"]):
            raise Changed("the album was changed after it was made: delete it in Immich if you still want to")
        api.delete_album(target["album_id"])
    with conn.transaction():
        conn.execute("UPDATE almanac.change SET status='undone' WHERE id=%s", (change,))
        conn.execute("UPDATE almanac.trip SET status='proposed', approved_by=NULL, updated_at=now() WHERE id=%s", (trip,))
    return True
