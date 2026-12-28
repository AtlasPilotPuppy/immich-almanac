"""Writes what Almanac thinks of the photos in its albums into Immich: tags and stars (write_back) and captions (write_words), for a server that wants it.

Each photo with its owner's own key: "Almanac/Quality/7", "Almanac/Emotion/8", "Almanac/Moment/3", "Almanac/Score/9", "Almanac/Activity/Paragliding"
and "Almanac/Print". Stars only where nobody gave any, and a caption only into an empty description. Immich itself writes all of it into an XMP file beside the photo, which other programs read; the photo's file stays as
it is. What was written is remembered, so it follows later choices and can be taken away again, and what a person wrote is left alone."""
from __future__ import annotations

from collections import defaultdict
from uuid import UUID

import httpx
import psycopg

from almanac import captions, detect, taxonomy
from almanac.jobs import NotReady, Queue
from almanac.source.api import ImmichAPI
from almanac.source.db import SUPPORTED_VERSIONS, UnsupportedImmichVersion

AT_ONCE = 100
NO_KEY, MAY_NOT = "there is no Immich key of this person yet", "this person's Immich key may not write tags, stars and captions yet"
ROOT = "Almanac/"
PRINT = f"{ROOT}Print"
IMMICH = "immich"  # the variant of a caption that somebody wrote in Immich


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
        tags.append(PRINT)
    return sorted(tags), stars


def doing(conn, photos: list[UUID]) -> dict[UUID, set[str]]:
    """What was done on each of these photos, as tags. Only from the lists that everybody has: a tag somebody added stays theirs."""
    of, tags, names = defaultdict(list), {}, taxonomy.names({})
    for a, m in conn.execute("SELECT asset_id, moment_id FROM almanac.moment_asset WHERE asset_id = ANY(%s) AND left_out IS NULL", (photos,)):
        of[m].append(a)
    answers = detect.current_all(conn, of)
    for m, some in of.items():
        for k in detect.labels(answers.get(m, {})).get("activity", {}).get("yes", ()):
            if name := names.get(k, "").split(":")[0].split("(")[0].replace("/", " or ").strip():
                for a in some:
                    tags.setdefault(a, set()).add(f"{ROOT}Activity/{name[:1].upper()}{name[1:]}")
    return tags


def told(conn, albums: list[str]) -> dict[UUID, tuple[str, str]]:
    """{photo: (caption, text)} for these albums: a picture's own caption, and that of an occasion on its best picture only."""
    rows = conn.execute("""SELECT DISTINCT ON (c.id) c.id, c.trip_id, c.part_id, c.kind, c.photos, c.moments, c.people, c.sheets, t.answer, t.variant FROM almanac.caption c JOIN almanac.caption_text t ON t.caption_id = c.id
        WHERE c.kind IN ('photo','occasion') AND (c.trip_id = ANY(%(t)s) OR c.part_id = ANY(%(t)s) OR EXISTS (SELECT 1 FROM almanac.trip_asset x WHERE x.trip_id = ANY(%(t)s) AND x.asset_id = ANY(c.photos)))
          AND t.verdict IS DISTINCT FROM 'wrong' AND NOT 'empty' = ANY(t.problems) AND (t.variant = %(i)s OR t.names <= c.names AND t.signs <= c.signs)
        ORDER BY c.id, t.variant = %(i)s DESC, t.better DESC NULLS LAST, t.verdict = 'right' DESC NULLS LAST, t.created_at DESC""", {"t": albums, "i": IMMICH}).fetchall()
    rows = [r for r, fine in zip(rows, captions.standing(conn, [r[7] for r in rows])) if fine]
    out = {}
    for cid, _, _, kind, photos, _, people, _, answer, _ in rows:
        if kind == "photo" and photos and (text := _plain(answer, people)):
            out[photos[0]] = (cid, text)
    best = defaultdict(list)
    for a, m, v in conn.execute("SELECT DISTINCT x.asset_id, m.moment_id, x.value FROM almanac.trip_asset x JOIN almanac.moment_asset m USING (asset_id) WHERE x.trip_id = ANY(%s) AND x.short AND x.chosen IS NOT NULL AND m.left_out IS NULL", (albums,)):
        best[m].append((v or 0, str(a), a))
    for cid, _, _, kind, _, moments, people, _, answer, _ in rows:
        there = [x for m in moments for x in best.get(m, ())] if kind == "occasion" else []
        if there and (a := max(there)[2]) not in out and (text := _plain(answer, people)):
            out[a] = (cid, text)
    return out


def _plain(answer: dict, people: dict) -> str:
    """Title and text as they are shown, with the names of who is on it."""
    title, text = (captions.named(x or "", people).strip() for x in (answer.get("title"), answer.get("text") or answer.get("caption")))
    return "\n".join(x for x in (title, text) if x)


def wanted(conn, owner: UUID, settings) -> dict[UUID, tuple[list[str], int | None, str | None]]:
    """(tags, stars, caption) that this person's photos should have: those in albums that are in Immich now."""
    if not settings.write_back and not settings.write_words:
        return {}
    rows = conn.execute("SELECT a.asset_id, a.facts, a.value, a.chosen = 'print' FROM almanac.trip_asset a JOIN almanac.trip t ON t.id = a.trip_id JOIN almanac.change c ON c.target->>'trip' = a.trip_id "
                        "WHERE c.op='create_album' AND c.status='applied' AND a.facts->>'owner' = %s AND c.target->'asset_ids' ? a.asset_id::text AND NOT COALESCE(c.target->'not_added', '{}') ? a.asset_id::text "
                        "ORDER BY t.parent IS NULL, a.trip_id", (str(owner),)).fetchall()
    best, texts = {a for a, *_, p in rows if p}, {}
    out = {a: (*said(facts, value, a in best), None) if settings.write_back else ([], None, None) for a, facts, value, _ in rows}  # the whole journey has the last word
    if settings.write_back:
        did = doing(conn, list(out))
        out = {a: (sorted({*tags, *did.get(a, ())}), stars, None) for a, (tags, stars, _) in out.items()}
    if settings.write_words and out:
        texts = told(conn, [t for t, in conn.execute("SELECT DISTINCT target->>'trip' FROM almanac.change WHERE op='create_album' AND status='applied'")])
    out = {a: (tags, stars, texts[a][1] if a in texts else None) for a, (tags, stars, _) in out.items()}
    return {a: x for a, x in out.items() if any(x)}


def people(conn) -> list[UUID]:
    """Whose photos carry something, or may have to."""
    return [u for u, in conn.execute("SELECT owner_id FROM almanac.written UNION SELECT (a.facts->>'owner')::uuid FROM almanac.trip_asset a JOIN almanac.change c ON c.target->>'trip' = a.trip_id "
                                     "WHERE c.op='create_album' AND c.status='applied' AND a.facts ? 'owner' AND a.facts->>'owner' IS NOT NULL")]


def queue(conn, settings, owners=None) -> None:
    """Bring what is written up to date, for each person by themselves."""
    for o in people(conn) if owners is None else owners:
        want, had = wanted(conn, o, settings), _written(conn, o)
        if want.keys() != had.keys() or any(_differs(want[a], had[a]) for a in want):
            Queue(conn).enqueue("note", str(o), {"owner": str(o)}, again=True)


def _written(conn, owner) -> dict:
    return {a: tuple(r) for a, *r in conn.execute("SELECT asset_id, tags, stars, words FROM almanac.written WHERE owner_id=%s AND done", (owner,))}


def _differs(want: tuple, had: tuple) -> bool:
    """Stars that are missing in what was written, and words that are empty there, belong to a person: that is no difference."""
    return had[0] != want[0] or had[1] not in (None, want[1]) or had[2] != "" and (had[2] or None) != want[2]


def write(conn: psycopg.Connection, api: ImmichAPI, owner: UUID, settings, going=lambda: True) -> int:
    """How many photos were brought up to date. Cut off halfway, it can be run again."""
    if (version := api.version()) not in SUPPORTED_VERSIONS:
        raise UnsupportedImmichVersion(f"Immich {version} has not been tested")
    if UUID(api.me()) != owner:
        raise PermissionError("this key belongs to somebody else")
    n, asked = 0, set()
    while going():
        want = wanted(conn, owner, settings)
        had = {a: tuple(r) for a, *r in conn.execute("SELECT asset_id, tags, stars, words, done FROM almanac.written WHERE owner_id=%s", (owner,))}
        due = [a for a in sorted({*want, *had}) if a not in asked and (a not in had or a not in want or not had[a][3] or _differs(want[a], had[a]))][:AT_ONCE]
        if not due:
            return n
        asked |= set(due)
        n += _some(conn, api, owner, due, want, had)
    return n


def _some(conn, api, owner, due, want, had) -> int:
    on, off, rate, write_, final, print_ = {}, {}, defaultdict(list), {}, {}, {}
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
        tags, stars, text = want.get(a, ([], None, None))
        old, gave, wrote, done = had.get(a, ([], None, None, True))
        now, words = (photo.get("exifInfo") or {}).get("rating"), ((photo.get("exifInfo") or {}).get("description") or "").strip()
        free = words == (text or "").strip() or not words if wrote is None else wrote != "" and words in (wrote.strip(), (text or "").strip())
        if free and words != (text or "").strip():
            write_[a] = text or ""
        words = (text if free else "") if text or wrote else None  # what is remembered of it
        # Ours to change: no stars yet, or still those that were given here. A run that was cut off may have given them or not.
        ours = now is None if a not in had else now == gave and gave is not None or not done and now is None
        if ours and now != stars:
            rate[stars].append(str(a))
        final[a] = (tags, stars if ours else None, words)
        on[a], off[a] = set(tags) - set(old) if done else set(tags), set(old) - set(tags)
        if (on[a] or off[a]) and PRINT in {*tags, *old}:
            print_[a] = PRINT not in tags
        if done or a not in had:
            conn.execute("INSERT INTO almanac.written (asset_id, owner_id, tags, stars, words) VALUES (%s,%s,%s,%s,%s) ON CONFLICT (asset_id) DO UPDATE SET tags=excluded.tags, stars=excluded.stars, words=excluded.words, done=false, at=now()",
                         (a, owner, sorted({*old, *tags}), final[a][1], wrote if a in write_ else words))
    # Tags last: Immich loses the fewest so (deploy/testbed/probe_tags.py). What it still loses is put back, see heard.py.
    for stars, photos in rate.items():
        api.rate(photos, stars)
    for a, text in write_.items():
        api.describe(str(a), text)
        conn.execute("UPDATE almanac.written SET words=%s WHERE asset_id=%s", (text or None, a))
    ids = api.tags(sorted(set().union(*on.values(), *off.values())))
    for some, there in ((off, False), (on, True)):
        alike = defaultdict(list)
        for a, tags in some.items():
            if tags:
                alike[tuple(sorted(tags))].append(str(a))
        for tags, photos in alike.items():
            api.tag([ids[t] for t in tags], photos, on=there)
    with conn.transaction():
        for a, (tags, stars, words) in final.items():
            if a in want:
                conn.execute("UPDATE almanac.written SET tags=%s, stars=%s, words=%s, done=true, at=now(), again = CASE WHEN %s THEN 0 ELSE again END WHERE asset_id=%s", (tags, stars, words, a not in had or had[a][3], a))
            else:
                conn.execute("DELETE FROM almanac.written WHERE asset_id=%s", (a,))
        for a, was in print_.items():  # not seen yet as it was written now, so what is there does not tell what a person wants (heard.py)
            conn.execute("UPDATE almanac.last_seen SET print=%s WHERE asset_id=%s", (was, a))
    return len(final)


def do(conn, settings, key, owner: UUID, going) -> None:
    """The worker's part."""
    if key is None:
        raise NotReady(NO_KEY)
    try:
        write(conn, ImmichAPI(settings.immich_url, key), owner, settings, going)
    except httpx.HTTPStatusError as e:
        if e.response.status_code == 403:
            raise NotReady(MAY_NOT) from None
        raise
