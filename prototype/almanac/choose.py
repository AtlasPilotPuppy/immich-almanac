"""What of a trip goes into its album, and which photos deserve a print.

Two things are put together: how good a photo is (almanac.quality) and what it means (almanac.worth: who is on it, what day it was, what it
expresses, what was going on). A priceless picture gets in however grainy it is, and the best family picture of a trip deserves a print
even if no jury would look at it twice. Free: it uses what is known already. A person's own choice always comes first."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from uuid import UUID

import numpy as np

from almanac import quality, tags, worth
from almanac.context import seconds
from almanac.quality import ask, facts

RULES = worth.RULES["choose"]
VIEWS = {"landscape", "aerial", "place", "stars", "night"}
PEOPLE = {"group", "portrait", "candid"}
OWN = {"family", "friends", "together", "birthday", "celebration"}  # reasons only the person whose photo it is may read


@dataclass
class Photo:
    id: str
    moment: str | None
    kind: str
    quality: float
    by: str                                   # "you", "models" or "server": who judged the quality
    why: list[str] = field(default_factory=list)
    feeling: float | None = None
    said: str | None = None                   # a person's own choice: best, album, keep or out
    vec: np.ndarray | None = None
    cm: tuple[int, int] = (0, 0)              # the largest good print

    @property
    def value(self) -> float:
        return round(worth.album_score(self.quality, self.why, self.feeling), 2)


def album(photos: list[Photo]) -> dict[str, str]:
    """{photo: why it is in}. photos: in the order they were taken."""
    need = lambda p: RULES["album_server"] if p.by == "server" else worth.RULES["album"]
    into: dict[str, str] = {p.id: "yours" for p in photos if p.said in ("album", "best")}
    of = defaultdict(list)
    for p in photos:
        if p.said is None:
            of[p.moment].append(p)
    shown = defaultdict(list)
    for p in photos:
        if p.id in into:
            shown[p.moment].append(p)
    for moment, some in of.items():
        some = sorted(some, key=lambda p: -p.value)
        for p in some:
            if p.value < need(p) or p.kind == "record" and p.quality < worth.RULES["album"]:
                continue
            if any(alike(p.vec, q.vec) for q in shown[moment]):
                continue  # the better one of the same view is in
            into[p.id] = "meaning" if p.quality < need(p) else "good"
            shown[moment].append(p)
        # No occasion is missing from the story, unless there is nothing to show of it.
        best = next((p for p in some if p.kind != "record" and p.value >= RULES["occasion"]), None)
        if not shown[moment] and best and len(some) >= RULES["occasion_photos"]:
            into[best.id] = "occasion"
    return into


def prints(photos: list[Photo], into) -> dict[str, str]:
    """{photo: why it deserves a print}: whatever a person said, whatever is outstanding, and the best of this trip in each group: the people,
    the place and the moment. Best means here: compared with the rest of the trip, not with every photo ever taken."""
    out = {p.id: "yours" for p in photos if p.said == "best"}
    fit = [p for p in photos if p.said in (None, "album") and p.id in into and p.kind != "record" and min(p.cm) >= RULES["print_cm"][1] and max(p.cm) >= RULES["print_cm"][0]]
    out |= {p.id: "outstanding" for p in fit if p.quality >= 8 and p.id not in out}
    order = lambda p: (p.value + worth.points(p.why, p.feeling) / 2, p.feeling or 0, p.quality)
    family = lambda p: p.kind in PEOPLE and ("family" in p.why or "group" in p.why and len(p.why) > 1)
    groups = (("family", family, RULES["print_family"]), ("people", lambda p: p.kind in PEOPLE, RULES["print_quality"]),
              ("place", lambda p: p.kind in VIEWS, RULES["print_quality"]), ("moment", lambda p: p.kind not in VIEWS | PEOPLE | {"detail"}, RULES["print_quality"]))
    for name, belongs, least in groups:
        if name == "people" and "family" in out.values():
            continue  # one picture of people, and family comes first
        best = max((p for p in fit if p.id not in out and belongs(p) and p.quality >= least), key=order, default=None)
        if best:
            out[best.id] = name
    return out


def _whole(x: float | None) -> int | None:
    """As the page rounds a draft before a person sees it."""
    return None if x is None else int(x + 0.5)


def words(conn, members, source: str, ids: list[UUID]) -> dict[str, dict]:
    """{photo: what people said of it}, as far as it counts in a trip of these people: the word of the photo's owner always, that of the
    others on the trip only where they share their libraries, not in an album of several people. What was said last on a photo wins."""
    out: dict[str, dict] = {}
    for a, said in conn.execute(
            """SELECT x.asset::text, x.said FROM (
                 SELECT photos[1] asset, answer said, user_id who, 0 n, answered_at at FROM almanac.quality_task WHERE cardinality(photos)=1 AND photos[1] = ANY(%(ids)s) AND answer ? 'score'
                 UNION ALL SELECT asset_id, said, said_by, 1, said_at FROM almanac.photo_mark WHERE asset_id = ANY(%(ids)s)) x
               LEFT JOIN almanac.moment_asset a ON a.asset_id = x.asset LEFT JOIN almanac.moment m ON m.id = a.moment_id
               WHERE x.who = m.owner_id OR %(source)s <> 'album' AND x.who = ANY(%(members)s) ORDER BY x.n, x.at NULLS FIRST""",
            {"ids": ids, "source": source, "members": list(members)}):
        out[a] = out.get(a, {}) | said
    return out


CHOSEN = {"best": "print", "album": "album"}


def said_first(conn, trip: str, members, source: str, ids: list[UUID]) -> None:
    """For a trip laid out anew: what a person said holds at once, also if nothing else can be found out about the photo."""
    rows = [(CHOSEN.get(w["keep"]), [f"{CHOSEN[w['keep']]}:yours"] if w["keep"] in CHOSEN else [], trip, UUID(a)) for a, w in words(conn, members, source, ids).items() if "keep" in w]
    with conn.cursor() as cur:
        cur.executemany("UPDATE almanac.trip_asset SET chosen=%s, value=0, why=%s WHERE trip_id=%s AND asset_id=%s", rows)


def look(pipe, members, source: str, ids: list[str]) -> dict[str, Photo]:
    """What is known of these photos; those nobody has judged are missing, and go into the album. members: whose trip it is; the album is for all of them."""
    conn, uuids = pipe.conn, [UUID(i) for i in ids]
    said = {str(a): s for a, s in conn.execute("SELECT asset_id, said FROM almanac.quality WHERE measured=%s AND asset_id = ANY(%s)", (quality.VERSION, uuids))}
    where = {str(a): m for a, m in conn.execute("SELECT asset_id, moment_id FROM almanac.moment_asset WHERE asset_id = ANY(%s)", (uuids,))}
    person = words(conn, members, source, uuids)
    models = dict(conn.execute("SELECT photos[1]::text, draft FROM almanac.quality_task WHERE cardinality(photos)=1 AND photos[1] = ANY(%s) AND user_id = ANY(%s) AND draft ? 'score'",
                               (uuids, list(members))).fetchall())
    models |= dict(conn.execute("SELECT asset_id::text, draft FROM almanac.photo_score WHERE draft IS NOT NULL AND asset_id = ANY(%s)", (uuids,)).fetchall())
    why = defaultdict(set)
    for m in members:
        for a, reasons in worth.reasons(pipe, m, uuids).items():
            why[str(a)] |= set(reasons)
    size = {str(a): d for a, d in pipe.db.details(uuids).items()}
    out = {}
    for owner in pipe.db.owners_of(uuids):
        p = pipe.library(owner)
        at = [i for i, a in enumerate(p.rows["id"]) if a in said or a in where]
        want = set(ids)
        at = [i for i in at if p.rows["id"][i] in want]
        if not at or p.vecs is None:
            continue
        faces, shutter = pipe.db.face_counts(owner), pipe.db.shutters(owner, pipe.settings.date_floor)
        try:
            kinds = quality.kinds(p.vecs[at], pipe.tagger.text, np.array([faces.get(p.rows["id"][i], 0) for i in at]),
                                  np.array([seconds(shutter.get(p.rows["id"][i])) or np.nan for i in at], float))[0]
        except RuntimeError:  # no local model here to tell the kinds apart
            kinds = [None] * len(at)
        for i, kind in zip(at, kinds):
            a = p.rows["id"][i]
            you, them = person.get(a, {}), models.get(a, {})
            kind = you.get("kind") or them.get("kind") or kind
            if "keep" not in you and (kind is None or a not in said and not them and "score" not in you):
                continue  # nobody can say yet: it is no reason to leave it out
            kind = kind or "detail"
            craft = quality.technical(p.vecs[i], said[a], kind) if a in said else None
            score, by = (you["score"], "you") if "score" in you else (_whole(them["score"]), "models") if them else (RULES["server"][0] + RULES["server"][1] * (RULES["craft"] if craft is None else craft), "server")
            reasons = why[a] | ({"group"} if worth.crowd(kind, faces.get(a, 0)) else set())
            cm = facts.prints(size.get(a, {}).get("width"), size.get(a, {}).get("height"))
            out[a] = Photo(a, where.get(a), kind, round(float(score), 2), by, [k for k in worth.RULES["reasons"] if k in reasons], you.get("feeling", _whole(them.get("feeling"))),
                           you.get("keep"), p.vecs[i], tuple(cm["hand"]) if cm else (0, 0))
    # A photo that was not sent because it looks like one that was: it is no better than that one.
    sent = defaultdict(list)
    for q in out.values():
        if q.by != "server":
            sent[q.moment].append(q)
    for q in out.values():
        if q.by == "server" and q.said is None and (like := max((s for s in sent[q.moment] if alike(q.vec, s.vec)), key=lambda s: float(q.vec @ s.vec), default=None)):
            q.quality, q.feeling, q.by = round(min(q.quality, like.quality - 0.01), 2), like.feeling, "models"
    return out


def alike(a, b) -> bool:
    return a is not None and b is not None and float(a @ b) >= RULES["alike"]


ALBUM = {"yours": "You chose it", "good": "A good photo", "meaning": "For what it means", "occasion": "The best of its occasion"}
PRINT = {"yours": "You chose it", "outstanding": "Outstanding", "family": "The best family picture of the trip", "people": "The best picture of people on the trip",
         "place": "The best view of the trip", "moment": "The best moment of the trip"}


def page(pipe, user: UUID, trip: str) -> dict:
    """What goes in and what stays out, with the reasons in words. Who somebody is, is only said to the person whose photo it is."""
    rows = pipe.conn.execute("SELECT asset_id, CASE WHEN chosen IS NULL AND value IS NULL THEN 'album' ELSE chosen END, why FROM almanac.trip_asset WHERE trip_id=%s ORDER BY position", (trip,)).fetchall()
    open_ = ask.open_photos(pipe, user, [r[0] for r in rows])
    mine = set(pipe.library(user, vectors=False).rows["id"])
    out = []
    for a, chosen, why in rows:
        if a not in open_:
            continue
        why = why or []
        own = str(a) in mine
        heads = [PRINT["people" if w[6:] == "family" and not own else w[6:]] for w in why if w.startswith("print:") and chosen == "print"] or [ALBUM[w[6:]] for w in why if w.startswith("album:") and chosen]
        out.append({"id": str(a), "chosen": chosen, "why": heads + [worth.RULES["reasons"][w]["says"] for w in why if w in worth.RULES["reasons"] and (w not in OWN or own)]})
    return {"photos": out}


def pick(pipe, user: UUID, owner: UUID, photo: UUID, chosen: str | None) -> None:
    """A person's choice: for every open proposal with this photo where their word counts, and for all updates to come."""
    if chosen not in (None, "album", "print"):
        raise ValueError("unknown choice")
    conn = pipe.conn
    with conn.transaction():
        # The trips where this person's word counts, as in words(). Locked, so that an update that is choosing now waits, or sees it.
        trips = [r[0] for r in conn.execute("SELECT t.id FROM almanac.trip t WHERE t.status='proposed' AND (%s OR t.source <> 'album' AND %s = ANY(t.members)) "
                                            "AND EXISTS (SELECT 1 FROM almanac.trip_asset a WHERE a.trip_id = t.id AND a.asset_id=%s) ORDER BY t.id FOR UPDATE", (user == owner, user, photo))]
        row = conn.execute("SELECT said FROM almanac.photo_mark WHERE asset_id=%s AND said_by=%s", (photo, user)).fetchone()
        tags.mark(pipe, user, owner, photo, {**(row[0] if row else {}), "keep": {"print": "best", "album": "album", None: "keep"}[chosen]})
        conn.execute("UPDATE almanac.trip_asset a SET chosen=%s, value=COALESCE(a.value, 0), why = %s || ARRAY(SELECT w FROM unnest(COALESCE(a.why, '{}')) w WHERE w NOT LIKE 'album:%%' AND w NOT LIKE 'print:%%') "
                     "WHERE a.trip_id = ANY(%s) AND a.asset_id=%s", (chosen, [f"{chosen}:yours"] if chosen else [], trips, photo))


def run(pipe, trips: list[str]) -> int:
    """Choose for these proposals. Trips a person decided on stay as they are."""
    conn = pipe.conn
    rows = conn.execute("SELECT t.id, t.members, t.source, array_agg(a.asset_id::text ORDER BY a.position) FROM almanac.trip t JOIN almanac.trip_asset a ON a.trip_id = t.id "
                        "WHERE t.id = ANY(%s) AND t.status='proposed' GROUP BY t.id", (list(trips),)).fetchall()
    ask.measured(pipe, sorted({a for r in rows for a in r[3]}))  # each photo once
    of = defaultdict(list)
    for tid, members, source, ids in rows:
        of[tuple(sorted(members)), source].append((tid, ids))
    n = 0
    for (members, source), some in of.items():
        known = look(pipe, members, source, sorted({a for _, ids in some for a in ids}))
        every = [UUID(a) for a in known]
        with conn.transaction(), conn.cursor() as cur:
            # Looking took a while: whatever a person approved or chose since stands.
            still = {r[0] for r in conn.execute("SELECT id FROM almanac.trip WHERE id = ANY(%s) AND status='proposed' ORDER BY id FOR UPDATE", ([tid for tid, _ in some],))}
            said = words(conn, members, source, every)
            for a, p in known.items():
                p.said = said.get(a, {}).get("keep")
            for tid, ids in some:
                if tid not in still:
                    continue
                photos = [known[a] for a in ids if a in known]
                into = album(photos)
                top = prints(photos, into)
                cur.executemany("UPDATE almanac.trip_asset SET chosen=%s, value=%s, why=%s WHERE trip_id=%s AND asset_id=%s", [
                    ("print" if p.id in top else "album" if p.id in into else None, p.value,
                     [*([f"print:{top[p.id]}"] if p.id in top else []), *([f"album:{into[p.id]}"] if p.id in into else []), *p.why], tid, UUID(p.id)) for p in photos])
                n += len(into)
    return n
