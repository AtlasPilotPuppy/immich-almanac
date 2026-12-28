"""An album that grows while its trip goes on. A person says yes once. From then on each look for new photos adds the best of them, and nothing
people saw in the album goes away again. When the trip is over and written about, the album is chosen once more as a whole, gets its title and
text, and stays as it is. What somebody changed in Immich always stands, see almanac.publish.albums.update."""
from __future__ import annotations

from uuid import UUID

from almanac import choose
from almanac.jobs import Queue
from almanac.publish import albums

WAIT = 7  # days after the end in which the words may still come


def say(pipe, trip: str, on: bool) -> None:
    """Switched on only while the trip goes on; off at any time. The album stays as it is then."""
    if not pipe.conn.execute("UPDATE almanac.trip SET live=%s WHERE id=%s AND parent IS NULL AND source <> 'album' AND status IN ('approved','published') AND (NOT %s OR open_until >= current_date)",
                             (on, trip, on)).rowcount:
        raise ValueError("this trip is over, or has no album yet")


def _ready(pipe, trip: str) -> bool:
    """Whether everything is there for the last choice: the trip is over, and the words about it have come, or will not come by themselves."""
    c, s = pipe.conn, pipe.settings
    over, late, wrote = c.execute("SELECT open_until >= current_date IS NOT TRUE, open_until + %s >= current_date IS NOT TRUE, wrote_at IS NOT NULL AND NOT wrote_open FROM almanac.trip WHERE id=%s", (WAIT, trip)).fetchone()
    if not over:
        return False
    if late or not s.writers or not s.auto or s.write_every == "asked":
        return True
    return wrote and not c.execute("SELECT 1 FROM almanac.job j LEFT JOIN almanac.caption k ON k.id = j.payload->>'caption' WHERE j.kind IN ('caption','weigh') AND j.state IN ('queued','running') "
                                   "AND %s IN (k.trip_id, j.payload->>'trip') LIMIT 1", (trip,)).fetchone()


def _name(pipe, trip: str, by: UUID | None) -> None:
    """The name and text by the server follow the trip, as long as nobody typed others."""
    now = pipe.trip(trip, as_typed=False, viewer=by)
    pipe.conn.execute("UPDATE almanac.trip SET title=%s, description=%s WHERE id=%s AND NOT typed", (now["title"], now["description"], trip))


def follow(pipe) -> int:
    """Bring every such album up to date. Returns how many are on their way to Immich. Free."""
    c, n = pipe.conn, 0
    for trip, members, by in c.execute("SELECT id, members, asked_by FROM almanac.trip WHERE live AND status='published' ORDER BY id").fetchall():
        last = c.execute("SELECT state, COALESCE(last_error, '') FROM almanac.job WHERE kind='publish' AND payload->>'trip'=%s ORDER BY id DESC LIMIT 1", (trip,)).fetchone()
        if last and last[0] in ("queued", "running"):
            continue
        if last and last[0] == "dead" and last[1].startswith(albums.Changed.__name__):  # somebody deleted it in Immich
            c.execute("UPDATE almanac.trip SET live=false WHERE id=%s", (trip,))
            continue
        # Only what all of them may see, looked up now.
        c.execute("DELETE FROM almanac.trip_asset WHERE trip_id=%s AND asset_id = ANY(%s)", (trip, pipe.unseen(trip, {*members, *([by] if by else [])})))
        done = _ready(pipe, trip)
        choose.run(pipe, [trip], decided=True, fresh=done)
        _name(pipe, trip, by)
        with c.transaction():
            if albums.behind(c, trip):
                k = c.execute("SELECT count(*) FROM almanac.job WHERE kind='publish' AND payload->>'trip'=%s", (trip,)).fetchone()[0]
                lent = pipe.settings.admins_lend and by and pipe.db.is_admin(by)
                n += Queue(c).enqueue("publish", f"{trip}:{k}", {"trip": trip, "update": True, **({"guests": True} if lent else {})})
                c.execute("UPDATE almanac.trip SET checked_at=now() WHERE id=%s", (trip,))
            if done:
                c.execute("UPDATE almanac.trip SET live=false WHERE id=%s", (trip,))
    return n
