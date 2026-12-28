"""Tags to look through and correct: what the models saw on each occasion, and what the server thinks of each photo. A person's word
stands above both, and every later run follows it. Nothing here leaves the server."""
from __future__ import annotations

from collections import defaultdict
from uuid import UUID

import numpy as np
from psycopg.types.json import Jsonb

from almanac import detect, quality, taxonomy, worth
from almanac.context import seconds
from almanac.quality import ask

PAGE = 6                      # occasions at a time
LOW, ENOUGH = 12, 30          # a photo among the softest so many percent of its kind may be soft; of fewer photos nothing is said
DARK, BRIGHT, BURNT = 0.18, 0.8, 0.12


def kinds(pipe, owner: UUID) -> dict[str, str]:
    """{photo: the kind of photo it looks like}, or what a person said it is."""
    p = pipe.library(owner)
    if p.kinds is None:
        ids, faces, shutter = p.rows["id"], pipe.db.face_counts(owner), pipe.db.shutters(owner, pipe.settings.date_floor)
        found = quality.kinds(p.vecs, pipe.tagger.text, np.array([faces.get(i, 0) for i in ids]), np.array([seconds(shutter.get(i)) or np.nan for i in ids], float))[0] if len(p) and p.vecs is not None else []
        p.kinds = {i: k for i, k, v in zip(ids, found, p.vecs if p.vecs is not None else ()) if v.any()}
    return p.kinds | {a: said["kind"] for a, said in p.marks.items() if "kind" in said}


def _softest(pipe, known: dict[str, str]) -> dict[str, float]:
    """{kind: below this sharpness a photo is among the softest}, from all photos measured so far."""
    scores = defaultdict(list)
    for a, said in pipe.conn.execute("SELECT asset_id::text, said FROM almanac.quality WHERE measured=%s", (quality.VERSION,)):
        if a in known and (f := quality.focus(known[a], said)) is not None:
            scores[known[a]].append(f)
    return {k: float(np.percentile(v, LOW)) for k, v in scores.items() if len(v) >= ENOUGH}


def guess(kind: str | None, said: dict | None, softest: dict[str, float]) -> dict:
    """The server's own quality tags, as words. What it cannot say is not there."""
    if kind is None or said is None:
        return {}
    out, f = {}, quality.focus(kind, said)
    if f is not None and kind in softest:
        out["focus"] = "soft" if f < softest[kind] else "sharp"
    if quality.KINDS[kind]["focus"] != "none" and kind != "night":
        out["light"] = "dark" if said["light"] < DARK else "bright" if said["light"] > BRIGHT or said["white"] > BURNT else "good"
    return out


def _still_shown(conn, moment: str) -> set[str]:
    """Whose answers were made only from photos the set still shows, a person's too."""
    return {r[0] for r in conn.execute("SELECT source FROM almanac.answer WHERE moment_id=%s AND cardinality(photos) > 0 AND photos <@ ARRAY(SELECT asset_id FROM almanac.moment_asset WHERE moment_id=%s AND left_out IS NULL)",
                                       (moment, moment))}


def page(pipe, user: UUID, trip: str, skip: int = 0, unsure: bool = False, members=(), looks: bool = False, order: str = "time", only: str | None = None) -> dict:
    """The occasions of a trip in time order (or order "moment": what mattered most first; "~" behind it turns the order round), as far as this person can open every photo in them. Whether they may see the trip is for
    the caller to check. unsure: only those where the models did not agree on what was done. only: just this occasion. members: who was on
    it. looks: this person only looks, through an album or as a guest. Then, and on photos of somebody who is no member, they get no words
    that only others have: neither added tags nor the sentences of the models."""
    conn, open_ = pipe.conn, pipe.settings.open_words
    rows = conn.execute("SELECT m.id, m.owner_id, m.context, to_char(m.starts_at AT TIME ZONE 'UTC', 'FMDay, FMDD FMMonth, HH24:MI') FROM almanac.moment m JOIN almanac.trip_moment x ON x.moment_id = m.id "
                        "WHERE x.trip_id=%(t)s AND (%(only)s::text IS NULL OR m.id=%(only)s) AND EXISTS (SELECT 1 FROM almanac.moment_asset a WHERE a.moment_id = m.id AND a.left_out IS NULL) ORDER BY m.starts_at, m.id", {"t": trip, "only": only}).fetchall()
    can, said = pipe.viewable(user, [r[0] for r in rows]), {}
    rows = [r for r in rows if r[0] in can]
    theirs, may = {r[0]: open_ or r[1] in members and not looks for r in rows}, {}
    for o in {r[1] for r in rows}:
        may[o] = taxonomy.vocabulary(pipe.words(o) if open_ or o in members and not looks else pipe.own([user])[0])
    mine = taxonomy.vocabulary(pipe.own([user])[0])
    for m, o, *_ in rows:
        shown = None if theirs[m] else _still_shown(conn, m)
        said[m] = {who: {f: v if f in ("seen", "best") else [k for k in (v if isinstance(v, list) else [v]) if k in may[o].get(f, ())] for f, v in a.items() if theirs[m] or f != "seen"}
                   for who, a in detect.current(conn, m).items() if shown is None or who in shown}
    split = {m for m, a in said.items() if a and "person" not in a and (not (now := detect.labels(a).get("activity", {})).get("yes") or now.get("maybe"))}
    total, rows = len(rows), [r for r in rows if not unsure or r[0] in split]
    if order == "time~":
        rows = rows[::-1]
    elif order in ("moment", "moment~"):
        weight = dict(conn.execute("SELECT m, max(c.weight) FROM almanac.caption c, unnest(c.moments) m WHERE c.kind='occasion' AND m = ANY(%s) GROUP BY 1", ([r[0] for r in rows],)).fetchall())
        rows = sorted(rows, key=lambda r: float(weight.get(r[0]) or 0) * (1 if order == "moment~" else -1))
    here = rows[skip:skip + PAGE]
    photos = defaultdict(list)
    for m, a, behind in conn.execute("SELECT moment_id, asset_id, behind FROM almanac.moment_asset WHERE moment_id = ANY(%s) AND left_out IS NULL ORDER BY position", ([r[0] for r in here],)):
        photos[m].append((a, behind))
    open_ = ask.open_photos(pipe, user, [a for v in photos.values() for a, _ in v])
    known = {k: v for o in sorted({r[1] for r in here}) for k, v in kinds(pipe, o).items()}
    mine_said = dict(conn.execute("SELECT asset_id, said FROM almanac.photo_mark WHERE said_by=%s AND asset_id = ANY(%s)", (user, list(open_))).fetchall())
    measured, softest = ask.measured(pipe, [a for v in photos.values() for a, _ in v if a in open_]), None
    softest, craft = _softest(pipe, known), ask.technical(pipe, measured, known)
    out = []
    for m, owner, context, at in here:
        lib = pipe.library(owner)
        there = {a for a, _ in photos[m] if a in open_}
        raw = {UUID(x) for x, f in lib.finished().items() if f}
        frames = defaultdict(list)
        for a, behind in photos[m]:
            if a in there and a not in raw:
                frames[behind if behind in there else a].append(str(a))
        answers = said[m]
        person = answers.get("person")
        by = defaultdict(list)
        for who, a in answers.items():
            for f, v in a.items():
                if f not in ("seen", "best"):
                    for k in dict.fromkeys(v if isinstance(v, list) else [v]):
                        by[f, k].append(who)
        yes = {(f, k) for f, v in detect.labels(answers).items() for k in v["yes"]}
        out.append({"id": m, "owner": str(owner), "at": at, "towns": context.get("towns", []), "typed": person is not None, "change": theirs[m],
                    "closed": sorted(f"{f}:{k}" for f, v in mine.items() for k in v - may[owner].get(f, set())),  # tags of this person that may not go on it
                    "tags": [{"list": f, "key": k, "by": [w for w in who if w != "person"], "on": (f, k) in yes} for (f, k), who in by.items()],
                    "asked": len(answers.keys() - {"person"}), "seen": [[w, a["seen"]] for w, a in answers.items() if a.get("seen")],
                    "photos": [{"id": str(top), "frames": sorted(frames[top], key=lambda a: a != str(top)), "kind": known.get(str(top)), "print": str(top) in lib.prints,
                                "guess": guess(known.get(str(top)), measured.get(str(top)), softest), "technical": craft.get(str(top)), "said": lib.marks.get(str(top), {}) | mine_said.get(top, {})}
                               for top in (a for a, _ in photos[m]) if top in frames]})
    return {"sets": out, "all": total, "found": len(rows), "unsure": len(split), "skip": skip, "page": PAGE}


def correct(pipe, moment: str, labels: dict | None) -> None:
    """A person's tags for an occasion, instead of what the models said. None: back to the models."""
    conn = pipe.conn
    if labels is None:
        conn.execute("DELETE FROM almanac.answer WHERE moment_id=%s AND source='person'", (moment,))
        return
    owner = conn.execute("SELECT owner_id FROM almanac.moment WHERE id=%s", (moment,)).fetchone()[0]
    may = taxonomy.vocabulary(pipe.words(owner))
    if not labels or not all(f in may and isinstance(v, list) and len(v) <= 20 and all(isinstance(k, str) and k in may[f] for k in v) for f, v in labels.items()):
        raise ValueError("unknown tag")
    before = conn.execute("SELECT answer FROM almanac.answer WHERE moment_id=%s AND source='person'", (moment,)).fetchone()
    said = {**{f: [k for k in v if k in may[f]] for f, v in (before[0] if before else {}).items() if f in may and isinstance(v, list)}, **{f: list(dict.fromkeys(v)) for f, v in labels.items()}}
    if not any(said.values()) and not detect.current(conn, moment).keys() - {"person"}:
        return correct(pipe, moment, None)  # no tag, and no model to say no to: kept, it would only stop the models from ever being asked
    conn.execute("INSERT INTO almanac.answer (moment_id, source, answer, photos) VALUES (%s,'person',%s, ARRAY(SELECT asset_id FROM almanac.moment_asset WHERE moment_id=%s AND left_out IS NULL)) "
                 "ON CONFLICT (moment_id, source) DO UPDATE SET answer=excluded.answer, photos=excluded.photos, created_at=now()", (moment, Jsonb(said), moment))


def mark(pipe, user: UUID, owner: UUID, asset: UUID, said: dict | None) -> None:
    """A person's word on one photo; None takes it back. The next run chooses frames and albums by it."""
    conn = pipe.conn
    if said is not None:
        fine = isinstance(said, dict) and all(k == "kind" and v in quality.KINDS or k == "top" and v is True or k == "print" and v is False or k in ("score", "feeling") and ask.points(v) or k == "reasons" and isinstance(v, dict) and v and all(x in worth.RULES["reasons"] and type(y) is bool for x, y in v.items()) or k in quality.QUESTIONS and v in quality.QUESTIONS[k]["options"] for k, v in said.items())
        if not said or not fine:
            raise ValueError("unknown answer")
    with conn.transaction():
        if said:  # the page shows what others said too: that stays theirs
            own, theirs = {}, {}
            for by, x in conn.execute("SELECT said_by, said FROM almanac.photo_mark WHERE asset_id=%s ORDER BY said_by = %s, said_at", (asset, owner)):
                own, theirs = (x, theirs) if by == user else (own, theirs | x)
            said = {k: v for k, v in said.items() if k in own or theirs.get(k) != v or k == "keep" and user == owner}  # what others want in or out does not count everywhere
        if said and said.get("top"):  # one frame of a picture: the others are not on top any more
            row = conn.execute("SELECT moment_id, COALESCE(behind, asset_id) FROM almanac.moment_asset WHERE asset_id=%s", (asset,)).fetchone()
            conn.execute("UPDATE almanac.photo_mark SET said = said - 'top' WHERE asset_id IN (SELECT asset_id FROM almanac.moment_asset WHERE moment_id=%s AND %s IN (behind, asset_id)) AND asset_id <> %s AND said_by=%s", (*row, asset, user))
            conn.execute("DELETE FROM almanac.photo_mark WHERE said = '{}'")
        if not said:
            conn.execute("DELETE FROM almanac.photo_mark WHERE asset_id=%s AND said_by=%s", (asset, user))
        else:
            conn.execute("INSERT INTO almanac.photo_mark (asset_id, said, said_by) VALUES (%s,%s,%s) ON CONFLICT (asset_id, said_by) DO UPDATE SET said=excluded.said, said_at=now()",
                         (asset, Jsonb(said), user))
    pipe.reread_marks(owner)
