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

from almanac import people, profile
from almanac.publish import albums
from almanac.jobs import NotReady, Queue
from almanac.moments.describe import CITIES
from almanac.moments.timeline import km
from almanac.source.api import ImmichAPI

NEAR = 5.0, timedelta(hours=2)    # km and time: so close to a photo of somebody on the trip, one was with them
IN_CITY = 1.0, timedelta(hours=1)  # where millions live, being near says less
FEWEST = 5  # fewer are not worth asking for


# Photos that are held back since the yes, or kept private, are not lent any more.
OPEN = "ARRAY(SELECT p FROM unnest(photos) p WHERE NOT EXISTS (SELECT 1 FROM almanac.moment_asset x WHERE x.asset_id = p AND x.left_out IS NOT NULL))"


def adding(conn, settings) -> set[UUID]:
    """Whose photos of a trip count for the others who were on it, without asking each time: those who said yes themselves, and those an admin
    chose who did not say no."""
    said = dict(conn.execute("SELECT owner_id, (profile->>'share_trips')::boolean FROM almanac.user_setting WHERE profile->>'share_trips' IS NOT NULL").fetchall())
    return {UUID(u) for u in settings.auto_add if said.get(UUID(u)) is not False} | {u for u, yes in said.items() if yes}


def refused(conn, owner: UUID) -> bool:
    """Said no themselves. That stands above every yes of an admin."""
    return profile.load(conn, owner).share_trips is False


def refusing(conn, trip: str) -> list[UUID]:
    """Of those whose photos are in this trip, or whose trip it is: who said no to their photos going to others."""
    return [o for o, in conn.execute("SELECT m.owner_id FROM almanac.trip_asset a JOIN almanac.moment_asset x ON x.asset_id = a.asset_id JOIN almanac.moment m ON m.id = x.moment_id WHERE a.trip_id=%s "
                                     "UNION SELECT unnest(members) FROM almanac.trip WHERE id=%s", (trip, trip)).fetchall() if refused(conn, o)]


def rows(conn, settings) -> list[tuple]:
    """(id, name, with whom, whose, photos, album in Immich, whether Immich has shown it) of what is lent now: for ImmichDB, which cannot read our tables."""
    return [(i, t, m, o, set(p), a, s) for i, t, m, o, p, a, s in conn.execute(f"SELECT id, title, members, owner_id, {OPEN}, album_id, seen_at IS NOT NULL FROM almanac.lent WHERE state <> 'back' AND (state <> 'here' OR owner_id = ANY(%s))", (list(adding(conn, settings)),))]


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


def near(pipe, tid: str) -> dict[UUID, list[UUID]]:
    """{somebody else: the photos they took on this trip, or part of one}: from occasions where one of its people was recognised, or close in time
    and place to a photo of theirs."""
    members, first, last = pipe.conn.execute("SELECT members, first_day, last_day FROM almanac.trip WHERE id=%s", (tid,)).fetchone()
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
    users, seen, given = pipe.db.user_names(), set(), people.own_names(pipe)
    names = {users[m].split()[0].casefold() for m in members if users.get(m, "").strip()}
    for o in {o for o, _ in sets}:  # by the names they gave themselves: a name from another library decides nothing about their photos
        seen |= {UUID(a) for a, _, name in pipe.db.named_faces(o, first, {p: n for (x, p), n in given.items() if x == o}) if name.split()[:1] and name.split()[0].casefold() in names}
    for (o, _), ids in sets.items():
        known = {a: close(shots[a]) for a in ids if a in shots and shots[a]["lat"] is not None}
        # Of one occasion all, if most of it was with them: a phone does not write down the place of every photo.
        out[o] += ids if seen & set(ids) or known and 2 * sum(known.values()) >= len(known) else [a for a, yes in known.items() if yes]
    return dict(out)


def offers(pipe, trip: str) -> dict[UUID, list[UUID]]:
    """Of those, what not everybody on the trip can see."""
    tid, members, *_ = _trip(pipe.conn, trip)
    out = near(pipe, tid)
    for o, ids in out.items():
        seen = set(ids).intersection(*(pipe.db.visible_to(m, ids) for m in members)) if ids else set()
        out[o] = [a for a in ids if a not in seen]
    return {o: ids for o, ids in out.items() if len(ids) >= FEWEST}


def shown(pipe, user: UUID, trip: str) -> dict:
    tid, members, _, first, last = _trip(pipe.conn, trip)
    lent = pipe.conn.execute("SELECT id, owner_id, CASE state WHEN 'here' THEN (SELECT count(*) FROM almanac.trip_asset a WHERE a.trip_id=%s AND a.asset_id = ANY(photos)) ELSE cardinality(photos) END, state FROM almanac.lent WHERE state <> 'back' AND (state <> 'here' OR owner_id = ANY(%s)) AND members @> %s AND EXISTS (SELECT 1 FROM almanac.trip_asset a WHERE a.trip_id=%s "
                             "AND a.asset_id = ANY(photos)) ORDER BY at", (tid, list(adding(pipe.conn, pipe.settings)), members, tid)).fetchall()
    does = pipe.conn.execute("SELECT about->'does' ? 'lend', ARRAY(SELECT jsonb_array_elements_text(about->'albums')) FROM almanac.alive WHERE name='worker'").fetchone() or (None, [])
    return {"may": may(pipe, user), "old": not does[0], "offers": [{"owner": str(o), "n": len(ids)} for o, ids in sorted(offers(pipe, trip).items(), key=lambda x: -len(x[1]))],
            "lent": [{"id": str(i), "owner": str(o), "n": n, "made": s == "made", "here": s == "here", "key": str(o) in does[1]} for i, o, n, s in lent]}


def lend(pipe, user: UUID, trip: str, owner: UUID) -> str:
    """The yes: by the owner, or by an admin where the server allows that."""
    if not may(pipe, user, owner):
        raise ValueError("only the person who took them can share these" + (", or an admin of Immich" if pipe.settings.admins_lend else ""))
    if user != owner and refused(pipe.conn, owner):
        raise ValueError("this person said no to that under About you, and only they can change it")
    tid, members, source, first, last = _trip(pipe.conn, trip)
    # Also those that count already because they were there together: from now on in an album in Immich.
    here = {a for a, in pipe.conn.execute("SELECT DISTINCT a.asset_id FROM almanac.trip_asset a JOIN almanac.lent l ON a.asset_id = ANY(l.photos) WHERE a.trip_id=%s AND l.state='here' AND l.owner_id=%s AND l.members=%s", (tid, owner, members))}
    photos = sorted({*offers(pipe, trip).get(owner, ()), *here})
    if not photos:
        raise ValueError("there is nothing more to share")
    name = pipe.trip(tid, viewer=members[0])["title"]
    title = f"{name[:150]}: photos by {pipe.db.user_names()[owner].split()[0]}"
    with pipe.conn.transaction():
        if here:
            pipe.conn.execute("UPDATE almanac.lent SET photos = ARRAY(SELECT unnest(photos) EXCEPT SELECT unnest(%s::uuid[])) WHERE state='here' AND owner_id=%s AND members=%s", (list(here), owner, members))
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
    _out(pipe, i)
    _again(pipe, row[1], None)


def _out(pipe, i: UUID) -> None:
    """Out of every trip whose people cannot see them any more, also one whose album is in Immich: they leave that album too. That they are in an
    album Almanac made for the trip, or in the one that is taken back, is no reason to stay."""
    ours = [a for a, in pipe.conn.execute("SELECT (target->>'album_id')::uuid FROM almanac.change WHERE op='create_album' AND target ? 'album_id' UNION SELECT album_id FROM almanac.lent WHERE id=%s AND album_id IS NOT NULL", (i,))]
    for tid, members, status in pipe.conn.execute("SELECT DISTINCT t.id, t.members, t.status FROM almanac.trip t JOIN almanac.trip_asset a ON a.trip_id = t.id JOIN almanac.lent l ON a.asset_id = ANY(l.photos) WHERE l.id=%s", (i,)).fetchall():
        gone = pipe.conn.execute("DELETE FROM almanac.trip_asset WHERE trip_id=%s AND asset_id = ANY(%s) AND asset_id IN (SELECT unnest(photos) FROM almanac.lent WHERE id=%s)", (tid, pipe.unseen(tid, members, ours), i)).rowcount
        if gone and status == "published":
            Queue(pipe.conn).enqueue("publish", f"{tid}:back:{i}", {"trip": tid, "update": True}, again=True)


def auto(pipe, group) -> bool:
    """What the others took on these people's trips counts for them, of those whose photos are added by themselves. Not what was taken back once. Whether something new came in, so that the trips are to be sorted once more."""
    whose = adding(pipe.conn, pipe.settings) if group.source != "album" else set()
    if not whose:
        return False
    members, new = sorted(group.members), defaultdict(set)
    refused = {a for a, in pipe.conn.execute("SELECT unnest(photos) FROM almanac.lent WHERE state='back' AND members && %s", (members,))}
    for tid, in pipe.conn.execute("SELECT id FROM almanac.trip WHERE parent IS NULL AND source=%s AND members=%s AND status <> 'refused'", (group.source, members)).fetchall():
        for o, ids in offers(pipe, tid).items():
            if o in whose:
                new[o] |= set(ids) - refused
    for o, ids in new.items():
        if not ids:
            continue
        row = pipe.conn.execute("SELECT id, photos FROM almanac.lent WHERE state='here' AND owner_id=%s AND members=%s", (o, members)).fetchone()
        if row:
            pipe.conn.execute("UPDATE almanac.lent SET photos=%s, at=now() WHERE id=%s", (sorted(ids | set(row[1])), row[0]))
        else:
            pipe.conn.execute("INSERT INTO almanac.lent (owner_id, members, title, photos, state, asked_by) VALUES (%s,%s,'On a trip together',%s,'here',%s)", (o, members, sorted(ids), o))
    return any(new.values())


def follow(pipe, trip: str) -> None:
    """An album that is in Immich already takes in new photos of those whose photos are added by themselves. The others wait for a person."""
    row = pipe.conn.execute("SELECT members FROM almanac.trip WHERE id=%s AND status='published'", (trip,)).fetchone()
    if row and albums.behind(pipe.conn, trip) and not pipe.unseen(trip, row[0]):
        pipe.conn.execute("UPDATE almanac.trip SET checked_at=now() WHERE id=%s", (trip,))
        n = pipe.conn.execute("SELECT count(*) FROM almanac.job WHERE kind='publish' AND payload->>'trip'=%s", (trip,)).fetchone()[0]
        Queue(pipe.conn).enqueue("publish", f"{trip}:{n}", {"trip": trip, "update": True})


def withdraw(pipe, user: UUID, no: bool = True) -> None:
    """At once, in every trip of others. no: this person's own no, which also ends the albums somebody else said yes to for them."""
    for i, in pipe.conn.execute("SELECT id FROM almanac.lent WHERE state IN ('asked','made') AND owner_id=%s AND asked_by <> owner_id", (user,)).fetchall() if no else ():
        back(pipe, user, i)
    for i, in pipe.conn.execute("UPDATE almanac.lent SET state='back' WHERE state='here' AND owner_id=%s RETURNING id", (user,)).fetchall():
        _out(pipe, i)
        pipe.conn.execute("DELETE FROM almanac.lent WHERE id=%s", (i,))  # no word about these photos, only about all: they may say yes again


def _again(pipe, members, source) -> None:
    """Sort the trips of these people again. Free."""
    for g in pipe.groups():
        if set(g.members) == set(members) and (g.source == source or source is None and g.source != "album"):
            pipe.build_trips(g)


# --- the worker's part -------------------------------------------------------------------------------------------

def do(conn, settings, key, i: UUID) -> None:
    owner, members, title, photos, state, album, open_, asked_by = conn.execute("SELECT owner_id, members, title, photos::text[], state, album_id::text, "
                                                                 f"{OPEN}::text[], asked_by FROM almanac.lent WHERE id=%s", (i,)).fetchone()
    if state == "here" or state == "back" and not album:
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
        if there <= set(photos):
            api.delete_album(album)
        else:  # somebody has added to it since: it is theirs now, but these photos go
            api.remove_assets(album, sorted(there & set(photos)))
        conn.execute("UPDATE almanac.lent SET album_id=NULL WHERE id=%s", (i,))
        return
    if asked_by != owner and refused(conn, owner):  # they said no since
        return
    photos = open_  # without what was held back since
    if not photos:
        return
    # Cut off halfway, the album may be there already.
    for a in [] if album else api.my_albums():
        if a["albumName"] == title and api.album_assets(a["id"]) <= set(photos):
            album = a["id"]
    album = album or api.create_album(title, "", [str(m) for m in members])
    conn.execute("UPDATE almanac.lent SET album_id=%s WHERE id=%s", (album, i))
    api.add_assets(album, photos)
    conn.execute("UPDATE almanac.lent SET state='made' WHERE id=%s AND state='asked'", (i,))
