"""Scores of trip photos by the critics, as a step of the pipeline: laid out here, sent by the worker, used by almanac.choose.

Every photo is asked about once, so an update costs only what is new. Of several frames that look the same only the best goes, and nothing the
server is sure is not worth it. One small model is asked, and a second only where the first puts a photo near the line. Two ways to say yes: for the photos of one trip as they are now, or in
"About you" for one's own trip photos from now on, or by an admin for everybody who did not choose otherwise. The worker has neither Immich's database nor its photo folders: it finds a small copy and
the facts here, and sends them only while somebody with access keeps looking (`recheck`)."""
from __future__ import annotations

import contextlib
import hashlib
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from uuid import UUID

import numpy as np
import psycopg
from psycopg.types.json import Jsonb

from almanac import choose, profile, worth
from almanac.config import cloud_allowed
from almanac.jobs import NotReady, Queue
from almanac.models import InvalidModelOutput, RequestRejected
from almanac.quality import ask, critic, facts
from almanac.source.paths import map_path

HELD = "('maybe private','kept private','screenshot','document')"
SHORT = "+short"       # ends the name of who judged with the short question
CHECKED = "10 minutes"  # how fresh the last look at Immich's sharing must be when a photo is sent


TOKENS = (1200, 45)  # in and out for one photo, measured
OFTEN = 0.6          # so often the second model is asked, measured


def judges(settings) -> list[str]:
    return settings.scorers or settings.critics


def to(settings) -> list[str]:
    """The providers that may get the photos."""
    return sorted({settings.models[m].provider for m in judges(settings)})


def usd(settings) -> float:
    """What one photo costs, roughly."""
    first, *more = (settings.models[m].cost(*TOKENS) for m in judges(settings))
    return first + OFTEN * sum(more)


def waiting(pipe, user: UUID, trips: list[str] | None = None, owners=None) -> list[tuple[UUID, UUID]]:
    """[(photo, owner)] of trips nobody has scored, newest first: only photos of people on the trip who share their libraries and allow
    cloud models. One that was stopped waits again only for whoever stopped it, or its owner, and never for the setting (owners). What others put into a shared album is sent only where the server was told so (send_shared), and with its owner's yes. Nothing a person has judged or decided on: a score would change nothing."""
    rows, _, best = _sifted(pipe, user, trips, owners)
    return [r for r in rows if r[0] in best]


def _sifted(pipe, user: UUID, trips, owners) -> tuple[list[tuple[UUID, UUID]], set[UUID], set[UUID]]:
    """([(photo, owner)] nobody has scored, those of them that may go, those that do: one of each view)."""
    shared = pipe.settings.send_shared
    found = pipe.conn.execute(
        """SELECT a.asset_id, m.owner_id, m.id, max(a.value) FROM almanac.trip_asset a JOIN almanac.trip t ON t.id = a.trip_id
           JOIN almanac.moment_asset x ON x.asset_id = a.asset_id JOIN almanac.moment m ON m.id = x.moment_id
           WHERE t.status <> 'refused' AND t.source <> 'album' AND (%s = ANY(t.members) AND (m.owner_id = ANY(t.members) OR %s) OR %s AND m.owner_id = %s) AND (%s::text[] IS NULL OR t.id = ANY(%s) OR t.parent = ANY(%s))
             AND x.left_out IS NULL AND m.upload <> 'refused'
             AND NOT EXISTS (SELECT 1 FROM almanac.photo_score s WHERE s.asset_id = a.asset_id AND s.stopped_by IS NULL)
             AND NOT EXISTS (SELECT 1 FROM almanac.photo_mark k WHERE k.asset_id = a.asset_id AND k.said ?| ARRAY['keep','score'])
             AND NOT EXISTS (SELECT 1 FROM almanac.quality_task q WHERE q.photos = ARRAY[a.asset_id] AND (q.answer ? 'score' OR q.draft ? 'feeling'))
           GROUP BY 1, 2, 3 ORDER BY max(m.starts_at) DESC, 1""", (user, shared, shared, user, trips, trips, trips)).fetchall()
    rows = [(a, o) for a, o, *_ in found]
    may = {o for _, o in rows if (owners is None or o in owners) and pipe.cloud_allowed(o)}
    rows = [r for r in rows if r[1] in may]
    # Nor a photo of which another version, RAW or JPEG, is held back, or was stopped.
    held = {str(a) for a, in pipe.conn.execute(f"SELECT a.asset_id FROM almanac.moment_asset a JOIN almanac.moment m ON m.id = a.moment_id WHERE a.left_out IN {HELD} AND m.owner_id = ANY(%s)", (list(may),))}
    held |= {str(a) for a in _stopped(pipe.conn, None if owners is not None else user)}
    also = held | {i for o in may for s in pipe.library(o, vectors=False).shots() if held & set(s) for i in s}
    left = {r[0] for r in rows if str(r[0]) not in also}
    best = _one_of_each(pipe, [r for r in found if r[0] in left])
    return rows, left, best


OPEN = """SELECT DISTINCT a.asset_id FROM almanac.trip_asset a JOIN almanac.trip t ON t.id = a.trip_id JOIN almanac.moment_asset x USING (asset_id) JOIN almanac.moment m ON m.id = x.moment_id
          WHERE m.owner_id = %s AND t.status <> 'refused' AND x.left_out IS NULL AND (a.value IS NULL OR a.value >= %s) AND NOT EXISTS (SELECT 1 FROM almanac.photo_score s WHERE s.asset_id = a.asset_id AND s.stopped_by IS NULL)"""


def settle(pipe) -> int:
    """Writes down which photos of trips a run passes over, and why, so that the page and every price count as the run does without comparing pictures.
    Only for whom something changed since. Returns for how many people."""
    c, n = pipe.conn, 0
    for u, was, *now in c.execute("SELECT w.user_id, w.passed, w.at::text, (SELECT count(*) || ' ' || count(s.stopped_by) FROM almanac.photo_score s WHERE s.owner_id = w.user_id), "
                                  "(SELECT max(k.said_at)::text FROM almanac.photo_mark k), (SELECT count(*) FROM almanac.quality_task q WHERE q.answer IS NOT NULL) FROM almanac.watched w").fetchall():
        key = " ".join(str(x) for x in (*now, pipe.cloud_allowed(u), pipe.settings.send_shared))
        if key == was:
            continue
        _, may, best = _sifted(pipe, u, None, {u})
        why = {a: "alike" if a in may else "people" for a, in c.execute(OPEN, (u, choose.RULES["send"])) if a not in best}
        with c.transaction():
            had = dict(c.execute("SELECT asset_id, why FROM almanac.passed_over WHERE owner_id=%s", (u,)).fetchall())
            c.execute("DELETE FROM almanac.passed_over WHERE asset_id = ANY(%s)", ([a for a, w in had.items() if why.get(a) != w],))
            if new := [a for a, w in why.items() if had.get(a) != w]:
                c.execute("INSERT INTO almanac.passed_over (asset_id, owner_id, why) SELECT a, %s, w FROM unnest(%s::uuid[], %s::text[]) AS x (a, w) ON CONFLICT (asset_id) DO UPDATE SET owner_id=excluded.owner_id, why=excluded.why",
                          (u, new, [why[a] for a in new]))
            c.execute("UPDATE almanac.watched SET passed=%s WHERE user_id=%s", (key, u))
        n += 1
    return n


def _one_of_each(pipe, found: list[tuple]) -> set[UUID]:
    """Of photos of one occasion that look the same, the one the server likes best, unless one of them went before; and only what is worth
    a look. found: [(photo, owner, occasion, value on this server)]."""
    ours, shown = {r[0] for r in found}, defaultdict(list)
    # One that was stopped stands for the others too: they are not sent in its place.
    went = pipe.conn.execute("SELECT s.asset_id, a.moment_id FROM almanac.photo_score s JOIN almanac.moment_asset a USING (asset_id) WHERE a.moment_id = ANY(%s)", (list({r[2] for r in found}),)).fetchall() if found else []
    vecs = {UUID(a): np.array(v, np.float32) for a, v in pipe.db.vectors_of([*ours, *(a for a, _ in went)]).items()} if found else {}
    for a, m in went:
        if a not in ours:
            shown[m].append(vecs.get(a))
    out = set()
    for a, _, m, value in sorted(found, key=lambda r: (-(r[3] if r[3] is not None else 10), r[0])):
        if value is not None and value < choose.RULES["send"] or any(choose.alike(vecs.get(a), v) for v in shown[m]):
            continue
        shown[m].append(vecs.get(a))
        out.add(a)
    return out


def _stopped(conn, user: UUID | None) -> set[UUID]:
    """Every version of the photos somebody stopped, except those this person may bring back: what they stopped, and their own. None: the setting may not."""
    return {a for v, in conn.execute("SELECT versions || asset_id FROM almanac.photo_score WHERE stopped_by IS NOT NULL AND (%s::uuid IS NULL OR %s NOT IN (stopped_by, owner_id))", (user, user)) for a in v}


def _covers(settings, told, what) -> bool:
    return bool(judges(settings)) and isinstance(told, list) and set(to(settings)) <= {str(x) for x in told} and what in (ask.WHAT, ask.NAMED)


def lay_out(pipe, user: UUID, photos: list[tuple[UUID, UUID]], told: list[str], what: str, standing: bool = False) -> int:
    """Make the small copies and facts of these photos and give them to the worker. told, what: the providers and the extent somebody said yes to."""
    settings, conn = pipe.settings, pipe.conn
    if not _covers(settings, told, what):
        raise ValueError("who gets the pictures, or what is sent with them, has changed: please load the page again")
    seen = ask.open_photos(pipe, user, [a for a, _ in photos])
    owner = {a: o for a, o in photos if a in seen}
    if not owner:
        return 0
    ids = list(owner)
    known = choose.look(pipe, tuple(sorted({user, *owner.values()})), "partners", [str(a) for a in ids])
    said = ask.measured(pipe, ids)
    craft = ask.technical(pipe, said, {i: p.kind for i, p in known.items()})
    same = {i: s for o in set(owner.values()) for s in pipe.library(o).shots() for i in s}
    barred = _stopped(conn, None if standing else user)
    folder, queue, n = settings.data_dir / "score", Queue(conn, pipe.work, pipe.payer), 0
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)

    def small(path):
        try:
            return critic.picture(map_path(path, settings.path_map), critic.SMALL) if path else None
        except OSError:
            return None
    ids = [a for a in ids if str(a) in known and str(a) in said]
    with ThreadPoolExecutor(ask.WORKERS) as pool:  # some at a time, so that not all pictures are in memory at once
        pictures = [(a, x) for n0 in range(0, len(ids), 200) for a, x in _written(folder, ids[n0:n0 + 200], pool.map(small, pipe.db.previews(ids[n0:n0 + 200])))]
    for a, sha in pictures:
        i = str(a)
        kind = known[i].kind
        versions = [UUID(x) for x in same.get(i, [i])]
        if barred & {a, *versions} or conn.execute("SELECT 1 FROM almanac.refused_asset WHERE asset_id = ANY(%s)", (versions,)).fetchone():
            (folder / f"{i}.jpg").unlink(missing_ok=True)
            continue
        with conn.transaction():
            conn.execute("DELETE FROM almanac.photo_score WHERE stopped_by IS NOT NULL AND asset_id <> %s AND versions && %s AND %s IN (stopped_by, owner_id)", (a, versions, user))  # a new yes is for the shot
            new = conn.execute("INSERT INTO almanac.photo_score (asset_id, owner_id, user_id, standing, allowed_to, allowed_what, ask, versions, sha) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) "
                               "ON CONFLICT (asset_id) DO UPDATE SET user_id=excluded.user_id, standing=excluded.standing, allowed_to=excluded.allowed_to, allowed_what=excluded.allowed_what, allowed_at=now(), ask=excluded.ask, "
                               "versions=excluded.versions, sha=excluded.sha, checked_at=now(), stopped_by=NULL WHERE NOT excluded.standing AND photo_score.stopped_by IN (excluded.user_id, photo_score.owner_id) "
                               "AND excluded.user_id IN (photo_score.stopped_by, photo_score.owner_id)",
                               (a, owner[a], user, standing, told, what, Jsonb({"kind": kind, "measured": facts.of_pixels(kind, said[i]), "craft": craft.get(i), "why": known[i].why}), versions, sha)).rowcount
            if new:
                queue.enqueue("score", f"{i}:{sha[:16]}", {"photo": i, "sha": sha}, again=True)
        n += new
    return n


def _written(folder, ids, pictures) -> list[tuple[UUID, str]]:
    """[(photo, hash of its small copy)] of those that could be read. The copies are in the folder now."""
    out = []
    for a, picture in zip(ids, pictures):
        if picture:
            file = folder / f"{a}.jpg"
            file.touch(mode=0o600)
            file.write_bytes(picture)
            out.append((a, hashlib.sha256(picture).hexdigest()))
    return out


def least(settings) -> int:
    """How many photos make a run worth it. The start of the question is the same for every photo; the first one pays for it in full, and a
    little more for keeping it. Worked out so that this adds at most a tenth."""
    if settings.least is not None:
        return settings.least
    m, fixed = settings.models[judges(settings)[0]], 800
    once = m.cost(fixed, 0, written=fixed) - m.cost(fixed, 0, cached=fixed)
    return max(25, round(once / 0.1 / max(1e-12, m.cost(*TOKENS) - m.cost(fixed, 0) + m.cost(fixed, 0, cached=fixed))))


def enough(pipe, owners, trips: list[str] | None = None) -> bool:
    """Whether the new photos of all these people together are worth a run by itself: there are enough, or they have waited long enough."""
    conn, them = pipe.conn, [o for o in owners if standing(pipe.settings, profile.load(pipe.conn, o))]
    n = sum(len(waiting(pipe, o, trips, owners={o})) for o in them)
    if not n:
        conn.execute("DELETE FROM almanac.gathering WHERE kind='score'")
        return False
    since = conn.execute("INSERT INTO almanac.gathering (kind) VALUES ('score') ON CONFLICT (kind) DO UPDATE SET kind=excluded.kind RETURNING since < now() - %s * interval '1 day'", (pipe.settings.longest,)).fetchone()[0]
    return n >= least(pipe.settings) or since


def update(pipe, owner: UUID, trips: list[str] | None = None) -> int:
    """This person's own new trip photos (of these trips), if they, or an admin for everybody, said so once for all. As many as the budget still allows."""
    p = profile.load(pipe.conn, owner)
    if not standing(pipe.settings, p):
        return 0
    from almanac.ledger import Ledger
    queued = pipe.conn.execute("SELECT count(*) FROM almanac.photo_score WHERE draft IS NULL AND stopped_by IS NULL").fetchone()[0]
    room = int(max(0.0, pipe.settings.budget_usd - Ledger(pipe.conn).spent()) / max(1e-9, usd(pipe.settings))) - queued
    return lay_out(pipe, owner, waiting(pipe, owner, trips, owners={owner})[:max(0, room)], chosen(pipe.settings, p)["to"], chosen(pipe.settings, p)["what"], standing=True)


def chosen(settings, p) -> dict | None:
    """What this person said, yes or no, else what holds for everybody."""
    return (settings.score_all if p.score is None else p.score) or None


def standing(settings, p) -> bool:
    said = chosen(settings, p)
    return bool(said) and _covers(settings, said.get("to"), said.get("what"))


def recheck(pipe, user: UUID) -> None:
    """What waits on this person's yes: do they and its owner still form one library, can they open it, and is it not held back? What fails
    is not sent any more; it may be laid out again once that has changed."""
    rows = pipe.conn.execute("SELECT asset_id, owner_id FROM almanac.photo_score WHERE draft IS NULL AND stopped_by IS NULL AND user_id=%s AND checked_at < now() - interval '2 minutes'", (user,)).fetchall()
    if rows:
        fine = ask.open_photos(pipe, user, [a for a, _ in rows])
        circle = pipe.pool_members(user)
        held = {a for a, in pipe.conn.execute(f"SELECT s.asset_id FROM almanac.photo_score s JOIN almanac.moment_asset a ON a.asset_id = ANY(s.versions) WHERE s.asset_id = ANY(%s) AND a.left_out IN {HELD}", ([a for a, _ in rows],))}
        fine = {a for a, o in rows if a in fine and a not in held and (o in circle or pipe.settings.send_shared) and pipe.cloud_allowed(o)}
        pipe.conn.execute("UPDATE almanac.photo_score SET checked_at=now() WHERE asset_id = ANY(%s)", (list(fine),))
        drop(pipe, [a for a, _ in rows if a not in fine])


def drop(pipe, photos: list[UUID]) -> int:
    """Forget what was not sent yet."""
    gone = [a for a, in pipe.conn.execute("DELETE FROM almanac.photo_score WHERE draft IS NULL AND asset_id = ANY(%s) RETURNING asset_id", (photos,))]
    for a in gone:
        (pipe.settings.data_dir / "score" / f"{a}.jpg").unlink(missing_ok=True)
    return len(gone)


def stop(pipe, user: UUID, trip: str) -> int:
    """This person's word that the rest of a trip is not sent: what waits on their yes, and photos of theirs whoever said yes, or stopped
    them before: then only the owner can bring them back. It lasts, and is for every version of the shot."""
    gone = [a for a, in pipe.conn.execute("UPDATE almanac.photo_score s SET stopped_by=%s FROM almanac.trip_asset a WHERE a.asset_id = s.asset_id AND a.trip_id=%s AND s.draft IS NULL "
                                          "AND (s.stopped_by IS NULL AND s.user_id=%s OR s.owner_id=%s AND s.stopped_by IS DISTINCT FROM s.owner_id) RETURNING s.asset_id", (user, trip, user, user))]
    for a in gone:
        (pipe.settings.data_dir / "score" / f"{a}.jpg").unlink(missing_ok=True)
    return len(gone)


def use(pipe, user: UUID) -> int:
    """Choose albums and prints again where new scores came in. Free."""
    rows = pipe.conn.execute("SELECT s.asset_id, a.trip_id FROM almanac.photo_score s JOIN almanac.trip_asset a USING (asset_id) JOIN almanac.trip t ON t.id = a.trip_id "
                             "WHERE s.draft IS NOT NULL AND NOT s.used AND t.status <> 'refused' AND %s = ANY(t.members)", (user,)).fetchall()
    trips = sorted({t for _, t in rows})
    if trips:
        choose.run(pipe, trips, decided=True)  # an album in Immich changes only when somebody asks for it
        pipe.conn.execute("UPDATE almanac.photo_score SET used=true WHERE asset_id = ANY(%s)", (list({a for a, _ in rows}),))
    return len(trips)


# Whether a photo may go now, looked up before each model: laid out and unscored, not held back, in nothing somebody refused.
MAY = f"""SELECT s.owner_id, s.user_id, s.standing, s.allowed_to, s.allowed_what, s.ask, s.checked_at > now() - %s::interval FROM almanac.photo_score s
    WHERE s.asset_id=%s AND s.sha=%s AND s.draft IS NULL AND s.stopped_by IS NULL AND EXISTS (SELECT 1 FROM almanac.moment_asset a WHERE a.asset_id = s.asset_id)
    AND NOT EXISTS (SELECT 1 FROM almanac.moment_asset a JOIN almanac.moment m ON m.id = a.moment_id WHERE a.asset_id = ANY(s.versions) AND
                    (a.left_out IN {HELD} OR a.asset_id = s.asset_id AND a.left_out IS NOT NULL OR m.upload='refused'))
    AND NOT EXISTS (SELECT 1 FROM almanac.refused_asset r WHERE r.asset_id = ANY(s.versions))
    AND NOT EXISTS (SELECT 1 FROM almanac.photo_score o WHERE o.stopped_by IS NOT NULL AND o.versions && s.versions)"""


def close(said: dict, why: list[str]) -> bool:
    """Whether a second opinion could change what is chosen."""
    value = worth.album_score(int(said["score"] + 0.5), [*why, *(["group"] if worth.crowd(said["kind"]) else [])], int(said["feeling"] + 0.5))
    return abs(value - worth.RULES["album"]) < choose.RULES["second"] or said["feeling"] == worth.RULES["priceless"]["feeling"] - 1


def tidy(pipe) -> int:
    """Take away the small copies that no waiting job needs any more. The worker sees them read-only and cannot."""
    folder, n = pipe.settings.data_dir / "score", 0
    need = {p for p, in pipe.conn.execute("SELECT payload->>'photo' FROM almanac.job WHERE kind='score' AND state <> 'done'")}
    for f in folder.glob("*.jpg") if folder.is_dir() else ():
        if f.stem not in need:
            f.unlink(missing_ok=True)
            n += 1
    return n


def do(conn: psycopg.Connection, settings, gateway, queue: Queue, job, lease: float) -> None:
    """The worker's part: ask about one photo."""
    photo, sha = UUID(job.payload["photo"]), job.payload["sha"]
    file, out, kind, by = settings.data_dir / "score" / f"{photo}.jpg", [], None, []
    for m in judges(settings):
        if out and not close(critic.both(out, kind), asked.get("why") or []):
            break
        row = conn.execute(MAY, (CHECKED, photo, sha)).fetchone()
        if not row or not queue.renew(job, lease):
            return
        owner, user, by_setting, told, what, asked, fresh = row
        them = [profile.load(conn, o) for o in {owner, user}]
        if not _covers(settings, told, what) or by_setting and not standing(settings, profile.load(conn, owner)) or not all(cloud_allowed(settings.consent_mode, x.consent) for x in them):
            return
        if not fresh:
            raise NotReady("who may see these photos is checked once more first")
        picture, kind = file.read_bytes(), asked["kind"]
        if hashlib.sha256(picture).hexdigest() != sha:
            return
        request = critic.short(picture, asked["measured"], asked["craft"], ask._now(conn, settings, photo, [owner], tagger=False))
        try:
            out.append(gateway.run(settings.models[m], request, [owner]))
            by.append(m)
        except (InvalidModelOutput, RequestRejected):
            pass  # one model's bad reply does not lose the other's
    if not out:
        raise InvalidModelOutput("no critic gave a usable answer")
    conn.execute("UPDATE almanac.photo_score SET draft=%s, drafted_by=%s, scored_at=now(), work_id=%s WHERE asset_id=%s AND sha=%s", (Jsonb(critic.both(out, kind)), "+".join(by) + SHORT, job.work, photo, sha))
    with contextlib.suppress(OSError):  # the worker may see these files read-only: the runner clears them away
        file.unlink(missing_ok=True)
