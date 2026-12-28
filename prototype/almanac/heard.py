"""What people change in Immich about the albums made here, and what Almanac makes of it.

Somebody takes a photo out of an album, gives it stars or rewrites its caption: that says more than any model. What the owner of the album or
photo does counts at once. What others do is a suggestion, unless an admin lets it count too (take_changes). Everything can be put back.

Immich does not tell who changed an album. With a single person who may, it was them; otherwise nobody in particular. Stars and descriptions can
also come from the file, so of these only a change counts: against what was written by Almanac, or against the last look. The runner looks once
a minute; nothing in Immich is changed here."""
from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from psycopg.types.json import Jsonb

from almanac import choose, tags
from almanac.publish import albums, scores

SCORE = {1: 2, 2: 4, 3: 6, 4: 8, 5: 9}  # the other way round than almanac.publish.scores gives stars
ANSWERS = {"take": ("open", "ignored", "undone"), "ignore": ("open",), "undo": ("taken",)}
SHOWN = 100
# Immich writes stars, tags and captions into a file beside the photo and reads them back a little later. Until then, what it says of a photo may be
# neither what was written nor what a person wants. Tags can even get lost for good: those are put back, a few times at most.
SETTLED, AGAIN = "15 minutes", 2
ONE = ("Quality", "Emotion", "Moment", "Score")  # of these a photo has one each


@dataclass
class Album:
    trip: str
    id: UUID
    owner: UUID
    members: list[UUID]
    target: dict
    words: dict


def _albums(conn) -> list[Album]:
    """Those that were made and are not being changed from here right now."""
    return [Album(t, UUID(target["album_id"]), o, m, target, words or {}) for t, o, m, target, words in conn.execute(
        "SELECT DISTINCT ON (t.id) t.id, c.owner_id, t.members, c.target, c.after FROM almanac.change c JOIN almanac.trip t ON t.id = c.target->>'trip' WHERE c.op='create_album' AND c.status='applied' AND c.target ? 'album_id' "
        "AND c.target ? 'made' AND NOT EXISTS (SELECT 1 FROM almanac.job j WHERE j.kind='publish' AND j.state IN ('queued','running') AND j.payload->>'trip' = t.id) ORDER BY t.id, c.id DESC")]


def look(pipe) -> int:
    """Note what is new, and let count what may. Safe to repeat."""
    ours = _albums(pipe.conn)
    if not ours:
        return 0
    now = pipe.db.albums_now([a.id for a in ours])
    ours, n = [a for a in ours if a.id in now], 0
    for a in ours:
        n += _album(pipe, a, now[a.id])
    n += _photos(pipe, ours)
    where = {a.id: a for a in ours}
    for i, album, photo, who, text in pipe.db.talk(list(where)):
        a = where[album]
        n += _note(pipe, f"{'comment' if text else 'liked'}:{i}", "comment" if text else "liked", text or True, a.trip, photo, a.owner, who)
    if n:
        scores.queue(pipe.conn, pipe.settings)
    return n


def _album(pipe, a: Album, now: dict) -> int:
    c, n = pipe.conn, 0
    by = a.owner if now["editors"] <= {a.owner} else None
    put = {UUID(x) for x in a.target["asset_ids"]} - {UUID(x) for x in a.target.get("not_added") or ()} - {UUID(x) for x in a.target.get("adding") or ()}
    there, mine = now["photos"], {p: chosen for p, chosen in c.execute("SELECT asset_id, CASE WHEN short THEN chosen END FROM almanac.trip_asset WHERE trip_id=%s", (a.trip,))}
    known = {p: (now_, state) for p, now_, state in c.execute("SELECT asset_id, now, state FROM almanac.heard WHERE trip_id=%s AND what='album'", (a.trip,))}
    out = {p for p, k in known.items() if k == (False, "taken")}  # taken out before: if it is there again, somebody put it back
    gone, came = {p for p in put - there if mine.get(p)}, {p for p in there - (put - out) if p in mine and not mine[p]}
    if gone and not put & there:  # an album that was emptied says nothing about each photo
        gone = set()
    alive = pipe.db.said_there(list(gone | came), scores.ROOT)  # a photo that was deleted was not left out
    for p in sorted((gone | came) & alive.keys()):
        n += _note(pipe, f"album:{a.trip}:{p}", "album", p in came, a.trip, p, a.owner, by)
    # No longer so in Immich: somebody thought better of it, or the album followed. The next time counts anew.
    c.execute("DELETE FROM almanac.heard WHERE trip_id=%s AND what='album' AND state <> 'taken' AND asset_id = ANY(%s)", (a.trip, [p for p, (now_, _) in known.items() if now_ != (p in there)]))
    title, text = now["title"].strip(), albums.own_words(now["description"])
    if title and title not in (a.target["made"].get("title"), a.words.get("title")):
        n += _note(pipe, f"title:{a.trip}", "title", title, a.trip, None, a.owner, by)
    if text not in {albums.own_words(x or "") for x in (a.target["made"].get("description"), a.words.get("description"))}:
        n += _note(pipe, f"description:{a.trip}", "description", text, a.trip, None, a.owner, by)
    return n


def _photos(pipe, ours: list[Album]) -> int:
    """Stars, favourites, captions and the print tag. Only a photo's owner can change these."""
    c, n = pipe.conn, 0
    trip = {}
    for a, t, inside in c.execute("SELECT asset_id, trip_id, short AND chosen IS NOT NULL FROM almanac.trip_asset WHERE trip_id = ANY(%s) ORDER BY trip_id", ([a.trip for a in ours],)):
        trip[a] = (t, inside or trip.get(a, (t, False))[1])
    last = {a: r for a, *r in c.execute("SELECT asset_id, stars, liked, words, print FROM almanac.last_seen")}
    wrote = {a: r for a, *r in c.execute("SELECT asset_id, stars, words, tags, done AND at < now() - %s::interval, again FROM almanac.written", (SETTLED,))}
    now, seen = pipe.db.said_there(list(trip), scores.ROOT), []
    texts, lost = None, set()
    for a, (owner, stars, liked, words, tagged) in now.items():
        gave, text, ours_, settled, again = wrote.get(a, (None, None, [], True, 0))
        printed, best, gone = scores.PRINT in tagged, scores.PRINT in ours_, set(ours_) - set(tagged)
        if not settled:
            continue
        was, (t, inside) = last.get(a), trip[a]
        if [stars, liked, words, printed] != was:
            seen.append((a, stars, liked, words, printed))
        if stars and stars != gave and (was[0] != stars if was else gave):
            n += _note(pipe, f"stars:{a}", "stars", stars, t, a, owner, owner)
        if liked and was and not was[1] and not inside:
            n += _note(pipe, f"like:{a}", "like", True, t, a, owner, owner)
        by_hand = printed != best and was and was[3] == best and (not gone - {scores.PRINT} or again >= AGAIN)  # it was seen as it was written, and nothing else is missing
        two = {x for x in tagged if x not in ours_ and x.split("/")[1] in ONE and any(y.split("/")[1] == x.split("/")[1] for y in ours_)}
        no_stars, no_words = gave and not stars and not (was and was[0] == gave), text and not words and not (was and was[2])  # and never seen there
        if (gone or two or no_stars or no_words) and not by_hand and again < AGAIN:
            c.execute("UPDATE almanac.written SET done=false, again=again+1, tags=%s, words=CASE WHEN %s THEN NULL ELSE words END WHERE asset_id=%s", (sorted({*ours_, *two}), bool(no_words), a))
            lost.add(owner)
        if by_hand:
            n += _note(pipe, f"print:{a}", "print", printed, t, a, owner, owner)
        if words and words != (text or "").strip() and (was[2] != words if was else text):
            texts = scores.told(c, [x.trip for x in ours]) if texts is None else texts
            if a in texts and texts[a][1].strip() != words:  # there is a caption here that this is better than
                n += _note(pipe, f"words:{a}", "words", words, t, a, owner, owner)
    with c.transaction(), c.cursor() as cur:
        cur.executemany("INSERT INTO almanac.last_seen (asset_id, stars, liked, words, print) VALUES (%s,%s,%s,%s,%s) ON CONFLICT (asset_id) DO UPDATE SET stars=excluded.stars, liked=excluded.liked, words=excluded.words, print=excluded.print", seen)
    if lost:
        scores.queue(c, pipe.settings, lost)
    return n


def _note(pipe, key: str, what: str, now, trip: str, photo: UUID | None, owner: UUID, by: UUID | None) -> int:
    """Once for each change. It counts at once if the owner made it, or if everybody's do."""
    with pipe.conn.transaction():
        row = pipe.conn.execute("INSERT INTO almanac.heard AS h (key, trip_id, asset_id, owner_id, what, now, by) VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (key) DO UPDATE SET now=excluded.now, by=excluded.by, trip_id=excluded.trip_id, "
                                "state='open', before=NULL, answered_by=NULL, at=now() WHERE h.now <> excluded.now RETURNING id", (key, trip, photo, owner, what, Jsonb(now), by)).fetchone()
        if row and what not in ("liked", "comment") and (by == owner or pipe.settings.take_changes):
            _take(pipe, row[0], by or owner)
    return row is not None


def _take(pipe, i: int, user: UUID) -> None:
    c = pipe.conn
    trip, photo, what, now = c.execute("SELECT trip_id, asset_id, what, now FROM almanac.heard WHERE id=%s", (i,)).fetchone()
    if photo and what != "comment":
        whose = next(iter(pipe.db.owners_of([photo])), None)
        if whose is None:
            raise ValueError("this photo is no longer in Immich")
        members = c.execute("SELECT members FROM almanac.trip WHERE id=%s", (trip,)).fetchone()
        user = user if members and user in members[0] else whose  # whose word counts on this trip
        before = _as_it_is(c, photo, user)
        if what == "words":
            before |= _reword(pipe, photo, now)
        elif what == "stars":
            choose.pick(pipe, user, whose, photo, "", score=SCORE[now])
        else:  # album, print, like, liked
            choose.pick(pipe, user, whose, photo, ("print" if now else "album") if what in ("print", "liked") else "album" if now else None)
            if what == "album":  # it is so in Immich already
                _agree(c, trip, str(photo), now, ("wanted",))
    elif what in ("title", "description"):
        t = pipe.trip(trip, viewer=user)
        members, typed, by, title, text = c.execute("SELECT members, typed, typed_by, title, description FROM almanac.trip WHERE id=%s", (trip,)).fetchone()
        before = {"title": title, "description": text, "typed": typed, "typed_by": by and str(by)}
        if not pipe.decide(trip, members, "save", now if what == "title" else t["title"], now if what == "description" else t["description"], by=user):
            raise ValueError("this trip cannot be changed now")
        title, text, _ = albums.wanted(c, trip)
        c.execute("UPDATE almanac.change SET after = after || %s WHERE op='create_album' AND status='applied' AND target->>'trip'=%s", (Jsonb({"title": title} if what == "title" else {"description": text}), trip))
    else:
        before = None
    c.execute("UPDATE almanac.heard SET state='taken', before=%s WHERE id=%s", (Jsonb(before), i))


def _agree(c, trip: str, photo: str, there: bool, lists) -> None:
    """What is remembered of the album says of this photo what is so in Immich."""
    for i, target in c.execute("SELECT id, target FROM almanac.change WHERE op='create_album' AND status='applied' AND target->>'trip'=%s", (trip,)).fetchall():
        c.execute("UPDATE almanac.change SET target=%s WHERE id=%s", (Jsonb({**target, **{k: [x for x in target.get(k, target["asset_ids"]) if x != photo] + [photo] * there for k in lists}}), i))


def _as_it_is(c, photo: UUID, user: UUID) -> dict:
    said = c.execute("SELECT said FROM almanac.photo_mark WHERE asset_id=%s AND said_by=%s", (photo, user)).fetchone()
    return {"user": str(user), "said": said and said[0], "rows": [list(r) for r in c.execute("SELECT trip_id, chosen, value, why, short, facts FROM almanac.trip_asset WHERE asset_id=%s", (photo,))]}


def _reword(pipe, photo: UUID, text: str) -> dict:
    """Somebody's own caption stands before all that were written here. It may hold names, so a writer sees it only where names are allowed."""
    c = pipe.conn
    cid = scores.told(c, [t for t, in c.execute("SELECT trip_id FROM almanac.trip_asset WHERE asset_id=%s", (photo,))]).get(photo, (None,))[0]
    if cid is None:
        raise ValueError("there is no caption of this photo here any more")
    kind, = c.execute("SELECT kind FROM almanac.caption WHERE id=%s", (cid,)).fetchone()
    title, _, rest = text.partition("\n") if kind == "occasion" else ("", "", text)
    answer = {"title": title.strip(), "text": rest.strip()} if kind == "occasion" and rest.strip() else {"text": text} if kind == "occasion" else {"caption": text}
    was = c.execute("SELECT answer FROM almanac.caption_text WHERE caption_id=%s AND variant=%s", (cid, scores.IMMICH)).fetchone()
    c.execute("INSERT INTO almanac.caption_text (caption_id, variant, voice, answer, better) VALUES (%s,%s,'From Immich',%s,true) ON CONFLICT (caption_id, variant) DO UPDATE SET answer=excluded.answer, better=true, created_at=now()", (cid, scores.IMMICH, Jsonb(answer)))
    return {"caption": cid, "text": was and was[0]}


def _undo(pipe, trip: str, photo: UUID | None, what: str, now, before: dict | None) -> None:
    c = pipe.conn
    if what == "words":
        if before["text"]:
            c.execute("UPDATE almanac.caption_text SET answer=%s WHERE caption_id=%s AND variant=%s", (Jsonb(before["text"]), before["caption"], scores.IMMICH))
        else:
            c.execute("DELETE FROM almanac.caption_text WHERE caption_id=%s AND variant=%s", (before["caption"], scores.IMMICH))
    elif photo and before:
        whose = next(iter(pipe.db.owners_of([photo])), None)
        if whose is None:
            raise ValueError("this photo is no longer in Immich")
        tags.mark(pipe, UUID(before["user"]), whose, photo, before["said"])
        for t, chosen, value, why, short, facts in before["rows"]:
            c.execute("UPDATE almanac.trip_asset SET chosen=%s, value=%s, why=%s, short=%s, facts=%s WHERE trip_id=%s AND asset_id=%s", (chosen, value, why, short, Jsonb(facts) if facts is not None else None, t, photo))
        if what == "album":
            _agree(c, trip, str(photo), now, ("wanted", "asset_ids"))  # so the next update of the album puts it back, or takes it out again
    elif before:
        k = {what: before[what]}
        if before["title"] is None or not before["typed"]:
            c.execute("UPDATE almanac.trip SET title=%s, description=%s, typed=%s, typed_by=%s, updated_at=now() WHERE id=%s", (before["title"], before["description"], before["typed"], before["typed_by"], trip))
        else:
            c.execute(f"UPDATE almanac.trip SET {what}=%s, updated_at=now() WHERE id=%s", (k[what], trip))


def answer(pipe, user: UUID, i: int, do: str, may) -> None:
    """may(trip, photo's or album's owner): whether this person decides about it."""
    c = pipe.conn
    if do not in ANSWERS:
        raise ValueError("unknown answer")
    with c.transaction():
        row = c.execute("SELECT trip_id, asset_id, owner_id, what, now, state, before FROM almanac.heard WHERE id=%s FOR UPDATE", (i,)).fetchone()
        if not row or not may(row[0], row[2]) or row[5] not in ANSWERS[do]:
            raise ValueError("not yours to decide, or somebody else already did")
        trip, photo, owner, what, now, _, before = row
        if do == "take":
            _take(pipe, i, user)
        elif do == "undo":
            _undo(pipe, trip, photo, what, now, before)
        c.execute("UPDATE almanac.heard SET answered_by=%s, state = CASE %s WHEN 'take' THEN 'taken' WHEN 'undo' THEN 'undone' ELSE 'ignored' END WHERE id=%s", (user, do, i))
    scores.queue(c, pipe.settings)


def shown(pipe, user: UUID, may) -> dict:
    """What this person may decide about, the open ones first; and what counted already."""
    c, names, out, can = pipe.conn, pipe.db.user_names(), {"open": [], "done": []}, {}
    rows = c.execute("SELECT h.id, h.trip_id, h.asset_id, h.owner_id, h.what, h.now, h.by, h.state, h.before, h.answered_by, h.at FROM almanac.heard h JOIN almanac.trip t ON t.id = h.trip_id ORDER BY h.at DESC, h.id DESC").fetchall()
    see = pipe.db.visible_to(user, [r[2] for r in rows if r[2]])
    for i, trip, photo, owner, what, now, by, state, before, answered, at in rows:
        if (trip, owner) not in can:
            can[trip, owner] = may(trip, owner)
        side = out["open" if state == "open" else "done"]
        if not can[trip, owner] or photo and photo not in see or len(side) >= SHOWN:
            continue
        side.append({"id": i, "trip": trip, "photo": photo and str(photo), "what": what, "now": now, "by": by and names.get(by), "you": by == user, "state": state, "itself": answered is None, "answered": answered and names.get(answered),
                     "was": (before or {}).get(what) if what in ("title", "description") else None, "at": at.isoformat()})
    titles = {t: pipe.trip(t, viewer=user)["title"] for t in {x["trip"] for v in out.values() for x in v}}
    return {**out, "titles": titles, "takes": pipe.settings.take_changes}


def waiting(conn, user: UUID) -> int:
    """How many suggestions wait on trips of this person, or about their photos and albums."""
    return conn.execute("SELECT count(*) FROM almanac.heard h JOIN almanac.trip t ON t.id = h.trip_id WHERE h.state='open' AND (h.owner_id=%s OR t.source <> 'album' AND %s = ANY(t.members))", (user, user)).fetchone()[0]
