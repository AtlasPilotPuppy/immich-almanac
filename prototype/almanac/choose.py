"""What of a trip goes into its album, and which photos deserve a print.

Two things are put together: how good a photo is (almanac.quality) and what it means (almanac.worth: who is on it, what day it was, what it
expresses, what was going on). A priceless picture gets in however grainy it is, and the best family picture of a trip deserves a print
even if no jury would look at it twice. Free: it uses what is known already. A person's own choice always comes first."""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import timedelta
from math import log2
from uuid import UUID

import numpy as np
from psycopg.types.json import Jsonb

from almanac import captions, detect, left, quality, tags, taxonomy, worth
from almanac.context import seconds
from almanac.moments.chapters import MATTERS
from almanac.moments import describe, segment
from almanac.moments.timeline import km
from almanac.quality import ask, facts

RULES = worth.RULES["choose"]
CLOSE = timedelta(minutes=10)  # two people at one event seldom take their first and last photo together
COVER = 25  # photos that a trip is shown by
VIEWS = {"landscape", "aerial", "place", "stars", "night"}
PEOPLE = {"group", "portrait", "candid"}
STILL = VIEWS - {"aerial"} | {"detail", "food", "record"}  # nobody does anything in these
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
    raw: float | None = None                  # the quality before it was rounded
    craft: float | None = None                # how well it is made, measured here
    scenic: bool = True                       # for a view: not the inside of a room
    occasion: str | None = None               # what was written about together, or else its moment
    weight: float = 0                         # how much that occasion matters, 0 to 3
    doing: str | None = None                  # what the trip was about, if this photo shows it
    owner: str | None = None
    no_print: bool = False                    # a person took it out of the prints
    marked: dict = field(default_factory=dict)  # {reason: whether it holds}, by a person
    was: dict = field(default_factory=dict)   # kind, weight and reasons without a person's word, to go back to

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


def beauty(p: Photo) -> float:
    """How good it looks, finer than its whole score: many photos of a trip have the same one."""
    return (p.quality if p.raw is None else p.raw) + 0.4 * ((RULES["craft"] if p.craft is None else p.craft) - RULES["craft"])


def telling(p: Photo) -> float:
    """How well it tells of the people and the moment."""
    return beauty(p) + 0.3 * ((5 if p.feeling is None else p.feeling) - 5) + worth.points([k for k in p.why if k in ("group", "family", "friends", "together", "birthday")]) / 2


def thrill(p: Photo) -> float:
    """How well it shows what somebody did: the leap before the group picture beside it."""
    return beauty(p) + 0.3 * ((5 if p.feeling is None else p.feeling) - 5) + (1 if p.kind == "action" else 0.3 if p.kind in PEOPLE else 0)


def prints(photos: list[Photo], into, days: int = 1, led: bool = False) -> dict[str, str]:
    """{photo: why it deserves a print}: whatever a person said, whatever is outstanding, the best of each big occasion, of
    what the trip was about, and the best of this trip in each group: the people, the views and the moment. Best means here: compared with the rest of the trip, not with every photo ever
    taken. A view is judged by how it looks alone: what it means to somebody makes no view. led: the trip was mostly about its activities."""
    out = {p.id: "yours" for p in photos if p.said == "best"}
    least = RULES["big"][-1][0]

    def paper(p) -> bool:
        long, short_ = RULES["print_small" if p.weight >= least else "print_cm"]
        return min(p.cm) >= short_ and max(p.cm) >= long
    # A sign is a paper, unless it was the proposal: then it is what the day was about.
    fit = [p for p in photos if p.said in (None, "album") and not p.no_print and p.id in into and paper(p) and (p.kind != "record" or p.weight >= MATTERS and (p.feeling or 0) >= 7)]
    out |= {p.id: "outstanding" for p in fit if p.quality >= 8 and p.id not in out}
    taken = [p for p in photos if p.id in out]

    def add(some, order, name) -> bool:
        """The best of some, unless it is in already or looks like one that is."""
        for p in sorted(some, key=order, reverse=True):
            if p.id in out:
                return True
            if not any(alike(p.vec, q.vec, RULES["print_apart" if p.occasion == q.occasion else "alike"]) for q in taken):
                out[p.id] = name
                taken.append(p)
                return True
        return False
    big = defaultdict(list)
    for p in fit:
        if p.weight >= least and p.quality >= RULES["print_family"]:
            big[p.occasion].append(p)
    for some in sorted(big.values(), key=lambda v: -v[0].weight):  # one of the people, one of what was going on
        people, before = [p for p in some if p.kind in PEOPLE], len(taken)
        most = next(n for w, n in RULES["big"] if some[0].weight >= w) + (len(some) // RULES["big_more"] if some[0].weight >= MATTERS else 0)
        if most == 1:
            add([p for p in some if p.scenic and beauty(p) >= RULES["print_quality"]], telling, "highlight")
            continue
        add(people, telling, "highlight")
        add([p for p in some if p.kind not in PEOPLE and p.scenic and (not people or beauty(p) >= RULES["print_quality"])], beauty, "highlight")
        while len(taken) - before < most and add([p for p in some if p.id not in out and p.scenic and p.quality >= RULES["print_quality"]], telling, "highlight"):
            pass
    good, felt = RULES["standout"]
    for p in sorted((p for p in fit if p.quality >= good and (p.feeling or 0) >= felt), key=telling, reverse=True):
        if not any(q.occasion == p.occasion for q in taken):
            add([p], telling, "standout")
    does = defaultdict(list)
    for p in fit:
        if p.doing and p.kind not in STILL and beauty(p) >= RULES["print_quality"]:
            does[p.doing].append(p)
    most = {a: min(RULES["each_doing"], len({p.occasion for p in v}) + any(p.weight >= MATTERS for p in v)) for a, v in does.items()}
    room = RULES["doing"][0] + days // RULES["doing"][1]
    for n in range(RULES["each_doing"]):  # the best of each activity first, then a second of each
        for a in sorted(does, key=lambda a: (-max(p.weight for p in does[a]), -max(map(thrill, does[a])), a)):
            if n < most[a] and sum(p.doing is not None for p in taken) < room and sum(p.doing == a for p in taken) <= n:
                add([p for p in does[a] if p.id not in out], thrill, f"doing:{a}")
    kinds = {p.id: p for p in fit}
    has = lambda belongs: any(a in kinds and belongs(kinds[a]) for a in out)
    family = lambda p: p.kind in PEOPLE and ("family" in p.why or "group" in p.why and len(p.why) > 1)
    if not has(family):
        add([p for p in fit if family(p) and p.quality >= RULES["print_family"]], telling, "family")
    if not has(lambda p: p.kind in PEOPLE):
        add([p for p in fit if p.kind in PEOPLE and p.quality >= RULES["print_quality"]], telling, "people")
    if not has(lambda p: p.kind not in VIEWS | PEOPLE | {"detail"}):
        add([p for p in fit if p.kind not in VIEWS | PEOPLE | {"detail"} and p.quality >= RULES["print_quality"]], telling, "moment")
    look = lambda p: beauty(p) + (0.5 if p.kind != "place" else 0)
    left = sorted((p for p in fit if p.kind in VIEWS and p.scenic and p.quality >= RULES["print_quality"]), key=look, reverse=True)
    seen = {p.occasion for p in taken if p.kind in VIEWS and p.id in kinds}
    views = min(RULES["views"], 1 + days // RULES["view_days"])
    for _ in range((views + 1) // 2 - len(seen) if led else views - len(seen)):  # each from another occasion
        left = [p for p in left if p.occasion not in seen and p.id not in out]
        if not left or not add(left, look, "place"):
            break
        seen.add(taken[-1].occasion)
    return out


def nearly(photos: list[Photo], into, top) -> set[str]:
    """The photos that just missed being a print: the next ones of each big occasion, and any that moves people. For a person to decide."""
    of, taken = defaultdict(list), [p for p in photos if p.id in top]
    for p in photos:
        if p.id in into and p.id not in top and p.said is None and not p.no_print and (p.weight >= RULES["big"][-1][0] or p.quality >= 6 and (p.feeling or 0) >= RULES["standout"][1]):
            of[p.occasion].append(p)
    out = set()
    for some in of.values():
        mine: list[Photo] = []
        for p in sorted(some, key=telling, reverse=True):
            if len(mine) < RULES["near"] and not any(alike(p.vec, q.vec, RULES["print_apart"]) for q in [*taken, *mine] if q.occasion == p.occasion):
                mine.append(p)
        out |= {p.id for p in mine}
    return out


def led(photos: list[Photo], went) -> bool:
    """Whether a trip was mostly about its activities."""
    every = {p.occasion for p in photos if p.kind != "record"}
    return sum(o in went for o in every) >= RULES["led"] * max(1, len(every))


def size(days: int, part: bool) -> int:
    """How many photos an album has by itself."""
    return min(RULES["most"], RULES["part_day" if part else "album_day"] * max(1, days))


def short(photos: list[Photo], into, first, most: int) -> set[str]:
    """The album at its size: what a person chose and what stands for the trip, then the best, with more from big occasions than from small
    ones and something from as many as fit."""
    out = {a for a, why in into.items() if why == "yours"} | {a for a in first if a in into}
    left = [p for p in photos if p.id in into and p.id not in out]
    of, n = Counter(p.occasion for p in photos if p.id in out), Counter(p.occasion for p in photos if p.id in into)
    # A second photo of one occasion counts less than the first of another. Of a big one less so, and still less if it went on for hours.
    room = {p.id: (1 + p.weight / 6) * (1 + (log2(max(1, n[p.occasion] / RULES["big_more"])) if p.weight >= MATTERS else 0)) for p in left}
    base = {p.id: p.value + p.weight + thrill(p) / 10 for p in left}
    while left and len(out) < most:
        best = max(left, key=lambda p: base[p.id] - of[p.occasion] / room[p.id])
        left.remove(best)
        out.add(best.id)
        of[best.occasion] += 1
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
                 UNION ALL SELECT asset_id, said, said_by, 1, said_at FROM almanac.photo_mark WHERE asset_id = ANY(%(ids)s)
                 -- What a guest sent stays out until somebody takes it in, whoever that is.
                 UNION ALL SELECT asset_id, '{"keep": "keep"}', owner_id, -1, at FROM almanac.late_photo WHERE waits AND asset_id = ANY(%(ids)s)) x
               LEFT JOIN almanac.moment_asset a ON a.asset_id = x.asset LEFT JOIN almanac.moment m ON m.id = a.moment_id
               WHERE x.who = m.owner_id OR %(source)s <> 'album' AND x.who = ANY(%(members)s) ORDER BY x.n, x.at NULLS FIRST""",
            {"ids": ids, "source": source, "members": list(members)}):
        before = out.get(a, {})
        out[a] = before | said | ({"reasons": before.get("reasons", {}) | said["reasons"]} if "reasons" in said else {})
    return out


CHOSEN = {"best": "print", "album": "album"}


def _first(keep: dict, photo: str) -> dict:
    """The choice for a photo when nobody knows more than what a person said of it, if anybody did."""
    into = CHOSEN.get(keep.get(photo))
    return {"chosen": into, "value": 0, "why": [f"{into}:yours"] if into else []} if photo in keep else {"chosen": None, "value": None, "why": None}


def said_first(conn, trip: str, members, source: str, ids: list[UUID]) -> None:
    """For a trip laid out anew: what a person said holds at once, also if nothing else can be found out about the photo."""
    rows = [(w["chosen"], w["why"], trip, UUID(a)) for a, w in ((a, _first({a: w["keep"]}, a)) for a, w in words(conn, members, source, ids).items() if "keep" in w)]
    with conn.cursor() as cur:
        cur.executemany("UPDATE almanac.trip_asset SET chosen=%s, value=0, why=%s, short=short OR %s WHERE trip_id=%s AND asset_id=%s", [(into, why, into is not None, *at) for into, why, *at in rows])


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
        here = [p.rows["id"][i] for i in at]
        faces, shutter = pipe.db.face_counts(owner, here), pipe.db.shutters(owner, pipe.settings.date_floor, here)
        try:
            kinds = quality.kinds(p.vecs[at], pipe.tagger.text, np.array([faces.get(p.rows["id"][i], 0) for i in at]),
                                  np.array([seconds(shutter.get(p.rows["id"][i])) or np.nan for i in at], float))[0]
        except RuntimeError:  # no local model here to tell the kinds apart
            kinds = [None] * len(at)
        for i, kind in zip(at, kinds):
            a = p.rows["id"][i]
            you, them = person.get(a, {}), models.get(a, {})
            alone = them.get("kind") or kind
            kind = you.get("kind") or alone
            if "keep" not in you and (kind is None or a not in said and not them and "score" not in you):
                continue  # nobody can say yet: it is no reason to leave it out
            kind = kind or "detail"
            craft = quality.technical(p.vecs[i], said[a], kind) if a in said else None
            raw = you.get("score", them.get("score"))
            score, by = (you["score"], "you") if "score" in you else (_whole(them["score"]), "models") if them else (RULES["server"][0] + RULES["server"][1] * (RULES["craft"] if craft is None else craft), "server")
            reasons = why[a] | ({"group"} if worth.crowd(kind, faces.get(a, 0)) else set())
            cm = facts.prints(size.get(a, {}).get("width"), size.get(a, {}).get("height"))
            out[a] = Photo(a, where.get(a), kind, round(float(score), 2), by, [k for k in worth.RULES["reasons"] if k in reasons], you.get("feeling", _whole(them.get("feeling"))),
                           you.get("keep"), p.vecs[i], tuple(cm["hand"]) if cm else (0, 0),
                           raw=None if raw is None else float(raw), craft=craft, occasion=where.get(a), owner=str(owner), no_print=you.get("print") is False,
                           marked=you.get("reasons", {}), was={"kind": alone or kind})
    views = [q for q in out.values() if q.kind in VIEWS and q.vec is not None]
    try:
        fine = scenic(np.array([q.vec for q in views]), pipe.tagger.text) if views else []
    except RuntimeError:
        fine = [True] * len(views)
    for q, ok in zip(views, fine):
        q.scenic = bool(ok)
    # A photo that was not sent because it looks like one that was: it is no better than that one.
    sent = defaultdict(list)
    for q in out.values():
        if q.by != "server":
            sent[q.moment].append(q)
    for q in out.values():
        if q.by == "server" and q.said is None and (like := max((s for s in sent[q.moment] if alike(q.vec, s.vec)), key=lambda s: float(q.vec @ s.vec), default=None)):
            q.quality, q.feeling, q.by = round(min(q.quality, like.quality - 0.01), 2), like.feeling, "models"
    return out


def alike(a, b, least: float = RULES["alike"]) -> bool:
    return a is not None and b is not None and float(a @ b) >= least


def scenic(vecs: np.ndarray, text) -> np.ndarray:
    """Whether each looks more like a view than like a room or things in it."""
    like = np.exp(100 * (vecs @ text([*RULES["scenic"], *RULES["plain"]]).T - 0.3))
    n = len(RULES["scenic"])
    return like[:, :n].sum(1) >= like[:, n:].sum(1)


ALBUM = {"yours": "You chose it", "good": "A good photo", "meaning": "For what it means", "occasion": "The best of its occasion", "there": "In the album already, which only grows until the trip is over"}
PRINT = {"yours": "You chose it", "outstanding": "Outstanding", "highlight": "The best of a big occasion", "standout": "A moment to remember", "family": "The best family picture of the trip", "people": "The best picture of people on the trip",
         "place": "One of the best views of the trip", "moment": "The best moment of the trip"}


def printed(why: str, own: bool) -> str:
    if why.startswith("doing:"):
        name = taxonomy.names().get(why[6:])
        return f"The best of the trip: {describe.short(why[6:], {})}" if name else "The best of what the trip was about"
    return PRINT["people" if why == "family" and not own else why]


def shown(p: Photo, near: bool = False) -> dict:
    """What the choice was made from, kept beside it: for the page, and for what is written back to Immich."""
    return {"kind": p.kind, "quality": p.quality, "raw": p.raw, "feeling": p.feeling, "craft": None if p.craft is None else round(p.craft, 1), "by": p.by, "owner": p.owner, "occasion": p.occasion, "weight": round(p.weight, 2),
            "doing": p.doing, "cm": list(p.cm), "near": near, "was": p.was}


SEEN = ("kind", "quality", "feeling", "by", "weight", "occasion", "doing", "near")


def page(pipe, user: UUID, trip: str) -> dict:
    """What goes in and what stays out, with the reasons in words. Who somebody is, is only said to the person whose photo it is."""
    rows = pipe.conn.execute("SELECT asset_id, CASE WHEN (chosen IS NOT NULL OR value IS NULL) AND NOT short THEN 'more' WHEN value IS NULL AND chosen IS NULL THEN 'album' ELSE chosen END, why, value, facts "
                             "FROM almanac.trip_asset WHERE trip_id=%s ORDER BY position", (trip,)).fetchall()
    ids = [r[0] for r in rows]
    more = left.frames(pipe, ids)
    open_ = ask.open_photos(pipe, user, [*ids, *(a for v in more.values() for a in v)])
    rows = [r for r in rows if r[0] in open_]
    ids, mine = [r[0] for r in rows], set(pipe.library(user, vectors=False).rows["id"])
    names, own_score, out = taxonomy.names(), left.itself(pipe.conn, ids), []
    lost = _lost(pipe, trip, rows)
    sent = {str(a): (name, waits) for a, name, waits in pipe.conn.execute("SELECT p.asset_id, g.name, p.waits FROM almanac.late_photo p JOIN almanac.guest_link g ON g.id = p.guest WHERE p.asset_id = ANY(%s)", (ids,))}
    for a, chosen, why, value, facts_ in rows:
        why, facts_ = why or [], facts_ or {}
        own = str(a) in mine
        heads = [printed(w[6:], own) for w in why if w.startswith("print:") and chosen == "print"] or [ALBUM[w[6:]] for w in why if w.startswith("album:") and chosen]
        reasons = [w for w in why if w in worth.RULES["reasons"] and (w not in OWN or own)]
        out.append({"id": str(a), "chosen": chosen, "why": heads + [worth.RULES["reasons"][w]["says"] for w in reasons], "marks": reasons, "value": None if value is None else round(value, 1),
                    **{k: v for k in SEEN if (v := facts_.get(k))}, "doing": describe.short(facts_["doing"], {}) if facts_.get("doing") in names else None,
                    **({"by": "like"} if facts_.get("by") == "models" and a not in own_score else {}), **({"lost": lost[str(a)]} if str(a) in lost else {}),
                    **({"guest": {"name": sent[str(a)][0], "waits": sent[str(a)][1], "good": value is not None and value >= (RULES["album_server"] if facts_.get("by") == "server" else worth.RULES["album"])}} if str(a) in sent else {}),
                    **({"frames": some} if (some := [str(x) for x in more.get(str(a), ()) if x in open_]) else {})})
    waiting = {str(a) for a, in pipe.conn.execute("SELECT asset_id FROM almanac.late_photo WHERE trip_id=%s AND waits", (trip,))}
    return {"photos": out, "unseen": len(waiting - {x["id"] for x in out} - {str(a) for v in more.values() for a in v})}


def _lost(pipe, trip: str, rows: list) -> dict[str, dict]:
    """Why each of these stayed out, see almanac.left."""
    if not (gone := [r[0] for r in rows if r[1] is None]):
        return {}
    members, source = pipe.conn.execute("SELECT members, source FROM almanac.trip WHERE id=%s", (trip,)).fetchone()
    moment = dict(pipe.conn.execute("SELECT asset_id, moment_id FROM almanac.moment_asset WHERE asset_id = ANY(%s)", ([r[0] for r in rows],)).fetchall())
    said, some = words(pipe.conn, members, source, gone), {moment.get(a) for a in gone} - {None}
    vecs = pipe.db.vectors_of([r[0] for r in rows if moment.get(r[0]) in some])
    waits = {a for a, in pipe.conn.execute("SELECT asset_id::text FROM almanac.late_photo WHERE waits AND asset_id = ANY(%s)", (gone,))}
    return left.lost([{"id": str(a), "moment": moment.get(a), "in": chosen is not None, "said": said.get(str(a), {}).get("keep") in ("keep", "out"), "waits": str(a) in waits, "value": value, **{k: (facts_ or {}).get(k) for k in ("kind", "quality", "by")}}
                      for a, chosen, _, value, facts_ in rows], {a: segment.unit(np.asarray(v, np.float32)) for a, v in vecs.items()})


def detail(pipe, user: UUID, trip: str, photo: UUID, looks: bool = False) -> dict:
    """Everything one choice was made from: what the models said, what each reason adds, and what was going on. For a photo this person can open.
    looks: this person only looks, as a guest or through an album: they get no words or scores of others, unless the photo is their own. Of a photo
    whose owner was not on the trip, nobody else gets the sentence of the models: it may know more than what was shared."""
    conn = pipe.conn
    row = conn.execute("SELECT a.value, a.why, a.facts, t.source, t.members FROM almanac.trip_asset a JOIN almanac.trip t ON t.id = a.trip_id WHERE a.trip_id=%s AND a.asset_id=%s", (trip, photo)).fetchone()
    if not row or photo not in ask.open_photos(pipe, user, [photo]):
        raise ValueError("not a photo of yours")
    value, why, facts_, source, members = row
    facts_, own = facts_ or {}, str(photo) in set(pipe.library(user, vectors=False).rows["id"])
    drafted = conn.execute("SELECT draft FROM almanac.photo_score WHERE asset_id=%s AND draft IS NOT NULL UNION ALL SELECT draft FROM almanac.quality_task WHERE photos = ARRAY[%s]::uuid[] AND draft ? 'score' LIMIT 1", (photo, photo)).fetchone()
    draft = dict((drafted[0] if drafted and (own or source != "album" and not looks) else None) or {})
    if not own and not pipe.settings.open_words and facts_.get("owner") not in {str(m) for m in members}:
        draft.pop("why", None)
    said = {} if looks else words(conn, members, source, [photo]).get(str(photo), {})
    felt = worth.points([], facts_.get("feeling"))
    out = {"kind": facts_.get("kind"), "quality": facts_.get("quality"), "feeling": facts_.get("feeling"), "by": facts_.get("by"), "craft": facts_.get("craft"), "cm": facts_.get("cm"), "value": None if value is None else round(value, 1),
           "weight": facts_.get("weight"), "says": draft.get("why"), "scores": draft.get("scores", {}), "models": {k: draft[k] for k in ("score", "feeling") if k in draft},
           "expresses": [quality.FEELING["options"][x]["name"] for x in draft.get("expresses", []) if x in quality.FEELING["options"]],
           "points": [*([["What it expresses", felt]] if felt else []), *([worth.RULES["reasons"][w]["says"], worth.RULES["reasons"][w]["points"]] for w in why or [] if w in worth.RULES["reasons"] and (w not in OWN or own))],
           "said": {k: said[k] for k in ("score", "feeling") if k in said}, "occasion": None}
    mine = (conn.execute("SELECT said FROM almanac.photo_mark WHERE asset_id=%s AND said_by=%s", (photo, user)).fetchone() or ({},))[0]
    told = mine.get("reasons", {})  # those one may not read about are told only as far as one said them oneself
    out["felt"], out["reasons"] = felt, [{"key": k, "says": x["says"], "points": x["points"], "on": told.get(k, k in (why or [])) if k in told else k in (why or []), "you": k in told}
                                         for k, x in worth.RULES["reasons"].items() if k in told or k not in OWN or own]
    out["weighed"] = conn.execute("SELECT 1 FROM almanac.moment_weight w JOIN almanac.moment_asset a USING (moment_id) WHERE a.asset_id=%s", (photo,)).fetchone() is not None
    told = conn.execute("SELECT c.moments, c.sheets, x.answer FROM almanac.caption c JOIN almanac.caption_text x ON x.caption_id = c.id WHERE c.id=%s AND c.kind='occasion' AND x.verdict IS DISTINCT FROM 'wrong' ORDER BY x.created_at DESC LIMIT 1",
                        (facts_.get("occasion"),)).fetchone()
    if told and not looks and set(told[1]) <= pipe.viewable(user, list(told[1])) and captions.standing(conn, [told[1]])[0]:
        out["occasion"] = captions.words(told[2])
    return out


def _seen(conn, photo: UUID) -> None:
    """Somebody decided about a guest's photo, and with it about the other frames of the same shot, which are not shown one by one."""
    conn.execute("UPDATE almanac.late_photo SET waits=false WHERE waits AND (asset_id=%s OR asset_id IN (SELECT asset_id FROM almanac.moment_asset WHERE behind=%s))", (photo, photo))


def pick(pipe, user: UUID, owner: UUID, photo: UUID, chosen: str | None = "", **judged) -> None:
    """A person's choice or judgement: for every trip with this photo where their word counts, and for all updates to come. An album that
    is in Immich already follows when they ask for that. chosen: "print", "album" (in it, and no print), None (out), or "" for no change.
    judged: score and feeling, 0 to 10; kind; and reasons, {reason: whether it holds}. They count when the choice is made again.
    None takes any of them back."""
    if chosen not in ("", None, "album", "print") or judged.keys() - {"score", "feeling", "kind", "reasons"} or not all(judged.get(k) is None or ask.points(judged[k]) for k in ("score", "feeling")):
        raise ValueError("unknown choice")
    conn = pipe.conn
    with conn.transaction():
        # The trips where this person's word counts, as in words(). Locked, so that an update that is choosing now waits, or sees it.
        trips = [r[0] for r in conn.execute("SELECT t.id FROM almanac.trip t WHERE t.status <> 'refused' AND (%s OR t.source <> 'album' AND %s = ANY(t.members)) "
                                            "AND EXISTS (SELECT 1 FROM almanac.trip_asset a WHERE a.trip_id = t.id AND a.asset_id=%s) ORDER BY t.id FOR UPDATE", (user == owner, user, photo))]
        row = conn.execute("SELECT said FROM almanac.photo_mark WHERE asset_id=%s AND said_by=%s", (photo, user)).fetchone()
        said = {**(row[0] if row else {}), **{k: v for k, v in judged.items() if k != "reasons"}}
        if "reasons" in judged:
            said["reasons"] = {k: v for k, v in {**said.get("reasons", {}), **(judged["reasons"] or {})}.items() if v is not None} if judged["reasons"] else {}
        said = {k: v for k, v in said.items() if v is not None and v != {}}
        if chosen != "":
            printed_ = conn.execute("SELECT 1 FROM almanac.trip_asset WHERE trip_id = ANY(%s) AND asset_id=%s AND chosen='print'", (trips, photo)).fetchone()
            said |= {"keep": {"print": "best", "album": "album", None: "keep"}[chosen]}
            if chosen == "print":
                said.pop("print", None)
            elif printed_:
                said["print"] = False
        tags.mark(pipe, user, owner, photo, said or None)
        if chosen != "":
            _seen(conn, photo)
            conn.execute("UPDATE almanac.trip_asset a SET chosen=%s, short=true, value=COALESCE(a.value, 0), why = %s || ARRAY(SELECT w FROM unnest(COALESCE(a.why, '{}')) w WHERE w NOT LIKE 'album:%%' AND w NOT LIKE 'print:%%') "
                         "WHERE a.trip_id = ANY(%s) AND a.asset_id=%s", (chosen, [f"{chosen}:yours"] if chosen else [], trips, photo))
        if judged:
            _again(pipe, trips, [photo])


def let_in(pipe, user: UUID, trip: str, photos: list[UUID]) -> int:
    """Photos that were held back until a moment ago go into this album: as a person's choice, which holds as soon as they are sorted into the trip.
    Each stands for its picture, or a frame that looks the same would take its place. Returns for how many this person's word counts there."""
    conn, n = pipe.conn, 0
    members, source = conn.execute("SELECT members, source FROM almanac.trip WHERE id=%s", (trip,)).fetchone()
    for a, owner in conn.execute("SELECT a.asset_id, m.owner_id FROM almanac.moment_asset a JOIN almanac.moment m ON m.id = a.moment_id WHERE a.asset_id = ANY(%s) AND a.left_out IS NULL ORDER BY 1", (photos,)).fetchall():
        if user != owner and (source == "album" or user not in members):
            continue
        said = (conn.execute("SELECT said FROM almanac.photo_mark WHERE asset_id=%s AND said_by=%s", (a, user)).fetchone() or ({},))[0]
        tags.mark(pipe, user, owner, a, said | {"keep": "album", "top": True})
        _seen(conn, a)
        n += 1
    return n


def _again(pipe, trips: list[str], photos: list[UUID]) -> None:
    """What people said of these photos, put into the numbers beside each choice. The choice itself stays until it is made again."""
    conn = pipe.conn
    for tid, a, why, facts_, source, members, weight in conn.execute(
            "SELECT x.trip_id, x.asset_id, x.why, x.facts, t.source, t.members, (SELECT w.weight FROM almanac.moment_weight w JOIN almanac.moment_asset m USING (moment_id) WHERE m.asset_id = x.asset_id) "
            "FROM almanac.trip_asset x JOIN almanac.trip t ON t.id = x.trip_id WHERE x.trip_id = ANY(%s) AND x.asset_id = ANY(%s)", (trips, photos)).fetchall():
        why, now = why or [], dict(facts_ or {})
        you = words(conn, members, source, [a]).get(str(a), {})
        was = {"why": [w for w in why if w in worth.RULES["reasons"]], "kind": now.get("kind"), "weight": now.get("weight") or 0, **(now.get("was") or {})}
        now |= {"was": was, "kind": you.get("kind") or was["kind"], "weight": was["weight"] if weight is None else round(weight, 2)}
        if "score" in you:
            now |= {"quality": you["score"], "raw": you["score"], "by": "you"}
        if "feeling" in you:
            now["feeling"] = you["feeling"]
        high = weight >= MATTERS if weight is not None else was["weight"] >= MATTERS or not (facts_ or {}).get("was") and "highlight" in was["why"]
        by_itself = [k for k in was["why"] if k != "highlight"] + ["highlight"] * high
        reasons = worth.adjusted(by_itself, you.get("reasons"))
        conn.execute("UPDATE almanac.trip_asset SET facts=%s, value=%s, why=%s WHERE trip_id=%s AND asset_id=%s",
                     (Jsonb(now), None if now.get("quality") is None else worth.album_score(now["quality"], reasons, now.get("feeling")), [w for w in why if w not in worth.RULES["reasons"]] + reasons, tid, a))


def matters(pipe, user: UUID, photo: UUID, weight: float | None, may) -> None:
    """How much the occasion of this photo matters, 0 to 3, for all of its photos. None: as it was weighed. may(moment): whether this person may say so."""
    if weight is not None and (type(weight) not in (int, float) or not 0 <= weight <= 3):
        raise ValueError("from 0 to 3")
    conn = pipe.conn
    moment, = conn.execute("SELECT moment_id FROM almanac.moment_asset WHERE asset_id=%s AND left_out IS NULL", (photo,)).fetchone()
    same = {m for l, in conn.execute("SELECT c.moments FROM almanac.caption c JOIN almanac.trip t ON t.id = c.trip_id WHERE c.kind='occasion' AND %s = ANY(c.moments) AND %s = ANY(t.members)", (moment, user)) for m in l}
    moments = [m for m in sorted(same | {moment}) if may(m)]
    with conn.transaction():
        if weight is None:
            conn.execute("DELETE FROM almanac.moment_weight WHERE moment_id = ANY(%s)", (moments,))
        else:
            conn.execute("INSERT INTO almanac.moment_weight (moment_id, weight, said_by) SELECT unnest(%s::text[]), %s, %s ON CONFLICT (moment_id) DO UPDATE SET weight=excluded.weight, said_by=excluded.said_by, said_at=now()", (moments, weight, user))
        trips = [t for t, in conn.execute("SELECT DISTINCT t.id FROM almanac.trip t JOIN almanac.trip_moment x ON x.trip_id = t.id WHERE x.moment_id = ANY(%s) AND t.status <> 'refused' ORDER BY 1", (moments,))]
        conn.execute("SELECT 1 FROM almanac.trip WHERE id = ANY(%s) ORDER BY id FOR UPDATE", (trips,))
        _again(pipe, trips, [a for a, in conn.execute("SELECT asset_id FROM almanac.moment_asset WHERE moment_id = ANY(%s)", (moments,))])


def weigh(conn, members, source: str, known: dict[str, Photo]) -> None:
    """Give each photo its occasion and how much that matters, as weighed after the captions were written. Copying old prints is no occasion."""
    told: set = set()
    for occasion, weight, a in conn.execute("SELECT c.id, c.weight, x.asset_id::text FROM almanac.caption c JOIN almanac.trip t ON t.id = c.trip_id JOIN almanac.moment_asset x ON x.moment_id = ANY(c.moments) "
                                            "WHERE c.kind='occasion' AND t.members=%s AND t.source=%s AND x.asset_id = ANY(%s) AND NOT x.print", (list(members), source, [UUID(a) for a in known])):
        known[a].occasion, known[a].weight = occasion, max(known[a].weight, float(weight or 0))
        told.add(known[a].moment)
    _beside(conn, known, told)
    word = dict(conn.execute("SELECT moment_id, weight FROM almanac.moment_weight WHERE moment_id = ANY(%s)", (sorted({p.moment for p in known.values()} - {None}),)).fetchall())
    for p in known.values():
        p.was["weight"] = round(p.weight, 2)
        if p.moment in word:
            p.weight, p.why = float(word[p.moment]), [k for k in p.why if k != "highlight"]
        if p.weight >= MATTERS and "highlight" not in p.why:
            p.why = [k for k in worth.RULES["reasons"] if k in {*p.why, "highlight"}]


def _beside(conn, known: dict[str, Photo], told: set) -> None:
    """Nobody wrote about these photos, but somebody else's of the same hour were: they are of the same occasion. So are those a guest added."""
    apart = {m for m, in conn.execute("SELECT DISTINCT moment_id FROM almanac.trip_moment WHERE late AND moment_id = ANY(%s)", (sorted({p.moment for p in known.values()} - {None}),))}
    when = {m: x for m, *x in conn.execute("SELECT id, owner_id, starts_at, ends_at, context->'spot' FROM almanac.moment WHERE id = ANY(%s)", (sorted({p.moment for p in known.values()} - {None}),))}
    as_ = {p.moment: p for p in known.values() if p.moment in told}
    same = {}
    for m, (owner, start, end, spot) in when.items():
        if m in told:
            continue
        for t, p in as_.items():
            whose, a, b, there = when[t]
            if (whose != owner or m in apart) and start <= b + CLOSE and a <= end + CLOSE and (not spot or not there or float(km(np.array(spot, float), np.array([there], float))[0]) <= 1) and p.weight > (same[m].weight if m in same else 0):
                same[m] = p
    for p in known.values():
        if p.moment in same:
            p.occasion, p.weight = same[p.moment].occasion, same[p.moment].weight


def read_labels(pipe, moments: set, labels: dict) -> None:
    """Fills labels, {moment: activities}, with those that are not in it yet."""
    if todo := moments - labels.keys() - {None}:
        new = detect.current_all(pipe.conn, todo)
        labels |= {m: detect.labels(new.get(m, {})).get("activity", {}).get("yes", []) for m in todo}


def about(pipe, photos: list[Photo], labels: dict) -> dict[str, list[str]]:
    """{occasion: what the trip was about that went on there}, from the labels; and mark the photos of this trip that show it, as this
    server sees it. labels: {moment: activities}, filled here and kept from trip to trip."""
    fits = lambda a: a not in RULES["not_about"] and (a in RULES["about"] or a.split("/")[0] in RULES["about"])
    went, names = {}, taxonomy.names()
    here = {p.moment for p in photos} - {None}
    read_labels(pipe, here, labels)
    for m in here:
        if some := [a for a in labels[m] if a in names and fits(a)]:
            went[m] = some
    for p in photos:
        p.doing, p.why = None, [k for k in p.why if k != "doing"]
    # Somebody in full swing counts wherever it was: at the viewpoint before the day's skiing, too.
    may = [p for p in photos if p.vec is not None and (p.moment in went or p.kind == "action")]
    if went and may:
        acts = sorted({a for some in went.values() for a in some})
        try:
            text = pipe.tagger.text([*(names[a] for a in acts), *RULES["scenic"], *RULES["plain"], *RULES["other"]])
        except RuntimeError:
            text = None
        for p in may if text is not None else ():
            like = 100 * text @ p.vec
            mine = max(went.get(p.moment, acts), key=lambda a: like[acts.index(a)])
            if like[acts.index(mine)] >= like[len(acts):].max():
                p.doing = mine
                p.why = [k for k in worth.RULES["reasons"] if k in {*p.why, "doing"}]
    return {p.occasion: went[p.moment] for p in photos if p.moment in went}


def resize(pipe, trip: str, n: int | None) -> None:
    """A person's number of photos for one album, or None for the usual one."""
    if n is not None and (type(n) is not int or not 1 <= n <= 5000):
        raise ValueError("a number of photos")
    pipe.conn.execute("UPDATE almanac.trip SET size=%s WHERE id=%s AND status <> 'refused'", (n, trip))
    run(pipe, [trip], decided=True, fresh=True)


def _put(cur, trip: str, rows: list[dict]) -> None:
    """The choice beside each photo, in one question, and written only where it is another one than before."""
    cur.execute("UPDATE almanac.trip_asset a SET chosen=n.chosen, short=n.short, value=n.value, facts=n.facts, why=n.why "
                "FROM jsonb_to_recordset(%s) AS n(id uuid, chosen text, short boolean, value real, facts jsonb, why text[]) WHERE a.trip_id=%s AND a.asset_id = n.id "
                "AND (a.chosen, a.short, a.value, a.facts, a.why) IS DISTINCT FROM (n.chosen, n.short, n.value, n.facts, n.why)", (Jsonb(rows), trip))


def run(pipe, trips: list[str], decided: bool = False, fresh: bool = False, covers: dict | None = None) -> int:
    """Choose for these proposals. Trips a person decided on stay as they are, unless a person asks for it (decided). An album that grows while its
    trip goes on only gets more, so that nothing people saw there goes away again, until its last choice (fresh).
    covers: {trip: the photos that show it when none stands out}."""
    conn, open_ = pipe.conn, ["proposed", "approved", "published"] if decided else ["proposed"]
    rows = conn.execute("SELECT t.id, t.members, t.source, array_agg(a.asset_id::text ORDER BY a.position), t.last_day - t.first_day + 1, t.kind IN ('chapter','day'), t.size FROM almanac.trip t JOIN almanac.trip_asset a ON a.trip_id = t.id "
                        "WHERE t.id = ANY(%s) AND t.status = ANY(%s) GROUP BY t.id", (list(trips), open_)).fetchall()
    ask.measured(pipe, sorted({a for r in rows for a in r[3]}))  # each photo once
    of = defaultdict(list)
    for tid, members, source, ids, *shape in rows:
        of[tuple(sorted(members)), source].append((tid, ids, *shape))
    there = defaultdict(list)
    for tid, a in conn.execute("SELECT x.trip_id, x.asset_id::text FROM almanac.trip_asset x JOIN almanac.trip t ON t.id = x.trip_id WHERE t.live AND x.short AND (x.chosen IS NOT NULL OR x.value IS NULL) AND t.id = ANY(%s)", (list(trips),)) if not fresh else ():
        there[tid].append(a)
    n, copies = 0, {str(a) for a, in conn.execute("SELECT asset_id FROM almanac.moment_asset WHERE print AND asset_id = ANY(%s::uuid[])", (sorted({a for r in rows for a in r[3]}),))}
    labels: dict = {}
    for (members, source), some in of.items():
        known = look(pipe, members, source, sorted({a for _, ids, *_ in some for a in ids}))
        read_labels(pipe, {p.moment for p in known.values()}, labels)  # for all trips at once
        weigh(conn, members, source, known)
        key = {str(a) for a, in conn.execute("SELECT DISTINCT unnest(c.photos) FROM almanac.caption c JOIN almanac.trip t ON t.id = c.trip_id WHERE c.kind='photo' AND t.members=%s AND t.source=%s", (list(members), source))}
        every = [UUID(a) for a in known]
        with conn.transaction(), conn.cursor() as cur:
            # Looking took a while: whatever a person approved or chose since stands.
            still = {r[0] for r in conn.execute("SELECT id FROM almanac.trip WHERE id = ANY(%s) AND status = ANY(%s) ORDER BY id FOR UPDATE", ([tid for tid, *_ in some], open_))}
            said = words(conn, members, source, every)
            for a, p in known.items():
                p.said, p.no_print = said.get(a, {}).get("keep"), said.get(a, {}).get("print") is False
            for tid, ids, days, part, wish in some:
                if tid not in still:
                    continue
                photos = [known[a] for a in ids if a in known]
                for p in photos:
                    p.why = p.was.get("why", p.why)  # from the trip before this one
                went = about(pipe, photos, labels)
                for p in photos:
                    p.was["why"], p.why = p.why, worth.adjusted(p.why, p.marked)
                into = album(photos)
                for a in there[tid]:  # a better one of the same view may have come since
                    if a in known and known[a].said is None:
                        into.setdefault(a, "there")
                top = prints(photos, into, days, led(photos, went))
                most, blind = wish or size(days, part), [a for a in ids if a not in known]  # what nobody can judge fills up what is left
                now = short(photos, into, [*(a for a in there[tid] if a in into), *top, *(a for a in ids if a in key)], most)
                fill = set(segment.even(blind, max(0, most - len(now))))
                if decided:
                    cur.execute("UPDATE almanac.trip_asset a SET short=n.short FROM unnest(%s::uuid[], %s::boolean[]) n(id, short) WHERE a.trip_id=%s AND a.asset_id = n.id AND a.short <> n.short",
                                (blind, [a in fill or a in there[tid] for a in blind], tid))
                elif blind:  # nothing is left of what was known of them once, only what a person said
                    keep = {a: w["keep"] for a, w in words(conn, members, source, [UUID(a) for a in blind]).items() if "keep" in w}
                    _put(cur, tid, [{"id": a, "short": a in fill or a in there[tid], **_first(keep, a)} for a in blind])
                near = nearly(photos, into, top)
                _put(cur, tid, [{"id": p.id, "chosen": "print" if p.id in top else "album" if p.id in into else None, "short": p.id in now, "value": None if p.value is None else float(p.value), "facts": shown(p, p.id in near),
                                 "why": [*([f"print:{top[p.id]}"] if p.id in top else []), *([f"album:{into[p.id]}"] if p.id in into else []), *p.why]} for p in photos])
                # It is shown by what it is remembered for, then by some of the rest.
                front = sorted((a for a in top if a not in copies), key=lambda a: (-known[a].weight, -telling(known[a])))
                rest = [a for a in ids if a in now and a not in top and a not in copies]
                if cover := [*front, *segment.even(rest, max(0, COVER - len(front)))][:COVER] if front else (covers or {}).get(tid):
                    cur.execute("UPDATE almanac.trip SET cover=%(c)s::uuid[] WHERE id=%(t)s AND cover IS DISTINCT FROM %(c)s::uuid[]", {"c": cover, "t": tid})
                n += len(into)
    return n
