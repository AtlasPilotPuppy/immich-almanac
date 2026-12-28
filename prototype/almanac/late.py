"""Photos that others add to an album after Almanac made it. They come in with the next look: checked, stacked, scored and picked like all
others, by the best frame only. The texts stay as they are, until somebody on the trip wants these photos in them too.

What a guest adds through a link lies in the library of the album's owner, and Immich does not note where it came from. It gives itself away:
Immich puts it into the album in the moment it arrives, while a person's own photo is there first and added later. It says nothing about where
the owner was, and its occasions are kept apart from the owner's. A wrong guess does little, and the owner can put it right."""
from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
from uuid import UUID

AT_ONCE = timedelta(seconds=1)  # between arriving and being in the album. Measured: 0.01 s through a link


def _inboxes(pipe) -> int:
    """What came through a guest's own link into the album where it waits. Here it is known who sent it. The owner's photos may lie there too, if
    they put them in themselves."""
    c, n = pipe.conn, 0
    of = {i: (link, trip) for i, link, trip in c.execute("SELECT g.inbox_id, g.id, g.trip_id FROM almanac.guest_link g JOIN almanac.trip t ON t.id = g.trip_id WHERE g.inbox_id IS NOT NULL")}
    known = {a for a, in c.execute("SELECT asset_id FROM almanac.late_photo")} if of else set()
    for album, asset, whose, arrived, added in pipe.db.album_added(list(of)) if of else ():
        if asset not in known and abs(added - arrived) < AT_ONCE:
            link, trip = of[album]
            n += c.execute("INSERT INTO almanac.late_photo (asset_id, trip_id, owner_id, how, at, guest, waits) VALUES (%s,%s,%s,'link',%s,%s,true) ON CONFLICT DO NOTHING", (asset, trip, whose, added, link)).rowcount
    return n


def look(pipe) -> int:
    """Note what is new in the albums that were made, and in those where photos of guests wait. Free, and nothing in Immich changes."""
    return _inboxes(pipe) + _albums(pipe)


def _albums(pipe) -> int:
    c, albums = pipe.conn, {}
    for target, owner, members in c.execute("SELECT DISTINCT ON (t.id) c.target, c.owner_id, t.members FROM almanac.change c JOIN almanac.trip t ON t.id = c.target->>'trip' "
                                            "WHERE c.op='create_album' AND c.status='applied' AND c.target ? 'album_id' ORDER BY t.id, c.id DESC"):
        albums[UUID(target["album_id"])] = (target["trip"], owner, {owner, *members}, {*target["asset_ids"], *target.get("adding", [])})
    if not albums:
        return 0
    open_since = dict(c.execute("SELECT album_id, min(at) FROM almanac.guest_link WHERE upload AND album_id = ANY(%s) GROUP BY 1", (list(albums),)).fetchall())
    for a, at in pipe.db.upload_links(list(albums)).items():  # also those somebody made in Immich itself
        open_since[a] = min(at, open_since.get(a, at))
    known, n = {a for a, in c.execute("SELECT asset_id FROM almanac.late_photo")}, 0
    for album, asset, whose, arrived, added in pipe.db.album_added(list(albums)):
        trip, owner, members, ours = albums[album]
        if str(asset) in ours or asset in known:
            continue
        if whose == owner and album in open_since and added >= open_since[album] and abs(added - arrived) < AT_ONCE:
            how = "link"
        elif whose not in members:
            how = "album"
        else:
            continue
        known.add(asset)
        n += c.execute("INSERT INTO almanac.late_photo (asset_id, trip_id, owner_id, how, at) VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING", (asset, trip, whose, how, added)).rowcount
    return n


def guests(conn, owner: UUID) -> set[str]:
    """Photos in this person's library that a guest took."""
    return {str(a) for a, in conn.execute("SELECT asset_id FROM almanac.late_photo WHERE owner_id=%s AND how='link'", (owner,))}


def apart(conn, trips: list[str]) -> None:
    """Which occasions of these trips hold nothing else than photos that were added later."""
    conn.execute("""UPDATE almanac.trip_moment x SET late = l.late FROM (
          SELECT x.trip_id, x.moment_id, COALESCE(bool_and(p.asset_id IS NOT NULL) FILTER (WHERE m.owner_id = ANY(t.members) OR EXISTS (SELECT 1 FROM almanac.trip_asset k WHERE k.trip_id = x.trip_id AND k.asset_id = a.asset_id)), false) AS late
          FROM almanac.trip_moment x JOIN almanac.trip t ON t.id = x.trip_id JOIN almanac.moment m ON m.id = x.moment_id JOIN almanac.moment_asset a ON a.moment_id = m.id AND a.left_out IS NULL
          LEFT JOIN almanac.late_photo p ON p.asset_id = a.asset_id AND p.how <> 'mine' AND NOT p.told WHERE x.trip_id = ANY(%s) GROUP BY 1, 2) l
        WHERE x.trip_id = l.trip_id AND x.moment_id = l.moment_id AND x.late <> l.late""", (trips,))


def shown(pipe, trip: str) -> dict:
    """How many came into the album later, and of whom, counted. Without what still waits for a look."""
    out, names = defaultdict(int), pipe.db.user_names()
    for how, whose, told, name, n in pipe.conn.execute("SELECT p.how, p.owner_id, p.told, g.name, count(*) FROM almanac.late_photo p LEFT JOIN almanac.guest_link g ON g.id = p.guest WHERE p.trip_id=%s AND p.how <> 'mine' AND NOT p.waits GROUP BY 1, 2, 3, 4", (trip,)):
        out[name or "guests" if how == "link" else names.get(whose, "somebody"), told] += n
    return {"late": [{"by": None if by == "guests" else by, "n": n, "told": told} for (by, told), n in sorted(out.items(), key=lambda x: -x[1])]}


def tell(pipe, trip: str) -> None:
    """Label and write about them too: with the next run, which shows its price first."""
    pipe.conn.execute("UPDATE almanac.late_photo SET told=true WHERE trip_id=%s AND how <> 'mine' AND NOT waits", (trip,))
    apart(pipe.conn, [t for t, in pipe.conn.execute("SELECT id FROM almanac.trip WHERE id=%s OR parent=%s OR id=(SELECT parent FROM almanac.trip WHERE id=%s)", (trip, trip, trip))])


def mine(pipe, user: UUID, trip: str) -> None:
    """The owner says: no guest took these, I did."""
    if not pipe.conn.execute("UPDATE almanac.late_photo SET how='mine' WHERE trip_id=%s AND owner_id=%s AND how='link' AND guest IS NULL", (trip, user)).rowcount:
        raise ValueError("there are no photos of guests in your library from this trip")
