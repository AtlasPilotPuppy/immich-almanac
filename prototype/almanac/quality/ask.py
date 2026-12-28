"""Which photos to ask a person about, and their answers. Free, and nothing leaves the server."""
from __future__ import annotations

import hashlib
import re
import threading
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from uuid import UUID

import numpy as np
from psycopg.types.json import Jsonb

from almanac import places, profile, quality, region, taxonomy, worth
from almanac.quality import critic, facts
from almanac.context import seconds
from almanac.models import InvalidModelOutput, RequestRejected
from almanac.source.paths import map_path

EACH, BURSTS, FRAMES = 10, 30, 5     # single photos of each kind, bursts, and frames shown of one burst
POOL = 5                             # so many times more are measured, to choose from all degrees of sharpness
NEAR, LIKE = 10, 0.92                # frames of one burst: within so many seconds, and this alike
PART = 400   # photos measured between two saves
WORKERS = 4
CAREFUL = 4
TOLD = "+feeling"                      # ends the name of critics who were told the occasion and asked what the photo expresses
WHAT = "photo, measurements, occasion"  # what the page says is sent. Change it with that text and with `about`: then a go-ahead for less no longer counts
NAMED = WHAT + ", first names"
REASONS = {"ski resort", "cross-country ski area", "beach", "zoo", "museum", "castle", "palace", "stadium", "waterfall", "glacier", "national park area"}   # people go there for it


class GiveWay(Exception):
    """Something more urgent waits. What is measured is kept, and the sorting goes on from there later."""


def _measure(job):
    asset, path, faces = job
    try:
        return asset, quality.measure(path, faces)
    except (OSError, ValueError):
        return asset, None


def measured(pipe, ids: list) -> dict[str, dict]:
    """What is known about these photos; what is missing is measured now, on Immich's previews."""
    ids = list(dict.fromkeys(map(str, ids)))
    known = {str(a): s for a, s in pipe.conn.execute("SELECT asset_id, said FROM almanac.quality WHERE measured=%s AND asset_id = ANY(%s::uuid[])", (quality.VERSION, ids))}
    todo = [i for i in ids if i not in known]
    if todo:
        boxes = defaultdict(list)
        for a, *box in pipe.db.face_frames(todo):
            boxes[str(a)].append(box)
        paths = {i: p and map_path(p, pipe.settings.path_map) for i, p in zip(todo, pipe.db.previews(todo))}
        with ThreadPoolExecutor(WORKERS) as pool:  # nearly as fast as processes, and safe in a program with threads
            for n in range(0, len(todo), PART):  # an old library takes an hour: nothing of it is measured twice, whatever happens
                if pipe.between:
                    pipe.between(n, len(todo))
                new = {a: s for a, s in pool.map(_measure, [(i, paths[i], boxes[i]) for i in todo[n:n + PART] if paths[i]]) if s}
                with pipe.conn.cursor() as cur:
                    cur.executemany("INSERT INTO almanac.quality VALUES (%s,%s,%s) ON CONFLICT (asset_id) DO UPDATE SET measured=excluded.measured, said=excluded.said",
                                    [(a, quality.VERSION, Jsonb(s)) for a, s in sorted(new.items())])
                known |= new
    return known


def technical(pipe, said: dict, kind: dict) -> dict[str, float]:
    """{photo: its technical score}, for photos measured already. said: {photo: what was measured}. kind: {photo: its kind}."""
    out, left = {}, {str(a): m for a, m in said.items()}
    for owner in pipe.db.owners_of(list(left)) if left else ():
        p = pipe.library(owner)
        if p.vecs is not None:
            out |= {i: t for i, v in zip(p.rows["id"], p.vecs) if i in left and (t := quality.technical(v, left[i], kind.get(i))) is not None}
    return out


def _bursts(when, vecs, good) -> list[list[int]]:
    """Frames one after another that show nearly the same. Every frame is compared with the first."""
    out, now = [], []
    for i in good:
        if now and len(now) < FRAMES and when[i] - when[now[-1]] <= NEAR and float(vecs[i] @ vecs[now[0]]) >= LIKE:
            now.append(i)
        else:
            out.append(now)
            now = [i]
    return [b for b in [*out, now] if len(b) > 1]


def prepare(pipe, user: UUID, each: int = EACH, bursts: int = BURSTS, seed: int = 1) -> int:
    """Lay out photos to judge: of every kind, from sharp to blurred, and bursts to pick from. Answers given before stay."""
    rng, singles, groups = np.random.default_rng(seed), defaultdict(list), []
    for owner in pipe.pool_members(user):
        p = pipe.library(owner)
        if p.vecs is None or not len(p):
            continue
        # Only what may be shown: in a moment and not held back, and never received pictures or papers.
        fine = {str(r[0]) for r in pipe.conn.execute("SELECT a.asset_id FROM almanac.moment_asset a JOIN almanac.moment m ON m.id = a.moment_id "
                                                     "WHERE m.owner_id=%s AND a.left_out IS NULL", (owner,))}
        fine = {str(x) for x in pipe.db.visible_to(user, [UUID(x) for x in fine])}
        ids, faces, shutter = p.rows["id"], pipe.db.face_counts(owner), pipe.db.shutters(owner, pipe.settings.date_floor)
        good = [i for i in range(len(p)) if ids[i] in fine and ids[i] not in p.held and not p.finished().get(ids[i]) and p.counts(i) and p.rows["preview"][i] and p.vecs[i].any()]
        if not good:
            continue
        kind, sure = quality.kinds(p.vecs[good], pipe.tagger.text, np.array([faces.get(ids[i], 0) for i in good]),
                                   np.array([seconds(shutter.get(ids[i])) or np.nan for i in good], float))
        of = dict(zip(good, zip(kind, map(float, sure))))
        seen = set()
        for i in rng.permutation(good):
            k, s = of[i]
            if s >= 0.5 and (k, p.day[i]) not in seen:  # one a day, so that no single outing decides
                seen.add((k, p.day[i]))
                singles[k].append((ids[i], s))
        groups += [([ids[i] for i in b], of[b[0]][0]) for b in _bursts(p.when, p.vecs, good)]
    pool = {k: [v[j] for j in rng.permutation(len(v))[:each * POOL]] for k, v in singles.items()}
    groups = [groups[j] for j in rng.permutation(len(groups))[:bursts * POOL]]
    said = measured(pipe, [i for v in pool.values() for i, _ in v] + [i for b, _ in groups for i in b])
    tasks = []
    for k, v in pool.items():
        ranked = sorted((x for x in v if x[0] in said), key=lambda x: quality.focus(k, said[x[0]]) or 0)
        # Evenly from the least to the most sharp: the bad ones are rare, and matter most.
        for j in sorted({round(x) for x in np.linspace(0, len(ranked) - 1, min(each, len(ranked)))}) if ranked else ():
            asset, sure = ranked[j]
            tasks.append(([asset], {"kind": k, "sure": round(sure, 2), "rank": round(j / max(1, len(ranked) - 1), 2)}))
    groups = [(b, k) for b, k in groups if all(i in said for i in b)]
    differ = [quality.sharpest(k, [said[i] for i in b]) for b, k in groups]
    # Half where a frame is clearly sharper, half where the server sees no difference.
    clear, alike = ([g for g, d in zip(groups, differ) if (d is not None) == want] for want in (True, False))
    half = min(len(clear), max(bursts - len(alike), bursts // 2))
    for b, k in clear[:half] + alike[:bursts - half]:
        tasks.append((b, {"kind": k, "best": quality.sharpest(k, [said[i] for i in b])}))
    tasks = [tasks[j] for j in rng.permutation(len(tasks))]
    with pipe.conn.transaction():
        pipe.conn.execute("DELETE FROM almanac.quality_task WHERE user_id=%s AND answer IS NULL", (user,))
        with pipe.conn.cursor() as cur:
            cur.executemany("INSERT INTO almanac.quality_task (id, user_id, position, photos, guess) VALUES (%s,%s,%s,%s,%s) ON CONFLICT (id) DO NOTHING",
                            [(hashlib.sha256(f"{user}|{'|'.join(b)}".encode()).hexdigest()[:16], user, n, [UUID(i) for i in b], Jsonb(g)) for n, (b, g) in enumerate(tasks)])
    return len(tasks)


def tasks(pipe, user: UUID) -> list[dict]:
    """What there is to judge, with what the camera wrote into the file, what was measured, and a draft to correct: of a photo by a vision
    model, where one was asked, and of a burst the frame that is measurably sharper."""
    rows = pipe.conn.execute("SELECT id, photos, guess->>'kind', answer, draft, guess->'best', allowed_by IS NOT NULL AND COALESCE(allowed_what = ANY(%s), false), " + OPEN + " FROM almanac.quality_task WHERE user_id=%s ORDER BY position, id", ([WHAT, NAMED], user)).fetchall()
    seen = open_photos(pipe, user, [a for r in rows for a in r[1]])
    rows = [r for r in rows if set(r[1]) <= seen]
    one = [r[1][0] for r in rows if len(r[1]) == 1]
    files, told = pipe.db.details(one) if one else {}, _about(pipe, one)
    why = worth.reasons(pipe, user, one)
    known = {a: s for a, s in pipe.conn.execute("SELECT asset_id, said FROM almanac.quality WHERE measured=%s AND asset_id = ANY(%s)", (quality.VERSION, one))}
    others = defaultdict(list)
    for _, photos, kind, *_ in rows:
        if photos[0] in known and kind in quality.KINDS and (f := quality.focus(kind, known[photos[0]])) is not None:
            others[kind].append(f)
    others, craft = {k: sorted(v) for k, v in others.items()}, technical(pipe, known, {str(r[1][0]): r[2] for r in rows})
    return [{"id": i, "photos": [str(a) for a in photos], "kind": kind, "answer": answer, "allowed": allowed, "open": undrafted, "draft": draft or ({"best": [best]} if type(best) is int else None), "file": (occasion(told[photos[0]][1]) if photos[0] in told else []) + (facts.of_file(files[photos[0]]) if photos[0] in files else []),
             "worth": why.get(photos[0], []) if len(photos) == 1 else [], "measured": facts.of_pixels(kind, known[photos[0]], others.get(kind)) if photos[0] in known and kind in quality.KINDS else {},
             "technical": craft.get(str(photos[0]))} for i, photos, kind, answer, draft, best, allowed, undrafted in rows]


def open_photos(pipe, user: UUID, ids: list[UUID]) -> set[UUID]:
    """Those this person can still open in Immich and that have not been held back since."""
    held = {r[0] for r in pipe.conn.execute("SELECT asset_id FROM almanac.moment_asset WHERE left_out IS NOT NULL AND asset_id = ANY(%s)", (ids,))}
    held |= {UUID(x) for owner in pipe.pool_members(user) for x in pipe.held_shots(owner)} if ids else set()
    return pipe.db.visible_to(user, ids) - held if ids else set()


def shift(conn, user: UUID) -> dict[str, float]:
    """{"score" or dimension: by how much this person judges higher than the drafts}. Added to every later draft. Held back while few
    answers are in: after four answers half of the difference counts. Compared with what the page showed, not with the draft itself:
    otherwise agreeing with a number that was rounded up, or already moved, would move the next one further."""
    off = defaultdict(list)
    for said, shown in conn.execute("SELECT answer, shown FROM almanac.quality_task WHERE user_id=%s AND answer ? 'score' AND shown IS NOT NULL", (user,)):
        for k, v in ({k: said[k] for k in ("score", "feeling") if k in said} | said.get("scores", {})).items():
            if k in shown:
                off[k].append(v - shown[k])
    return {k: round(sum(v) / (len(v) + CAREFUL), 2) for k, v in off.items()}


def _about(pipe, ids: list) -> dict[UUID, tuple[UUID, dict]]:
    """{photo: (owner, what is known of the occasion it belongs to)}"""
    return {a: (o, c) for a, o, c in pipe.conn.execute("SELECT a.asset_id, m.owner_id, m.context FROM almanac.moment_asset a JOIN almanac.moment m ON m.id = a.moment_id WHERE a.asset_id = ANY(%s)", (ids,))}


def about(context: dict, level: str, tagger: bool = True) -> str:
    """The occasion in words for a critic, as far as its owner lets models know the place."""
    if "taken" not in context:
        return ""
    towns = context["towns"] if level in ("name", "coordinates") else sorted({t.split(", ")[-1] for t in context["towns"]})
    return ("One photo of an occasion. " + context["taken"] + ("" if level == "off" or not towns else "\nPlace: " + "; ".join(towns))
            + ("\nLocal image tagger, match strength: " + _tags(context["tags"]) if tagger else "") + places.text(context, level) + (region.day_text(context) if level != "off" else ""))


def _now(conn, settings, photo: UUID, owners: list[UUID], tagger: bool = True) -> str:
    """The occasion of a photo as it stands at this moment, told by the strictest place setting of everybody whose photo or occasion it is."""
    rows = conn.execute("SELECT m.owner_id, m.context FROM almanac.moment_asset a JOIN almanac.moment m ON m.id = a.moment_id WHERE a.asset_id=%s ORDER BY m.id", (photo,)).fetchall()
    level = min((profile.load(conn, o).places or settings.places_level for o in {*owners, *(r[0] for r in rows)}), key=places.LEVELS.index)
    return about(rows[0][1], level, tagger) if rows else ""


def who(conn, pipe, user: UUID, photo: UUID, owners: list[UUID]) -> list[str]:
    """First names of the people recognised in a photo, if everybody concerned lets the judges know them now. Nobody for a print: they were not there."""
    rows = conn.execute("SELECT m.owner_id, a.print FROM almanac.moment_asset a JOIN almanac.moment m ON m.id = a.moment_id WHERE a.asset_id=%s", (photo,)).fetchall()
    if any(r[1] for r in rows) or not profile.judges_told([profile.load(conn, o) for o in {user, *owners, *(r[0] for r in rows)}], pipe.settings):
        return []
    return list(dict.fromkeys(n.split()[0] for _, n, _ in pipe.db.face_boxes([photo], {}) if n and n.split()))


def _tags(line: str) -> str:
    """The local tagger's line without the tags people added: those are their own words, and may name somebody."""
    ours = set(taxonomy.names().values())
    return ", ".join(f"{m[1]} {m[2]}" for m in re.finditer(r"(?:^|, )(.+?) (\d\.\d+)(?=, |$)", line) if m[1] in ours)


def occasion(context: dict) -> list[str]:
    """The same for the person, in short."""
    out = [f"{d['name']}, and the photos look like it" if d["likely"] else f"The day was {d['name']}" for d in context.get("days", [])[:1]]
    near = [f"{p['name']} ({p['kind']})" for p in sorted(context.get("places", []), key=lambda p: p["kind"] not in REASONS)[:2] if p["name"]]
    where = [*context.get("towns", [])[:1], *near]
    return out + (["At or near " + ", ".join(where)] if where else [])


def critics(settings) -> list[str]:
    """The providers that get the photos to draft."""
    return sorted({settings.models[m].provider for m in settings.critics})


# Not drafted yet, or drafted by critics who did not know the occasion and were not asked what it expresses, and not answered since.
OPEN = f"(draft IS NULL OR answer IS NULL AND drafted_by NOT LIKE '%%{TOLD}')"
# Whether one photo may go to one provider now: allowed by the person it is laid out for, to this provider, not held back, and in
# nothing somebody refused to send. The last list: every version of the same shot, RAW and JPEG.
MAY = """SELECT 1 FROM almanac.quality_task t WHERE t.id=%s AND t.allowed_by = t.user_id AND %s = ANY(t.allowed_to) AND t.allowed_what = ANY(%s)
    AND EXISTS (SELECT 1 FROM almanac.moment_asset a WHERE a.asset_id = t.photos[1])
    AND NOT EXISTS (SELECT 1 FROM almanac.moment_asset a JOIN almanac.moment m ON m.id = a.moment_id WHERE a.asset_id = t.photos[1] AND (a.left_out IS NOT NULL OR m.upload='refused'))
    AND NOT EXISTS (SELECT 1 FROM almanac.refused_asset r WHERE r.asset_id = ANY(%s::uuid[]))"""


def allow(pipe, user: UUID, tasks: list[str], told: list[str], what: str) -> int:
    """Record that these photos may be sent. Only what this person can see now, only to providers the page named, and
    only what it said is sent."""
    to = critics(pipe.settings)
    if not to or not set(to) <= set(told) or what not in (WHAT, NAMED):
        raise ValueError("who gets the pictures, or what is sent with them, has changed: please load the page again")
    rows = pipe.conn.execute("SELECT id, photos[1] FROM almanac.quality_task WHERE user_id=%s AND id = ANY(%s) AND cardinality(photos)=1 AND " + OPEN, (user, tasks)).fetchall()
    seen = open_photos(pipe, user, [a for _, a in rows])
    return pipe.conn.execute("UPDATE almanac.quality_task SET allowed_by=%s, allowed_to=%s, allowed_what=%s, allowed_at=now() WHERE id = ANY(%s)", (user, to, what, [i for i, a in rows if a in seen])).rowcount


def draft(pipe, user: UUID, gateway, limit: int = 1000, workers: int = 6) -> dict[str, int]:
    """Have the critics draft the photos laid out for this person. Paid, and it sends a small copy of each photo: only those they allowed (`allow`),
    looked up again just before each is sent. The gateway refuses those of owners without consent. gateway: makes one for a thread, with
    a database connection of its own."""
    rows = pipe.conn.execute("SELECT id, photos[1], guess->>'kind', allowed_what FROM almanac.quality_task WHERE user_id=%s AND cardinality(photos)=1 AND " + OPEN + " AND allowed_by=user_id AND allowed_what = ANY(%s) ORDER BY position LIMIT %s", (user, [WHAT, NAMED], limit)).fetchall()
    ids, models = [r[1] for r in rows], pipe.settings.critics
    if not ids or not models:
        return {}
    may = open_photos(pipe, user, ids)
    said = measured(pipe, [a for a in ids if a in may])
    craft = technical(pipe, said, {str(a): k for _, a, k, _ in rows})
    paths = {a: p and map_path(p, pipe.settings.path_map) for a, p in zip(ids, pipe.db.previews(ids))}
    ready = [(task, a, kind, sorted(pipe.db.owners_of([a])), what) for task, a, kind, what in rows if a in may and str(a) in said and paths[a]]
    same = {i: s for o in {o for *_, owners, _ in ready for o in owners} for s in pipe.library(o).shots() for i in s}
    own = threading.local()

    def one(job):
        task, a, kind, owners, what = job
        if not hasattr(own, "gateway"):
            own.gateway = gateway()
        out = []
        try:
            picture = critic.picture(paths[a])
        except OSError:
            return None
        for m in models:
            text, names = _now(own.gateway.conn, pipe.settings, a, owners), who(own.gateway.conn, pipe, user, a, owners) if what == NAMED else []
            req = critic.request(picture, facts.of_pixels(kind, said[str(a)]), craft.get(str(a)), text, names)
            if not own.gateway.conn.execute(MAY, (task, pipe.settings.models[m].provider, [NAMED] if names else [WHAT, NAMED], same.get(str(a), [str(a)]))).fetchone() or a not in open_photos(pipe, user, [a]):
                return False
            try:
                # names that somebody else gave are not shown to this person, as in Immich
                out.append(critic.draft(own.gateway.run(pipe.settings.models[m], req, owners), names if user not in owners else ()))
            except (InvalidModelOutput, RequestRejected):
                pass  # one model's bad reply does not lose the other's
        return critic.together(out, kind) if out else None
    done = Counter({"not sent": len(rows) - len(ready)})
    with ThreadPoolExecutor(workers) as pool:
        for (task, *_), said_ in zip(ready, pool.map(one, ready)):
            done["drafted" if said_ else "not sent" if said_ is False else "failed"] += 1
            if said_:
                pipe.conn.execute("UPDATE almanac.quality_task SET draft=%s, drafted_by=%s WHERE id=%s AND user_id=%s", (Jsonb(said_), "+".join(models) + TOLD, task, user))
    return dict(done)


def points(x) -> bool:
    return type(x) is int and 0 <= x <= 10


def judged(said) -> bool:
    """Whether this is a whole judgement of one photo: the kind, the score and what it is good for, and any of the rest."""
    if not isinstance(said, dict) or not {"kind", "score", *quality.QUESTIONS} <= set(said) <= {"kind", "score", "scores", "marks", "feeling", "expresses", *quality.QUESTIONS}:
        return False
    scores, marks = said.get("scores", {}), said.get("marks", {})
    expresses = said.get("expresses", [])
    if not (points(said.get("feeling", 0)) and isinstance(expresses, list) and all(isinstance(x, str) and x in quality.FEELING["options"] for x in expresses) and len(set(expresses)) == len(expresses)):
        return False
    return (said["kind"] in quality.KINDS and points(said["score"]) and all(said[q] in v["options"] for q, v in quality.QUESTIONS.items())
            and isinstance(scores, dict) and all(k in quality.DIMENSIONS and points(v) for k, v in scores.items())
            and isinstance(marks, dict) and all(k in quality.DIMENSIONS and isinstance(v, list) and len(v) <= 12
                                                and all(isinstance(x, str) and (x in quality.DIMENSIONS[k].get("faults", {}) or x in quality.DIMENSIONS[k].get("strengths", {})) for x in v)
                                                for k, v in marks.items()))


def _shown(shown, moved) -> dict | None:
    """{"score" or dimension: the number the page had filled in, less what this person's taste had added to it}"""
    if shown is None:
        return None
    moved, known = moved or {}, {"score", "feeling", *quality.DIMENSIONS}
    if not (isinstance(shown, dict) and isinstance(moved, dict) and set(shown) <= known and set(moved) <= known and all(points(v) for v in shown.values())
            and all(type(v) in (int, float) and -10 <= v <= 10 for v in moved.values())):
        raise ValueError("unknown answer")
    return {k: round(v - moved.get(k, 0), 2) for k, v in shown.items()}


def answer(pipe, user: UUID, task: str, said: dict | None, shown: dict | None = None, moved: dict | None = None) -> None:
    """said: {kind, score, keep, scores: {dimension: 0 to 10}, marks: {dimension: [fault or strength]}}, the last two as far as somebody cares, or {best: [frame numbers]} for a burst; {skip: true}, or None to clear."""
    row = pipe.conn.execute("SELECT photos FROM almanac.quality_task WHERE id=%s AND user_id=%s", (task, user)).fetchone()
    if not row:
        raise ValueError("not a question for you")
    base = _shown(shown, moved)
    if said is not None and said != {"skip": True}:
        if len(row[0]) > 1:
            ok = set(said) == {"best"} and isinstance(said["best"], list) and all(type(n) is int and 0 <= n < len(row[0]) for n in said["best"])
        else:
            ok = judged(said)
        if not ok:
            raise ValueError("unknown answer")
    pipe.conn.execute("UPDATE almanac.quality_task SET answer=%s, answered_at=CASE WHEN %s THEN now() END, shown=COALESCE(%s, shown) WHERE id=%s",
                      (None if said is None else Jsonb(said), said is not None, base and Jsonb(base), task))
