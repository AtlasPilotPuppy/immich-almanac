"""Why a photo of a trip stayed out, and which one is in instead: worked out from what the choice was made from whenever the page asks, so it is
right after every choice a person makes, and nothing has to be chosen again for it. And taking another photo in place of the one that is in."""
from __future__ import annotations

from collections import defaultdict
from uuid import UUID

import numpy as np

from almanac import choose, tags, worth


def lost(rows: list[dict], vecs: dict[str, np.ndarray]) -> dict[str, dict]:
    """{photo that stays out: {"why", "to"}}. rows: {"id", "moment", "in", "said", "kind", "quality", "by", "value"}, vecs: how those of one moment look.
    why: "guest" (somebody without an account sent it, and nobody took it in yet), "you" (a person said so), "line" (not good enough for the album), "paper" (a sign or a paper), "better" (one of the same view is in), or
    "again": nothing speaks against it any more since somebody changed a score or a choice. to: the one of the same view that is in, if there is one."""
    of, out = defaultdict(list), {}
    for r in rows:
        if r["in"] and r["id"] in vecs:
            of[r["moment"]].append(r["id"])
    for r in rows:
        if r["in"]:
            continue
        there, to = of[r["moment"]] if r["moment"] and r["id"] in vecs else [], None
        if there:
            like = np.stack([vecs[a] for a in there]) @ vecs[r["id"]]
            to = there[int(like.argmax())] if like.max() >= choose.RULES["alike"] else None
        need = choose.RULES["album_server"] if r["by"] == "server" else worth.RULES["album"]
        why = "guest" if r.get("waits") else "you" if r["said"] else "line" if round(r["value"] or 0, 4) < need else "paper" if r["kind"] == "record" and (r["quality"] or 0) < worth.RULES["album"] else "better" if to else "again"
        out[r["id"]] = {"why": why, "to": to}
    return out


def frames(pipe, ids: list[UUID]) -> dict[str, list[UUID]]:
    """{photo: the other frames of the same shot}, without RAW files that have a finished picture: nobody chooses between those."""
    out, raw = defaultdict(list), {}
    for a, behind, owner in pipe.conn.execute("SELECT a.asset_id, a.behind, m.owner_id FROM almanac.moment_asset a JOIN almanac.moment m ON m.id = a.moment_id WHERE a.behind = ANY(%s) AND a.left_out IS NULL ORDER BY a.position", (ids,)).fetchall():
        if owner not in raw:
            raw[owner] = {x for x, f in pipe.library(owner, vectors=False).finished().items() if f}
        if str(a) not in raw[owner]:
            out[str(behind)].append(a)
    return out


def itself(conn, ids: list[UUID]) -> set[UUID]:
    """Those a model looked at. The others have no score of their own: it is taken from one that looks the same."""
    return {a for a, in conn.execute("SELECT asset_id FROM almanac.photo_score WHERE draft IS NOT NULL AND asset_id = ANY(%s) UNION "
                                     "SELECT photos[1] FROM almanac.quality_task WHERE cardinality(photos)=1 AND photos[1] = ANY(%s) AND draft ? 'score'", (ids, ids))}


def swap(pipe, user: UUID, trip: str, photo: UUID, instead: UUID, owner: UUID, whose: UUID) -> None:
    """Take `instead` where `photo` is in the album. owner: of `instead`; whose: of `photo`. Another frame of the same shot stands for it everywhere from
    now on; another photo gets its place, and this one is out."""
    conn = pipe.conn
    with conn.transaction():
        conn.execute("SELECT 1 FROM almanac.trip WHERE id=%s FOR UPDATE", (trip,))
        row = conn.execute("SELECT chosen FROM almanac.trip_asset WHERE trip_id=%s AND asset_id=%s", (trip, photo)).fetchone()
        if not row or not row[0]:
            raise ValueError("this photo is not in the album any more: please load the page again")
        frame = conn.execute("SELECT moment_id FROM almanac.moment_asset WHERE asset_id=%s AND behind=%s AND left_out IS NULL", (instead, photo)).fetchone()
        if not frame:
            if photo == instead or not conn.execute("SELECT 1 FROM almanac.trip_asset WHERE trip_id=%s AND asset_id=%s", (trip, instead)).fetchone():
                raise ValueError("not a photo of this trip")
            choose.pick(pipe, user, owner, instead, row[0])
            choose.pick(pipe, user, whose, photo, None)
            return
        mine = lambda a: (conn.execute("SELECT said FROM almanac.photo_mark WHERE asset_id=%s AND said_by=%s", (a, user)).fetchone() or ({},))[0]
        said = mine(photo)
        tags.mark(pipe, user, owner, instead, {**{k: v for k, v in mine(instead).items() if k != "keep"}, "top": True, **{k: said[k] for k in ("keep", "print") if k in said}})
        if not pipe._marks(owner).get(str(instead), {}).get("top"):
            raise ValueError("whoever took these photos chose another frame of this shot")
        # At once, and not only when the photos are sorted the next time.
        conn.execute("UPDATE almanac.moment_asset SET behind = CASE WHEN asset_id=%(new)s THEN NULL ELSE %(new)s END WHERE moment_id=%(m)s AND (behind=%(old)s OR asset_id=%(old)s)", {"new": instead, "old": photo, "m": frame[0]})
        conn.execute("UPDATE almanac.trip_asset a SET asset_id=%s WHERE a.asset_id=%s AND NOT EXISTS (SELECT 1 FROM almanac.trip_asset b WHERE b.trip_id = a.trip_id AND b.asset_id=%s)", (instead, photo, instead))
        conn.execute("UPDATE almanac.trip SET cover = array_replace(cover, %s, %s) WHERE %s = ANY(cover)", (photo, instead, photo))
    if lib := pipe._libraries.get(owner):
        lib.behind = {str(a): str(b) for a, b in conn.execute("SELECT asset_id, behind FROM almanac.moment_asset JOIN almanac.moment m ON m.id = moment_id WHERE m.owner_id=%s AND behind IS NOT NULL", (owner,))}
