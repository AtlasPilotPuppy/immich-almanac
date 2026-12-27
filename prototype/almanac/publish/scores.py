"""Writes what Almanac thinks of the photos in its albums into Immich, as tags and stars, for a server that wants it (write_back).

Each photo with its owner's own key: "Almanac/Quality/7", "Almanac/Emotion/8", "Almanac/Moment/3", "Almanac/Score/9" and "Almanac/Print". Stars
only where nobody gave any. Immich itself writes both into an XMP file beside the photo, which other programs read; the photo's file stays as
it is. What was written is remembered, so it follows later choices and can be taken away again, and what a person wrote is left alone."""
from __future__ import annotations

from collections import defaultdict
from uuid import UUID

import httpx
import psycopg

from almanac.jobs import NotReady, Queue
from almanac.source.api import ImmichAPI
from almanac.source.db import SUPPORTED_VERSIONS, UnsupportedImmichVersion

AT_ONCE = 100
NO_KEY, MAY_NOT = "there is no Immich key of this person yet", "this person's Immich key may not write tags and stars yet"
ROOT = "Almanac/"


def said(facts: dict, value: float | None, best: bool) -> tuple[list[str], int | None]:
    """(tags, stars) of one photo. A guess of this server is no score: then only the occasion and the print are told."""
    tags, stars = [], None
    if facts.get("by") in ("you", "models") and facts.get("quality") is not None:
        tags.append(f"{ROOT}Quality/{round(facts['quality'])}")
        if facts.get("feeling") is not None:
            tags.append(f"{ROOT}Emotion/{round(facts['feeling'])}")
        if value is not None:
            tags.append(f"{ROOT}Score/{round(value)}")
            stars = 5 if best or value >= 9 else 4 if value >= 7.5 else 3
    if (weight := round(facts.get("weight") or 0)) > 0:
        tags.append(f"{ROOT}Moment/{weight}")
    if best:
        tags.append(f"{ROOT}Print")
    return sorted(tags), stars


def wanted(conn, owner: UUID, on: bool) -> dict[UUID, tuple[list[str], int | None]]:
    """What this person's photos should say: those in albums that are in Immich now."""
    if not on:
        return {}
    rows = conn.execute("SELECT a.asset_id, a.facts, a.value, a.chosen = 'print' FROM almanac.trip_asset a JOIN almanac.trip t ON t.id = a.trip_id JOIN almanac.change c ON c.target->>'trip' = a.trip_id "
                        "WHERE c.op='create_album' AND c.status='applied' AND a.facts->>'owner' = %s AND c.target->'asset_ids' ? a.asset_id::text AND NOT COALESCE(c.target->'not_added', '{}') ? a.asset_id::text "
                        "ORDER BY t.parent IS NULL, a.trip_id", (str(owner),)).fetchall()
    best = {a for a, *_, p in rows if p}
    return {a: said(facts, value, a in best) for a, facts, value, _ in rows}  # the whole journey has the last word


def people(conn) -> list[UUID]:
    """Whose photos carry something, or may have to."""
    return [u for u, in conn.execute("SELECT owner_id FROM almanac.written UNION SELECT (a.facts->>'owner')::uuid FROM almanac.trip_asset a JOIN almanac.change c ON c.target->>'trip' = a.trip_id "
                                     "WHERE c.op='create_album' AND c.status='applied' AND a.facts ? 'owner' AND a.facts->>'owner' IS NOT NULL")]


def queue(conn, on: bool, owners=None) -> None:
    """Bring what is written up to date, for each person by themselves."""
    for o in people(conn) if owners is None else owners:
        if wanted(conn, o, on) != _written(conn, o):
            Queue(conn).enqueue("note", str(o), {"owner": str(o)}, again=True)


def _written(conn, owner) -> dict:
    return {a: (tags, stars) for a, tags, stars in conn.execute("SELECT asset_id, tags, stars FROM almanac.written WHERE owner_id=%s AND done", (owner,))}


def write(conn: psycopg.Connection, api: ImmichAPI, owner: UUID, on: bool, going=lambda: True) -> int:
    """How many photos were brought up to date. Cut off halfway, it can be run again."""
    if (version := api.version()) not in SUPPORTED_VERSIONS:
        raise UnsupportedImmichVersion(f"Immich {version} has not been tested")
    if UUID(api.me()) != owner:
        raise PermissionError("this key belongs to somebody else")
    n, asked = 0, set()
    while going():
        want = wanted(conn, owner, on)
        had = {a: (tags, stars, done) for a, tags, stars, done in conn.execute("SELECT asset_id, tags, stars, done FROM almanac.written WHERE owner_id=%s", (owner,))}
        # Stars that are missing in what was written belong to a person: that is no difference.
        due = [a for a in sorted({*want, *had}) if a not in asked and (a not in had or a not in want or not had[a][2] or had[a][0] != want[a][0] or had[a][1] not in (None, want[a][1]))][:AT_ONCE]
        if not due:
            return n
        asked |= set(due)
        n += _some(conn, api, owner, due, want, had)
    return n


def _some(conn, api, owner, due, want, had) -> int:
    on, off, rate, final = defaultdict(list), defaultdict(list), defaultdict(list), {}
    for a in due:
        try:
            photo = api.asset(str(a))
        except httpx.HTTPStatusError as e:
            if e.response.status_code not in (400, 404):
                raise
            photo = None
        if photo is None or photo["ownerId"] != str(owner):  # gone: so is what was written on it
            conn.execute("DELETE FROM almanac.written WHERE asset_id=%s", (a,))
            continue
        tags, stars = want.get(a, ([], None))
        old, gave, done = had.get(a, ([], None, True))
        now = (photo.get("exifInfo") or {}).get("rating")
        # Ours to change: no stars yet, or still those that were given here. A run that was cut off may have given them or not.
        ours = now is None if a not in had else now == gave and gave is not None or not done and now is None
        if ours and now != stars:
            rate[stars].append(str(a))
        final[a] = (tags, stars if ours else None)
        for t in set(tags) - set(old) if done else tags:
            on[t].append(str(a))
        for t in set(old) - set(tags):
            off[t].append(str(a))
        if done or a not in had:
            conn.execute("INSERT INTO almanac.written (asset_id, owner_id, tags, stars) VALUES (%s,%s,%s,%s) ON CONFLICT (asset_id) DO UPDATE SET tags=excluded.tags, stars=excluded.stars, done=false, at=now()",
                         (a, owner, sorted({*old, *tags}), final[a][1]))
    ids = api.tags(sorted({*on, *off}))
    for t, photos in on.items():
        api.tag(ids[t], photos)
    for t, photos in off.items():
        api.tag(ids[t], photos, on=False)
    for stars, photos in rate.items():
        api.rate(photos, stars)
    with conn.transaction():
        for a, (tags, stars) in final.items():
            if a in want:
                conn.execute("UPDATE almanac.written SET tags=%s, stars=%s, done=true, at=now() WHERE asset_id=%s", (tags, stars, a))
            else:
                conn.execute("DELETE FROM almanac.written WHERE asset_id=%s", (a,))
    return len(final)


def do(conn, settings, key, owner: UUID, going) -> None:
    """The worker's part."""
    if key is None:
        raise NotReady(NO_KEY)
    try:
        write(conn, ImmichAPI(settings.immich_url, key), owner, settings.write_back, going)
    except httpx.HTTPStatusError as e:
        if e.response.status_code == 403:
            raise NotReady(MAY_NOT) from None
        raise
