"""Which photos to ask a person about, and their answers. Free, and nothing leaves the server."""
from __future__ import annotations

import hashlib
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from uuid import UUID

import numpy as np
from psycopg.types.json import Jsonb

from almanac import quality
from almanac.quality import facts
from almanac.context import seconds
from almanac.source.paths import map_path

EACH, BURSTS, FRAMES = 10, 30, 5     # single photos of each kind, bursts, and frames shown of one burst
POOL = 5                             # so many times more are measured, to choose from all degrees of sharpness
NEAR, LIKE = 10, 0.92                # frames of one burst: within so many seconds, and this alike
WORKERS = 4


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
            new = {a: s for a, s in pool.map(_measure, [(i, paths[i], boxes[i]) for i in todo if paths[i]]) if s}
        with pipe.conn.cursor() as cur:
            cur.executemany("INSERT INTO almanac.quality VALUES (%s,%s,%s) ON CONFLICT (asset_id) DO UPDATE SET measured=excluded.measured, said=excluded.said",
                            [(a, quality.VERSION, Jsonb(s)) for a, s in new.items()])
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
    """What there is to judge, with what the camera wrote into the file. What was measured comes with it too; the page shows that only
    after a person gave their score, so that it does not colour it."""
    rows = pipe.conn.execute("SELECT id, photos, guess->>'kind', answer FROM almanac.quality_task WHERE user_id=%s ORDER BY position, id", (user,)).fetchall()
    seen = open_photos(pipe, user, [a for r in rows for a in r[1]])
    rows = [r for r in rows if set(r[1]) <= seen]
    one = [r[1][0] for r in rows if len(r[1]) == 1]
    files = pipe.db.details(one) if one else {}
    known = {a: s for a, s in pipe.conn.execute("SELECT asset_id, said FROM almanac.quality WHERE measured=%s AND asset_id = ANY(%s)", (quality.VERSION, one))}
    others = defaultdict(list)
    for _, photos, kind, _ in rows:
        if photos[0] in known and kind in quality.KINDS and (f := quality.focus(kind, known[photos[0]])) is not None:
            others[kind].append(f)
    others, craft = {k: sorted(v) for k, v in others.items()}, technical(pipe, known, {str(r[1][0]): r[2] for r in rows})
    return [{"id": i, "photos": [str(a) for a in photos], "kind": kind, "answer": answer, "file": facts.of_file(files[photos[0]]) if photos[0] in files else [],
             "measured": facts.of_pixels(kind, known[photos[0]], others.get(kind)) if photos[0] in known and kind in quality.KINDS else {},
             "technical": craft.get(str(photos[0]))} for i, photos, kind, answer in rows]


def open_photos(pipe, user: UUID, ids: list[UUID]) -> set[UUID]:
    """Those this person can still open in Immich and that have not been held back since."""
    held = {r[0] for r in pipe.conn.execute("SELECT asset_id FROM almanac.moment_asset WHERE left_out IS NOT NULL AND asset_id = ANY(%s)", (ids,))}
    held |= {UUID(x) for owner in pipe.pool_members(user) for x in pipe.held_shots(owner)} if ids else set()
    return pipe.db.visible_to(user, ids) - held if ids else set()


def points(x) -> bool:
    return type(x) is int and 0 <= x <= 10


def judged(said) -> bool:
    """Whether this is a whole judgement of one photo: the kind, the score and what it is good for, and any of the rest."""
    if not isinstance(said, dict) or not {"kind", "score", *quality.QUESTIONS} <= set(said) <= {"kind", "score", "scores", "marks", *quality.QUESTIONS}:
        return False
    scores, marks = said.get("scores", {}), said.get("marks", {})
    return (said["kind"] in quality.KINDS and points(said["score"]) and all(said[q] in v["options"] for q, v in quality.QUESTIONS.items())
            and isinstance(scores, dict) and all(k in quality.DIMENSIONS and points(v) for k, v in scores.items())
            and isinstance(marks, dict) and all(k in quality.DIMENSIONS and isinstance(v, list) and len(v) <= 12
                                                and all(isinstance(x, str) and (x in quality.DIMENSIONS[k].get("faults", {}) or x in quality.DIMENSIONS[k].get("strengths", {})) for x in v)
                                                for k, v in marks.items()))


def answer(pipe, user: UUID, task: str, said: dict | None) -> None:
    """said: {kind, score, keep, scores: {dimension: 0 to 10}, marks: {dimension: [fault or strength]}}, the last two as far as somebody cares, or {best: [frame numbers]} for a burst; {skip: true}, or None to clear."""
    row = pipe.conn.execute("SELECT photos FROM almanac.quality_task WHERE id=%s AND user_id=%s", (task, user)).fetchone()
    if not row:
        raise ValueError("not a question for you")
    if said is not None and said != {"skip": True}:
        if len(row[0]) > 1:
            ok = set(said) == {"best"} and isinstance(said["best"], list) and all(type(n) is int and 0 <= n < len(row[0]) for n in said["best"])
        else:
            ok = judged(said)
        if not ok:
            raise ValueError("unknown answer")
    pipe.conn.execute("UPDATE almanac.quality_task SET answer=%s, answered_at=CASE WHEN %s THEN now() END WHERE id=%s",
                      (None if said is None else Jsonb(said), said is not None, task))
