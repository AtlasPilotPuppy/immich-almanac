"""Who gets the album of a trip besides the people whose trip it is: everybody with an account here who was there too, or only whom somebody on
the trip names. `gets` in the settings says which; a word on the trip's page stands above it. Guests without an account: almanac.guests."""
from __future__ import annotations

from collections import Counter, defaultdict
from uuid import UUID

from almanac import lend, people
from almanac.jobs import Queue
from almanac.publish import albums

SEEN = 3  # photos. On fewer, somebody may be a face on a screen, or taken for another


def accounts(pipe) -> dict[str, UUID]:
    """{first name: account}, where only one account has it."""
    users = {u: people._first(n) for u, n in pipe.db.user_names().items() if n.strip()}
    many = Counter(users.values())
    return {n: u for u, n in users.items() if many[n] == 1}


def seen(pipe, trip: str) -> tuple[dict[UUID, int], list[dict]]:
    """({account: photos}, [somebody without an account]) of who was there and is not one of the trip's people: recognised in photos of the trip,
    or their own photos were taken at the same time and place. An account counts only by a name that the owner of the photo gave: a name from
    another library must not open an album. For guests, whom a person picks by hand, every name is a help."""
    members, first = pipe.conn.execute("SELECT members, first_day FROM almanac.trip WHERE id=%s", (trip,)).fetchone()
    first = min(first, pipe.settings.date_floor)  # the same for all trips, so that the names are read once for all of them
    ids, known, users = defaultdict(set), accounts(pipe), pipe.db.user_names()
    for a, o in pipe.conn.execute("SELECT a.asset_id::text, m.owner_id FROM almanac.trip_moment x JOIN almanac.moment m ON m.id = x.moment_id JOIN almanac.moment_asset a ON a.moment_id = m.id WHERE x.trip_id=%s AND a.left_out IS NULL", (trip,)):
        ids[o].add(a)
    given, there, others, faces = people.own_names(pipe), defaultdict(set), defaultdict(set), {}
    for o, photos in ids.items():
        for a, _, name in people.own_faces(pipe, o, first):
            if a in photos and (u := known.get(people._first(name))) and u not in members:
                there[u].add(a)
        for a, p, name in pipe.db.named_faces(o, first):
            if a in photos and people._first(name) not in known:
                others[name.strip()].add(a)
                faces.setdefault(name.strip(), []).append((o, p))
    out = {u: len(x) for u, x in there.items() if len(x) >= SEEN}
    for o, near in lend.near(pipe, trip).items():
        if o not in members and o in users and len(near) >= lend.FEWEST:
            out[o] = max(out.get(o, 0), len(near))
    mine = {k for k, n in pipe.db.person_names([UUID(p) for f in faces.values() for _, p in f]).items() if n.strip()} | set(given)
    for f in faces.values():  # an address is kept with the face that was given this name, not with one that only looks like it
        f.sort(key=lambda x: (x[0], UUID(x[1])) not in mine)
    return out, [{"name": n, "photos": len(x), "owner": str(faces[n][0][0]), "person": faces[n][0][1]} for n, x in sorted(others.items(), key=lambda x: -len(x[1])) if len(x) >= SEEN]


def against(pipe, trip: str) -> list[UUID]:
    """Those whose photos are in it and who said no to their photos going to others."""
    return lend.refusing(pipe.conn, trip)


def words(conn, trip: str) -> dict[UUID, bool]:
    return dict(conn.execute("SELECT user_id, yes FROM almanac.trip_reader WHERE trip_id=%s", (trip,)).fetchall())


def work_out(pipe, trip: str, there=None) -> list[UUID]:
    """Who gets it now. Written down for the worker, which cannot see Immich's tables."""
    said, members = words(pipe.conn, trip), pipe.conn.execute("SELECT members FROM almanac.trip WHERE id=%s", (trip,)).fetchone()[0]
    who = {u for u, yes in said.items() if yes}
    if pipe.settings.gets == "there":
        who |= set(seen(pipe, trip)[0] if there is None else there)
    who = sorted(set() if who and against(pipe, trip) else (who - {u for u, yes in said.items() if not yes} - set(members)) & set(pipe.db.user_names()))
    pipe.conn.execute("UPDATE almanac.trip SET readers=%s WHERE id=%s AND readers <> %s", (who, trip, who))
    return who


def follow(pipe, trip: str) -> bool:
    """An album that is in Immich already: ask in who gets it since. Only that, nothing else about the album changes."""
    if pipe.conn.execute("SELECT 1 FROM almanac.trip WHERE id=%s AND status='published'", (trip,)).fetchone() is None:
        return False
    work_out(pipe, trip)
    if not albums.uninvited(pipe.conn, trip):
        return False
    Queue(pipe.conn).enqueue("publish", f"{trip}:readers", {"trip": trip, "readers": True}, again=True)
    return True


def all_follow(pipe) -> int:
    with pipe.db.once():
        return sum(follow(pipe, t) for t, in pipe.conn.execute("SELECT id FROM almanac.trip WHERE status='published' AND source <> 'album' ORDER BY id").fetchall())


def choose(pipe, user: UUID, trip: str, who: UUID, yes: bool) -> None:
    if who not in pipe.db.user_names():
        raise ValueError("somebody with an account here")
    if yes and (no := against(pipe, trip)):
        raise ValueError(f"{' and '.join(pipe.db.user_names().get(o, 'somebody') for o in no)} said no to sharing their photos of trips, and has photos in this one")
    pipe.conn.execute("INSERT INTO almanac.trip_reader (trip_id, user_id, yes, said_by) VALUES (%s,%s,%s,%s) ON CONFLICT (trip_id, user_id) DO UPDATE SET yes=excluded.yes, said_by=excluded.said_by, at=now()", (trip, who, yes, user))
    if not follow(pipe, trip):
        work_out(pipe, trip)
