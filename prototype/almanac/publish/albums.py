"""Makes approved trip albums through Immich's own API, with one member's key, and can take them back.

The key's owner owns the album and the other members join as editors. Immich checks every photo again: it adds only
what the key's owner may share. Every album is in the ledger before it is made.
"""
from __future__ import annotations

from uuid import UUID

import httpx
import psycopg
from psycopg.types.json import Jsonb

from almanac import instance
from almanac.ledger import Change, Ledger
from almanac.source.api import ImmichAPI
from almanac.source.db import SUPPORTED_VERSIONS, UnsupportedImmichVersion


class Changed(RuntimeError):
    """A person has worked on the album since, so it is theirs now."""


PART, LINK = "Part of ", "More in Almanac: "  # what is added below the text of an album


def own_words(text: str) -> str:
    """The text of an album without what was added below it."""
    parts = text.strip().split("\n\n")
    while parts and (parts[-1].startswith(LINK) or parts[-1].startswith(PART + "“")):
        parts.pop()
    return "\n\n".join(parts).strip()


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
                and {u for u, role in now["users"]} >= set(after["members"]) and api.album_assets(a) <= set(target["asset_ids"]) | set(ids):
            return change, a
    return change, None


def wanted(conn, trip: str) -> tuple[str, str, list[str]]:
    """(name, text, photos) of the album as a person has it on the page now."""
    title, text = conn.execute("SELECT title, description FROM almanac.trip WHERE id=%s", (trip,)).fetchone()
    # Immich has no albums within albums: the album of a part says which journey it belongs to.
    whole = conn.execute("SELECT p.title FROM almanac.trip t JOIN almanac.trip p ON p.id = t.parent AND p.status IN ('approved','published') AND p.title IS NOT NULL WHERE t.id=%s", (trip,)).fetchone()
    if whole:
        text = f"{(text or '').strip()}\n\n{PART}“{whole[0]}”.".strip()
    now = instance.said(conn)
    if now.get("link_albums") and now.get("address"):
        text = f"{(text or '').strip()}\n\n{LINK}{now['address']}/trips?id={trip}".strip()
    return title, text or "", [str(a) for a, in conn.execute("SELECT asset_id FROM almanac.trip_asset WHERE trip_id=%s AND short AND (chosen IS NOT NULL OR value IS NULL) ORDER BY position", (trip,))]


def _made(conn, trip: str):
    """(change id, whose album, target, words) of the album that was made for a trip, if it still stands."""
    return conn.execute("SELECT id, owner_id, target, after FROM almanac.change WHERE op='create_album' AND status='applied' AND target->>'trip'=%s ORDER BY id DESC LIMIT 1", (trip,)).fetchone()


def behind(conn, trip: str) -> bool:
    """Whether the album in Immich differs from what a person has chosen here since."""
    row = _made(conn, trip)
    if not row:
        return False
    title, text, ids = wanted(conn, trip)
    late = {str(a) for a, in conn.execute("SELECT asset_id FROM almanac.late_photo WHERE trip_id=%s AND how <> 'mine' AND guest IS NULL", (trip,))}  # these are in it already
    return (title, text) != (row[3]["title"], row[3]["description"] or "") or set(ids) - late != set(row[2].get("wanted", row[2]["asset_ids"])) - late


def uninvited(conn, trip: str) -> tuple[list[str], list[str]] | None:
    """(who gets this album and was never asked in, whom somebody has taken off again since), or None if there is nobody. Each is asked in once:
    whoever leaves the album, or is taken out of it in Immich, is not put back."""
    row = _made(conn, trip)
    if not row:
        return None
    asked = {*row[2].get("asked_in", []), *(u for u, _ in row[2]["made"]["users"])}
    new = [str(u) for u, in conn.execute("SELECT unnest(readers) FROM almanac.trip WHERE id=%s", (trip,)) if str(u) not in asked]
    out = [str(u) for u, in conn.execute("SELECT user_id FROM almanac.trip_reader WHERE trip_id=%s AND NOT yes AND user_id::text = ANY(%s) ORDER BY 1", (trip, row[2].get("asked_in", [])))]
    return (new, out) if new or out else None


def invite(conn: psycopg.Connection, api: ImmichAPI, trip: str) -> bool:
    """Ask those into the album, as editors like the others. Nothing else about it changes."""
    if not (due := uninvited(conn, trip)):
        return False
    (new, out), (change, owner, target, _) = due, _made(conn, trip)
    if UUID(api.me()) != owner:
        raise PermissionError("only the album's owner can change it")
    if (before := _look(api, target["album_id"])) is None:
        raise Changed("the album is no longer in Immich")
    inside = {u for u, _ in before["users"]}
    if add := [u for u in new if u not in inside]:
        api.add_users(target["album_id"], add)
    for u in out:
        if u in inside and u != str(owner):
            api.remove_user(target["album_id"], u)
    made = {**target["made"], "users": _look(api, target["album_id"])["users"]} if before["users"] == target["made"]["users"] else target["made"]
    conn.execute("UPDATE almanac.change SET target=%s WHERE id=%s", (Jsonb({**target, "made": made, "asked_in": sorted({*target.get("asked_in", []), *new} - set(out))}), change))
    return True


def _guests(conn, api, trip: str, album: str, missing: dict[str, str], guest) -> dict[str, str]:
    """Immich lets nobody add photos of a third person, though they were shared. So their owner is asked into the album, and adds them with
    their own key. guest: somebody's API by their id, or None. Returns what is still missing."""
    whose: dict[str, list[str]] = {}
    for a, o in conn.execute("SELECT DISTINCT asset_id::text, facts->>'owner' FROM almanac.trip_asset WHERE trip_id=%s AND asset_id = ANY(%s::uuid[]) AND facts->>'owner' IS NOT NULL", (trip, list(missing))) if guest and missing else ():
        whose.setdefault(o, []).append(a)
    if not whose:
        return missing
    inside, left = {u["user"]["id"] for u in api.album(album)["albumUsers"]}, dict(missing)
    for o, ids in whose.items():
        if (theirs := guest(UUID(o))) is None:
            continue
        if o not in inside:
            api.add_users(album, [o])
        still = theirs.add_assets(album, ids)
        left = {a: w for a, w in left.items() if a not in ids or a in still}
    return left


def update(conn: psycopg.Connection, api: ImmichAPI, trip: str, guest=None) -> bool:
    """Bring an album that was made before to what was chosen here since. What people did in Immich stays: photos they added are not taken
    out, photos they took out do not come back, and a name or text they changed is theirs. Cut off halfway, it can be run again."""
    row = _made(conn, trip)
    if not row:
        return False
    change, owner, target, words = row
    if UUID(api.me()) != owner:
        raise PermissionError("only the album's owner can change it")
    album, (title, text, ids) = target["album_id"], wanted(conn, trip)
    before = _look(api, album)
    if before is None:
        raise Changed("the album is no longer in Immich")
    if not ids:
        return False
    there, half, made = api.album_assets(album), set(target.get("adding", [])), target["made"]
    ours = (set(target["asset_ids"]) - set(target.get("not_added", []))) | half & there
    add = [a for a in ids if a not in there and (a not in target["asset_ids"] or a in target.get("not_added", []))]
    drop = sorted((ours & there) - set(ids))
    say = {k: v for k, v, old in (("title", title, words["title"]), ("description", text, words["description"] or "")) if v != old and before[k] in (made[k], v)}
    conn.execute("UPDATE almanac.change SET target=%s WHERE id=%s", (Jsonb({**target, "adding": sorted(half | set(add))}), change))
    if say:
        api.update_album(album, **say)
    missing = _guests(conn, api, trip, album, api.add_assets(album, add), guest) if add else {}
    if drop:
        api.remove_assets(album, drop)
    now = _look(api, album)
    # What a person changed stays different from what we remember, so that taking the album back still stops at it.
    made = {k: now[k] if before[k] == made.get(k) or k in say else made.get(k) for k in now}
    kept = [a for a in {**dict.fromkeys(target["asset_ids"]), **dict.fromkeys(target.get("adding", [])), **dict.fromkeys(add)} if a not in drop and (a in ids or a in there)]
    target = {k: v for k, v in target.items() if k != "adding"} | {"asset_ids": kept, "wanted": ids, "made": made,
                                                                    "not_added": {**{a: w for a, w in dict(target.get("not_added") or {}).items() if a in kept and a not in add}, **missing}}
    conn.execute("UPDATE almanac.change SET target=%s, after=%s WHERE id=%s", (Jsonb(target), Jsonb({**words, "title": title, "description": text}), change))
    invite(conn, api, trip)
    return True


def make(conn: psycopg.Connection, api: ImmichAPI, trip: str, guest=None) -> str | None:
    """Create the album of an approved trip. Returns its id, or None if the trip is no longer approved.

    A trip cannot be reopened while its job runs (Pipeline.decide), so nothing changes underneath."""
    if (version := api.version()) not in SUPPORTED_VERSIONS:
        raise UnsupportedImmichVersion(f"Immich {version} has not been tested")
    owner, ledger = UUID(api.me()), Ledger(conn)
    row = conn.execute("SELECT title, description, members, approved_by, readers FROM almanac.trip WHERE id=%s AND status='approved'", (trip,)).fetchone()
    if not row:
        return None
    title, text, members, by, readers = row
    members = sorted({*members, *([by] if by else [])})  # a partner who asked for the album of a trip they were not on
    if by and owner != by:
        raise PermissionError("this key is not of the person who asked for the album")
    if owner not in members:
        raise PermissionError("this key belongs to somebody who is not part of the trip")
    title, text, ids = wanted(conn, trip)
    if not ids:
        return None
    members = sorted({*members, *readers})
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
    target = {"trip": trip, "asset_ids": ids, "asked_in": sorted(map(str, readers))}
    if not change:
        change = ledger.record(ledger.start_run("albums", dry_run=False), Change("create_album", owner, target, after=after))
    if not album:
        album = api.create_album(title, text, [str(m) for m in members if m != owner])
    target["album_id"] = album
    conn.execute("UPDATE almanac.change SET target=%s WHERE id=%s", (Jsonb(target), change))
    front = conn.execute("SELECT a::text FROM almanac.trip t, unnest(t.cover) WITH ORDINALITY c(a, n) WHERE t.id=%s AND a = ANY(%s::uuid[]) ORDER BY n LIMIT 1", (trip, ids)).fetchone()
    missing = api.add_assets(album, [*front, *(a for a in ids if a not in front)] if front else ids)  # Immich shows an album by the first photo it is given
    missing = _guests(conn, api, trip, album, missing, guest)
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
        # Links that were made for guests here are no change by somebody else. They go with the album.
        ours = {"link"} if conn.execute("SELECT 1 FROM almanac.guest_link WHERE trip_id=%s AND link_id IS NOT NULL", (trip,)).fetchone() else set()
        if any(now[k] != target["made"].get(k) for k in now.keys() - ours) or api.album_assets(target["album_id"]) != set(target["asset_ids"]) - set(target["not_added"]):
            raise Changed("the album was changed after it was made: delete it in Immich if you still want to")
        api.delete_album(target["album_id"])
    with conn.transaction():
        conn.execute("UPDATE almanac.change SET status='undone' WHERE id=%s", (change,))
        conn.execute("UPDATE almanac.trip SET status='proposed', approved_by=NULL, live=false, updated_at=now() WHERE id=%s", (trip,))
        conn.execute("UPDATE almanac.guest_link SET state='ended' WHERE trip_id=%s", (trip,))
    return True
