"""Photos of somebody who was on the trip with others but shared none, or not all, of what they took there.

The page says how many there are. Either their owner makes a shared album, or, on a server that wants it (`admins_lend`), an admin says yes for
them, and Almanac makes that album in Immich with the owner's own key. From then on these photos are like any others in a shared album: all
rules about who may see what stay as they are. What the privacy filter holds back is never among them, and every yes can be taken back."""
from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
from uuid import UUID

import httpx
import numpy as np

from almanac.jobs import NotReady, Queue
from almanac.moments.describe import CITIES
from almanac.moments.timeline import km
from almanac.source.api import ImmichAPI

NEAR = 5.0, timedelta(hours=2)    # km and time: so close to a photo of somebody on the trip, one was with them
IN_CITY = 1.0, timedelta(hours=1)  # where millions live, being near says less
FEWEST = 5  # fewer are not worth asking for


def rows(conn) -> list[tuple]:
    """(id, name, with whom, whose, photos, album in Immich, whether Immich has shown it) of what is lent now: for ImmichDB, which cannot read our tables."""
    return [(i, t, m, o, set(p), a, s) for i, t, m, o, p, a, s in conn.execute("SELECT id, title, members, owner_id, photos, album_id, seen_at IS NOT NULL FROM almanac.lent WHERE state <> 'back'")]


def settle(conn, here: list[UUID], gone: list[UUID]) -> None:
    """Immich shows the album of these now; and no longer that of those: somebody deleted it there, which takes the yes back."""
    if here:
        conn.execute("UPDATE almanac.lent SET seen_at=now() WHERE id = ANY(%s) AND seen_at IS NULL", (here,))
    if gone:
        conn.execute("UPDATE almanac.lent SET state='back', album_id=NULL WHERE id = ANY(%s) AND state <> 'back'", (gone,))


def may(pipe, user: UUID, owner: UUID | None = None) -> bool:
    """The owner themselves; for others only an admin of Immich, and only where the server allows that."""
    return user == owner or pipe.settings.admins_lend and pipe.db.is_admin(user)


def _trip(conn, trip: str):
    row = conn.execute("SELECT t.id, t.members, t.source, t.first_day, t.last_day FROM almanac.trip t WHERE t.id = COALESCE((SELECT parent FROM almanac.trip WHERE id=%s), %s) AND t.source <> 'album'", (trip, trip)).fetchone()
    if not row:
        raise ValueError("not a trip of yours")
    return row


def offers(pipe, trip: str) -> dict[UUID, list[UUID]]:
    """{somebody else: their photos from this trip that not everybody on it can see}: from occasions where one of them was recognised, or close in
    time and place to a photo of theirs."""
    tid, members, _, first, last = _trip(pipe.conn, trip)
    mine = pipe.db.shots([a for a, in pipe.conn.execute("SELECT a.asset_id FROM almanac.moment_asset a JOIN almanac.moment m ON m.id = a.moment_id JOIN almanac.trip_moment x ON x.moment_id = m.id "
                                                        "WHERE x.trip_id=%s AND m.owner_id = ANY(%s)", (tid, members))])
    placed = [x for x in mine.values() if x["lat"] is not None]
    if not placed:
        return {}
    at, when = np.array([(x["lat"], x["lon"]) for x in placed], float), np.array([x["utc"].timestamp() for x in placed])
    sets = defaultdict(list)
    for o, m, a in pipe.conn.execute("SELECT m.owner_id, m.id, a.asset_id FROM almanac.moment m JOIN almanac.moment_asset a ON a.moment_id = m.id WHERE m.owner_id <> ALL(%s) "
                                     "AND m.starts_at >= %s AND m.starts_at < %s::date + 1 AND a.left_out IS NULL AND NOT a.print ORDER BY m.starts_at, a.position", (members, first, last)):
        sets[o, m].append(a)
    shots, out = pipe.db.shots([a for ids in sets.values() for a in ids]), defaultdict(list)

    def close(x) -> bool:
        far, long = IN_CITY if x["state"] in CITIES else NEAR
        k = np.abs(when - x["utc"].timestamp()) <= long.total_seconds()
        return bool(k.any()) and float(km(np.array((x["lat"], x["lon"]), float), at[k]).min()) <= far
    users, seen = pipe.db.user_names(), set()
    names = {users[m].split()[0].casefold() for m in members if users.get(m, "").strip()}
    for o in {o for o, _ in sets}:
        seen |= {UUID(a) for a, _, name in pipe.db.named_faces(o, first) if name.split()[:1] and name.split()[0].casefold() in names}
    for (o, _), ids in sets.items():
        known = {a: close(shots[a]) for a in ids if a in shots and shots[a]["lat"] is not None}
        # Of one occasion all, if most of it was with them: a phone does not write down the place of every photo.
        out[o] += ids if seen & set(ids) or known and 2 * sum(known.values()) >= len(known) else [a for a, yes in known.items() if yes]
    for o, ids in out.items():
        seen = set(ids).intersection(*(pipe.db.visible_to(m, ids) for m in members)) if ids else set()
        out[o] = [a for a in ids if a not in seen]
    return {o: ids for o, ids in out.items() if len(ids) >= FEWEST}


def shown(pipe, user: UUID, trip: str) -> dict:
    tid, members, _, first, last = _trip(pipe.conn, trip)
    lent = pipe.conn.execute("SELECT id, owner_id, cardinality(photos), state FROM almanac.lent WHERE state <> 'back' AND members @> %s AND EXISTS (SELECT 1 FROM almanac.trip_asset a WHERE a.trip_id=%s "
                             "AND a.asset_id = ANY(photos)) ORDER BY at", (members, tid)).fetchall()
    return {"may": may(pipe, user), "offers": [{"owner": str(o), "n": len(ids)} for o, ids in sorted(offers(pipe, trip).items(), key=lambda x: -len(x[1]))],
            "lent": [{"id": str(i), "owner": str(o), "n": n, "made": s == "made"} for i, o, n, s in lent]}


def lend(pipe, user: UUID, trip: str, owner: UUID) -> str:
    """The yes: by the owner, or by an admin where the server allows that."""
    if not may(pipe, user, owner):
        raise ValueError("only the person who took them can share these" + (", or an admin of Immich" if pipe.settings.admins_lend else ""))
    tid, members, source, first, last = _trip(pipe.conn, trip)
    photos = offers(pipe, trip).get(owner)
    if not photos:
        raise ValueError("there is nothing more to share")
    name = pipe.trip(tid, viewer=members[0])["title"]
    title = f"{name[:150]}: photos by {pipe.db.user_names()[owner].split()[0]}"
    with pipe.conn.transaction():
        i = pipe.conn.execute("INSERT INTO almanac.lent (owner_id, members, title, photos, asked_by) VALUES (%s,%s,%s,%s,%s) RETURNING id", (owner, members, title, photos, user)).fetchone()[0]
        Queue(pipe.conn).enqueue("lend", str(i), {"lent": str(i)}, again=True)
    _again(pipe, members, source)
    return str(i)


def back(pipe, user: UUID, i: UUID) -> None:
    row = pipe.conn.execute("SELECT owner_id, members, asked_by FROM almanac.lent WHERE id=%s AND state <> 'back'", (i,)).fetchone()
    if not row or user not in (row[0], row[2], *row[1]):
        raise ValueError("not yours to take back")
    with pipe.conn.transaction():
        pipe.conn.execute("UPDATE almanac.lent SET state='back' WHERE id=%s", (i,))
        Queue(pipe.conn).enqueue("lend", str(i), {"lent": str(i)}, again=True)
    _again(pipe, row[1], None)


def _again(pipe, members, source) -> None:
    """Sort the trips of these people again. Free."""
    for g in pipe.groups():
        if set(g.members) == set(members) and (g.source == source or source is None and g.source != "album"):
            pipe.build_trips(g)


# --- the worker's part -------------------------------------------------------------------------------------------

def do(conn, settings, key, i: UUID) -> None:
    owner, members, title, photos, state, album = conn.execute("SELECT owner_id, members, title, photos::text[], state, album_id::text FROM almanac.lent WHERE id=%s", (i,)).fetchone()
    if state == "back" and not album:
        return
    if key is None:
        raise NotReady("there is no Immich key of the person who took these photos")
    api = ImmichAPI(settings.immich_url, key)
    if UUID(api.me()) != owner:
        raise PermissionError("this key belongs to somebody else")
    if state == "back":
        try:
            there = api.album_assets(album)
        except httpx.HTTPStatusError as e:
            if e.response.status_code not in (400, 404):
                raise
            return
        if there <= set(photos):  # else somebody has added to it since: it is theirs now
            api.delete_album(album)
        conn.execute("UPDATE almanac.lent SET album_id=NULL WHERE id=%s", (i,))
        return
    # Cut off halfway, the album may be there already.
    for a in [] if album else api.my_albums():
        if a["albumName"] == title and api.album_assets(a["id"]) <= set(photos):
            album = a["id"]
    album = album or api.create_album(title, "", [str(m) for m in members])
    conn.execute("UPDATE almanac.lent SET album_id=%s WHERE id=%s", (album, i))
    api.add_assets(album, photos)
    conn.execute("UPDATE almanac.lent SET state='made' WHERE id=%s AND state='asked'", (i,))
