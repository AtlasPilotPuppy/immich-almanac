"""Albums people made themselves, linked to a trip. Their names are the best source there is for what an occasion was: somebody who was there wrote it.
Almanac takes those that clearly are about a trip by itself; a person can link others, or say that one does not belong. Nothing changes in Immich."""
from __future__ import annotations

from collections import Counter
from datetime import date
from uuid import UUID

FEW, MOSTLY, SPAN = 5, 0.6, 3  # an album names an event by itself: at least so many photos, so much of it from this trip, within so many days


def about(day: dict[UUID, date], ids: set[UUID]) -> set[UUID]:
    """The photos of an album that it is about, if it clearly is about something of this trip. day: the photos of the trip."""
    days = Counter(day[a] for a in ids if a in day)
    # The few days most of it is from. A stray photo of another day neither spoils the name nor carries it there.
    core = max(({d for d in days if 0 <= (d - first).days < SPAN} for first in days), key=lambda c: sum(days[d] for d in c), default=set())
    if days.total() >= FEW and days.total() >= MOSTLY * len(ids) and sum(days[d] for d in core) >= 0.9 * days.total():
        return {a for a in ids if day.get(a) in core}
    return set()


def root(conn, trip: str) -> str:
    return conn.execute("SELECT COALESCE(parent, id) FROM almanac.trip WHERE id=%s", (trip,)).fetchone()[0]


def said(conn, journey: str) -> dict[UUID, bool]:
    """{album: linked or not} by a person's word. Also of journeys of the same people that were cut anew since: those count where the album has photos."""
    return dict(conn.execute("SELECT album_id, linked FROM almanac.trip_album a WHERE trip_id=%s OR a.members = (SELECT t.members FROM almanac.trip t WHERE t.id=%s) AND NOT EXISTS (SELECT 1 FROM almanac.trip t WHERE t.id = trip_id) ORDER BY trip_id=%s, at", (journey, journey, journey)).fetchall())


def days(conn, trip: str) -> dict[UUID, date]:
    return dict(conn.execute("SELECT a.asset_id, m.starts_at::date FROM almanac.moment_asset a JOIN almanac.moment m ON m.id = a.moment_id JOIN almanac.trip_moment x ON x.moment_id = m.id WHERE x.trip_id=%s", (trip,)).fetchall())


def shown(pipe, trip: str, user: UUID) -> list[dict]:
    """The albums with photos of this trip that this person can open in Immich, and those somebody on it has linked."""
    whole = root(pipe.conn, trip)
    members, words, day, here = pipe.conn.execute("SELECT members FROM almanac.trip WHERE id=%s", (whole,)).fetchone()[0], said(pipe.conn, whole), days(pipe.conn, whole), days(pipe.conn, trip)
    ours, count, out = pipe.own_albums(), pipe.db.albums_with(list(here)), []
    photos = pipe.db.photos_in(list(count))
    for a, name, who, _ in pipe.db.albums():
        if a in ours or a not in count or not name.strip() or not (user in who or words.get(a)):
            continue
        by_itself = a not in words and set(members) <= set(who) and bool(about(day, {UUID(x) for x in photos[a]}))
        n, of = count[a]
        out.append({"album": str(a), "name": " ".join(name.split())[:80], "photos": n, "of": of, "linked": words.get(a, by_itself), "itself": by_itself, "open": user in who})
    return sorted(out, key=lambda x: (not x["linked"], -x["photos"], x["name"]))


def say(pipe, trip: str, user: UUID, album: UUID, linked: bool) -> None:
    if str(album) not in {x["album"] for x in shown(pipe, trip, user)}:
        raise ValueError("an album of yours with photos of this trip")
    pipe.conn.execute("INSERT INTO almanac.trip_album (trip_id, album_id, linked, said_by, members) SELECT id, %s, %s, %s, members FROM almanac.trip WHERE id=%s ON CONFLICT (trip_id, album_id) DO UPDATE SET linked=excluded.linked, said_by=excluded.said_by, at=now()",
                      (album, linked, user, root(pipe.conn, trip)))
