"""The only process that holds keys. It takes jobs a person released, calls models, and makes approved albums.

It needs the almanac schema and the folder with contact sheets, never Immich's database or photo folders.
"""
from __future__ import annotations

import hashlib
import re
import signal
import threading
import time
from uuid import UUID

import httpx
import psycopg
from psycopg.types.json import Jsonb

from almanac import captions, detect, guests, instance, judge, known, lend, people, places, profile, taxonomy, vault, work
from almanac.config import Settings, cloud_allowed
from almanac.jobs import Job, NotReady, Queue
from almanac.ledger import BudgetExceeded
from almanac.models import ConsentDenied, Gateway, InvalidModelOutput, RequestRejected
from almanac.publish import albums, scores, stacks
from almanac.quality import score
from almanac.source.api import ImmichAPI


LEASE = 900       # seconds; longer than one model can take with all its retries
CHECKED = "10 minutes"  # how fresh the last look at Immich's sharing must be before a set is sent or an album is made


def own_names(conn, settings, owner) -> dict:
    """The person's added names, and those of whoever is in every partner group of theirs: each such group reads the
    answers. What somebody without cloud consent typed is left out."""
    shared = [set(r[0]) for r in conn.execute("SELECT DISTINCT members FROM almanac.trip WHERE %s = ANY(members) AND source = 'partners'", (owner,))]
    people = [profile.load(conn, m) for m in sorted({owner} | (set.intersection(*shared) if shared else set()))]
    return taxonomy.merge([p.own for p in people if cloud_allowed(settings.consent_mode, p.consent)])


def do_detect(conn: psycopg.Connection, settings: Settings, providers, queue: Queue, job: Job) -> None:
    payload = job.payload
    row = conn.execute("SELECT owner_id, context, allowed_sha, upload, checked_at > now() - %s::interval, ARRAY(SELECT asset_id FROM "
                       "almanac.moment_asset WHERE moment_id = id AND left_out IS NULL), allowed_to, tiles FROM almanac.moment WHERE id=%s",
                       (CHECKED, payload["moment"])).fetchone()
    if not row or row[3] != "allowed" or row[2] != payload["sha"]:
        return  # refused, rebuilt or redrawn since: the go-ahead no longer holds
    if not {settings.models[m].provider for m in settings.routes[payload["route"]].models} <= set(row[6] or ()):
        return  # the page did not name one of these providers when somebody said yes
    if not row[4]:
        raise NotReady("who may see these photos is checked once more first")
    if not re.fullmatch(r"[0-9a-f]{16}", payload["moment"]):
        raise ValueError("unexpected moment id")
    image = (settings.data_dir / "sheets" / f"{payload['moment']}.jpg").read_bytes()
    if hashlib.sha256(image).hexdigest() != payload["sha"]:
        return
    owner, level = row[0], profile.load(conn, row[0]).places or settings.places_level
    known = detect.asked(conn, payload["moment"])
    request = detect.request(row[1], image, own_names(conn, settings, owner), level, len(row[7] or ()) or None)
    for model, answer in detect.ask(Gateway(settings, conn, providers, job.work, job.id), settings, payload["route"], request, owner, known):
        conn.execute("INSERT INTO almanac.answer (moment_id, source, answer, photos, tiles, work_id) VALUES (%s,%s,%s,%s,%s,%s) "
                     "ON CONFLICT (moment_id, source) DO UPDATE SET answer=excluded.answer, photos=excluded.photos, tiles=excluded.tiles, work_id=excluded.work_id, created_at=now()",
                     (payload["moment"], model, Jsonb(answer), row[5], row[7], job.work))
        go = conn.execute("SELECT upload = 'allowed' AND allowed_sha = %s FROM almanac.moment WHERE id=%s",
                          (payload["sha"], payload["moment"])).fetchone()
        if not (go and go[0] and queue.renew(job, LEASE)):
            return  # refused meanwhile, or another worker has the job: ask no more models


def judge_provider(settings: Settings) -> set[str]:
    return {settings.models[settings.judge].provider} if settings.judge else set()


def stopped(conn, settings: Settings, moments, sheets, photos, level, names, signs, members, providers: set[str]) -> str | None:
    """Why this card may not be sent, or None. Raises NotReady while sharing has not been looked at again."""
    order, rests_on, them = places.LEVELS.index, sorted(sheets), [profile.load(conn, m) for m in members]
    if not set(moments) <= set(sheets) or not captions.standing(conn, [sheets])[0]:
        return "withdrawn"
    counted = {r[0] for r in conn.execute("SELECT asset_id FROM almanac.moment_asset WHERE moment_id = ANY(%s) AND left_out IS NULL", (moments,))}
    if not set(photos) <= counted:
        return "held back"
    now = profile.told(them, settings)
    if level is None or order(level) > min(order(x.places or settings.places_level) for x in them) or names > now[0] or signs > now[1]:
        return "settings"  # they tell less now than this card does
    if conn.execute("SELECT 1 FROM almanac.moment WHERE id = ANY(%s) AND (%s::text[] <@ allowed_to) IS NOT TRUE", (rests_on, sorted(providers))).fetchone():
        return "provider"
    if conn.execute("SELECT 1 FROM almanac.moment WHERE id = ANY(%s) AND (checked_at > now() - %s::interval) IS NOT TRUE", (rests_on, CHECKED)).fetchone():
        raise NotReady("who may see these photos is checked once more first")
    return None


def given_up(conn, captions_: list[str]) -> bool:
    """Whether one of these texts does not come in this run: its writing was stopped, and nobody asks for it any more. What waits for it would wait for ever."""
    return conn.execute("SELECT EXISTS (SELECT 1 FROM almanac.caption c WHERE c.id = ANY(%s) AND c.stopped IS NOT NULL AND NOT EXISTS (SELECT 1 FROM almanac.job j WHERE j.kind='caption' "
                        "AND j.state IN ('queued','running') AND j.payload->>'caption' = c.id))", (captions_,)).fetchone()[0]


def do_weigh(conn: psycopg.Connection, settings: Settings, providers, queue: Queue, job: Job) -> None:
    """How much each occasion of a trip will matter, all judged together from facts and finished captions. No picture is sent."""
    if not settings.judge:
        return
    model, asked = settings.models[settings.judge], []
    members = conn.execute("SELECT members FROM almanac.trip WHERE id=%s", (job.payload["trip"],)).fetchone()
    for cid, moments, sheets, photos, level, names, signs, owners, card, answer in conn.execute(
            "SELECT c.id, moments, sheets, photos, level, c.names, c.signs, owners, card, (SELECT answer FROM almanac.caption_text t WHERE t.caption_id = c.id "
            "AND t.names <= c.names AND t.signs <= c.signs AND NOT 'empty' = ANY(t.problems) ORDER BY t.variant = 'immich' DESC, t.voice = %s DESC, t.better DESC NULLS LAST, t.created_at LIMIT 1) "
            "FROM almanac.caption c WHERE trip_id=%s AND kind='occasion' ORDER BY position, id", (job.payload["voice"], job.payload["trip"])).fetchall():
        if stopped(conn, settings, moments, sheets, photos, level, names, signs, members[0], {model.provider}):
            continue
        if answer is None:
            if given_up(conn, [cid]):
                continue
            raise NotReady("the occasions are written first")
        asked.append((cid, owners, card, captions.words(answer)))
    if asked:
        said = Gateway(settings, conn, providers, job.work, job.id).run(model, judge.about_weight([(card, text) for _, _, card, text in asked]), sorted({o for _, them, *_ in asked for o in them}))
        with conn.cursor() as cur:
            cur.executemany("UPDATE almanac.caption SET weight=%s WHERE id=%s", [(said[f"o{n}"], cid) for n, (cid, *_) in enumerate(asked, 1)])


# All that a caption is written from. A text is stored only if this is still what it was when the writing began.
BASIS = "md5(ROW(kind, moments, photos, owners, builds_on, card, people, sha, sheets, level, names, signs)::text)"


def do_caption(conn: psycopg.Connection, settings: Settings, providers, queue: Queue, job: Job) -> None:
    """Write one caption in one voice, or with "check" look again at one that is there. What the check here or the judge is sure is
    wrong is asked for once more; what is left is a flag for a person, not a reason to hide the text. Whatever stops the writing is noted,
    and the page shows it."""
    p = job.payload
    row = conn.execute("SELECT kind, moments, owners, builds_on, card, sha, sheets, photos, level, people, names, signs, "
                       f"(SELECT members FROM almanac.trip WHERE id = trip_id), {BASIS} FROM almanac.caption WHERE id=%s", (p["caption"],)).fetchone()
    if not row or not re.fullmatch(r"[0-9a-f]{16}", p["caption"]) or "voice" not in p:
        return
    kind, moments, owners, builds_on, card, sha, sheets, photos, level, people, names, signs, members, basis = row
    sources = []
    model = settings.models[p["model"]]

    def stop(why: str) -> None:
        conn.execute("UPDATE almanac.caption SET stopped=%s WHERE id=%s", (why, p["caption"]))

    if why := stopped(conn, settings, moments, sheets, photos, level, names, signs, members, {model.provider} | judge_provider(settings)):
        return stop(why)
    image = None
    if sha:
        own = settings.data_dir / "sheets" / f"cap-{p['caption']}.jpg"
        image = (own if len(moments) > 1 or kind == "photo" else settings.data_dir / "sheets" / f"{moments[0]}.jpg").read_bytes()
        if hashlib.sha256(image).hexdigest() != sha:
            return stop("redrawn")
    if builds_on:
        found = conn.execute(
            "SELECT DISTINCT ON (c.id) c.id, t.answer, t.problems, c.card, t.variant FROM almanac.caption c JOIN almanac.caption_text t ON t.caption_id = c.id WHERE c.id = ANY(%s) AND (%s OR t.voice=%s OR t.variant='immich') AND t.names <= %s AND t.signs <= %s AND (%s OR t.judged IS NOT NULL OR t.variant='immich') "
            "ORDER BY c.id, t.variant = 'immich' DESC, (t.voice=%s) DESC, t.better DESC NULLS LAST, t.created_at", (builds_on, p["sample"], p["voice"], names, signs, not p.get("check"), p["voice"])).fetchall()  # none that was told more than this one may be
        done, sources = {i: (a, bad, c) for i, a, bad, c, _ in found}, [(i, variant, a) for i, a, _, _, variant in found]
        if len(done) < len(builds_on) and not p["sample"]:
            if given_up(conn, [i for i in builds_on if i not in done]):
                return stop("occasions")  # the next run writes those first, and then this
            raise NotReady("the occasions are written first")
        card = {**card, "written": [(f"{c['measured'][0]}: " if kind == "album" else "") + (captions.plain(c) if "empty" in bad else captions.words(a))
                                    for a, bad, c in (done[i] for i in builds_on if i in done)],
                "doubtful": sorted({n for _, bad, _ in done.values() for n in captions.doubtful(bad)})}
    if names:
        card = captions.with_names(card, people)
    gateway, ask = Gateway(settings, conn, providers, job.work, job.id), lambda fault=None: captions.request(kind, card, image, fault, p["prompt"], names)
    variant, old = f"{p['model']}:{p['voice']}", None
    if p.get("check"):
        old = conn.execute("SELECT answer, better FROM almanac.caption_text WHERE caption_id=%s AND variant=%s AND prompt=%s AND names <= %s AND signs <= %s",
                           (p["caption"], variant, captions.version(kind, p["prompt"]), names, signs)).fetchone()
        if not old:
            return
    answer = old[0] if old else gateway.run(model, ask(), owners)
    bad, mine = captions.problems(kind, card, answer), not (old and old[1])  # what a person picked is only flagged
    if mine and (wrong := captions.must_fix(bad)) and queue.renew(job, LEASE):
        answer = gateway.run(model, ask("; ".join(wrong)), owners)
        bad = captions.problems(kind, card, answer)
    said = look(answer) if (look := judged_by(gateway, settings, kind, card, image, owners)) else None
    if said:
        if mine and (wrong := judge.faults(answer, said) or judge.dull(said)) and queue.renew(job, LEASE):
            second = gateway.run(model, ask("; ".join(wrong)), owners)
            found = captions.problems(kind, card, second)
            if not captions.must_fix(found) and (again := look(second)) and judge.better((second, again), (answer, said)):
                answer, said, bad = second, again, found
        bad = [*bad, *judge.faults(answer, said)]
    with conn.transaction():
        same = conn.execute(f"SELECT {BASIS} FROM almanac.caption WHERE id=%s FOR UPDATE", (p["caption"],)).fetchone()
        if same != (basis,) or not all(conn.execute("SELECT 1 FROM almanac.caption_text WHERE caption_id=%s AND variant=%s AND answer=%s", (i, v, Jsonb(a))).fetchone()
                                       for i, v, a in sources):
            raise NotReady("the photos or facts changed while this was written")  # not stored; it starts again from what is there now
        store(conn, p, kind, variant, old, answer, bad, said, names, signs, job.work)


def store(conn, p, kind, variant, old, answer, bad, said, names, signs, run=None) -> None:
    if old and answer == old[0]:
        conn.execute("UPDATE almanac.caption_text SET problems=%s, judged=%s WHERE caption_id=%s AND variant=%s", (bad, Jsonb(said) if said else None, p["caption"], variant))
    else:
        conn.execute("INSERT INTO almanac.caption_text (caption_id, variant, voice, prompt, answer, problems, names, signs, judged, work_id) SELECT id, %s, %s, %s, %s, %s, %s, %s, %s, %s FROM almanac.caption WHERE id=%s "
                     "ON CONFLICT (caption_id, variant) DO UPDATE SET answer=excluded.answer, prompt=excluded.prompt, problems=excluded.problems, names=excluded.names, signs=excluded.signs, judged=excluded.judged, work_id=excluded.work_id, verdict=NULL, better=NULL, created_at=now()",
                     (variant, p["voice"], captions.version(kind, p["prompt"]), Jsonb(answer), bad, names, signs, Jsonb(said) if said else None, run, p["caption"]))
    conn.execute("UPDATE almanac.caption SET stopped=NULL WHERE id=%s", (p["caption"],))


def judged_by(gateway: Gateway, settings: Settings, kind: str, card: dict, image, owners):
    """Asks the decision model about an answer, or None without one. A question it refuses never costs somebody their caption."""
    if not settings.judge:
        return None

    def look(answer: dict) -> dict | None:
        try:
            return gateway.run(settings.models[settings.judge], judge.about_text(kind, card, answer, image), owners) if captions.words(answer) else None
        except (InvalidModelOutput, RequestRejected):
            return None
    return look


def do_publish(conn: psycopg.Connection, settings: Settings, payload: dict) -> None:
    row = conn.execute("SELECT members, status, checked_at > now() - %s::interval, approved_by, (SELECT owner_id FROM almanac.change WHERE op='create_album' AND "
                       "status='applied' AND target->>'trip'=trip.id ORDER BY id DESC LIMIT 1) FROM almanac.trip WHERE id=%s",
                       (CHECKED, payload["trip"])).fetchone()
    if not row:
        return
    # Never somebody else's key: the album is of whoever said yes, and only its owner can take it back.
    whose = row[4] if any(payload.get(k) for k in ("undo", "update", "readers")) else row[3]
    key = next((k for m in ([whose] if whose else row[0]) if (k := vault.key(conn, settings, m))), None)
    if key is None:
        raise NotReady("whoever asked for this album has no Immich key yet" if whose else "nobody on this trip has added an Immich key")
    # A guest sees the whole album. So only somebody whose photos are added by themselves, or when an admin asked for
    # this very album and may say yes for others. Never against the no of somebody whose photos are in it.
    asked, adds = settings.admins_lend and payload.get("guests"), lend.adding(conn, settings)
    refused = lend.refusing(conn, payload["trip"])
    guest = (lambda o: ImmichAPI(settings.immich_url, k) if (asked or o in adds) and (k := vault.key(conn, settings, o)) else None) if not refused and (asked or adds) else None
    if payload.get("undo"):
        albums.take_back(conn, ImmichAPI(settings.immich_url, key), payload["trip"])
    elif payload.get("readers"):
        if not refused:
            invited(conn, settings, key, payload["trip"])
    elif (row[1] == "approved" or payload.get("update")) and not row[2]:
        # This process cannot read who shares with whom. The page can, and does while it is open.
        raise NotReady("who may see these photos is checked once more first, which happens while this page is open")
    elif payload.get("update"):
        albums.update(conn, api := ImmichAPI(settings.immich_url, key), payload["trip"], guest)
        guests.tidy(conn, api, payload["trip"])
    else:
        albums.make(conn, ImmichAPI(settings.immich_url, key), payload["trip"], guest)
    scores.queue(conn, settings)


def invited(conn, settings, key, trip) -> None:
    try:
        albums.invite(conn, ImmichAPI(settings.immich_url, key), trip)
    except httpx.HTTPStatusError as e:
        if e.response.status_code == 403:
            raise NotReady("the album owner's Immich key may not take people off an album yet") from None
        raise


def do_stack(conn: psycopg.Connection, settings: Settings, payload: dict) -> None:
    """Only with the key of the person whose photos these are, and only while they want it."""
    owner = UUID(payload["owner"])
    if not payload.get("undo") and not profile.load(conn, owner).stacks:
        return
    if not payload.get("undo") and conn.execute("SELECT 1 FROM almanac.job WHERE kind='stack' AND state IN ('queued','running') AND payload->>'owner'=%s "
                                                "AND (payload->>'undo')::boolean", (str(owner),)).fetchone():
        raise NotReady("the stacks made before are taken apart first")
    key = vault.key(conn, settings, owner)
    if key is None:
        raise NotReady("there is no Immich key of yours yet")
    api = ImmichAPI(settings.immich_url, key)
    try:
        stacks.take_back(conn, api, owner) if payload.get("undo") else stacks.make(conn, api, owner, payload["shots"])
    except httpx.HTTPStatusError as e:
        if e.response.status_code == 403:
            raise NotReady("your Immich key may not stack photos yet") from None
        raise


def handle(conn, settings, providers, queue: Queue, job: Job) -> None:
    try:
        settings = instance.over(settings, conn)
        if job.kind == "publish":
            do_publish(conn, settings, job.payload)
        elif job.kind == "stack":
            do_stack(conn, settings, job.payload)
        elif job.kind == "lend":
            i = UUID(job.payload["lent"])
            row = conn.execute("SELECT owner_id FROM almanac.lent WHERE id=%s", (i,)).fetchone()
            if row:
                lend.do(conn, settings, vault.key(conn, settings, row[0]), i)
        elif job.kind == "name":
            owner = UUID(job.payload["owner"])
            people.do(conn, settings, vault.key(conn, settings, owner), owner, UUID(job.payload["person"]))
        elif job.kind == "face":
            owner = UUID(job.payload["owner"])
            known.do(conn, settings, vault.key(conn, settings, owner), owner)
        elif job.kind == "mail":
            guests.do(conn, settings, lambda u: vault.key(conn, settings, u), job.payload)
        elif job.kind == "note":
            owner = UUID(job.payload["owner"])
            scores.do(conn, settings, vault.key(conn, settings, owner), owner, lambda: queue.renew(job, LEASE))
        elif job.kind == "score":
            score.do(conn, settings, Gateway(settings, conn, providers, job.work, job.id), queue, job, LEASE)
        else:
            {"detect": do_detect, "caption": do_caption, "weigh": do_weigh}[job.kind](conn, settings, providers, queue, job)
        queue.complete(job)
    except BudgetExceeded as e:
        queue.release(job, str(e), retry_in=600)
    except ConsentDenied:
        queue.complete(job)  # withdrawn: nothing to do, and nothing was sent
    except NotReady as e:
        queue.release(job, str(e), retry_in=20)
    except httpx.HTTPStatusError as e:  # status only: a request in an error message could hold a key
        if e.response.status_code == 401 and e.request.url.host == httpx.URL(settings.immich_url or "").host:
            queue.release(job, vault.REFUSED, retry_in=60)  # what somebody asked for must not be lost because keys are being changed
            return
        queue.fail(job, f"HTTP {e.response.status_code} from {e.request.url.host}", retry_in=30)
    except httpx.TransportError as e:
        queue.fail(job, f"{type(e).__name__} while calling a service", retry_in=30)
    except Exception as e:
        queue.fail(job, f"{type(e).__name__}: {e}", retry_in=30)


class Door:
    """Where threads with nothing to do wait. Only one of them looks for work, with one question for all kinds, and wakes the others when there is some:
    a dozen that each look for themselves keep the database busy day and night."""
    EVERY = 3  # seconds

    def __init__(self, kinds: list[str], stop: threading.Event):
        self.kinds, self.stop, self._looks, self._some, self.buried = kinds, stop, threading.Lock(), threading.Condition(), 0.0

    def wait(self, queue: Queue) -> None:
        if not self._looks.acquire(blocking=False):
            with self._some:
                self._some.wait(self.EVERY * 10)  # not for ever: who looks may have lost the database
            return
        try:
            while True:
                if time.monotonic() - self.buried > 60:
                    queue.bury()
                    self.buried = time.monotonic()
                if self.stop.wait(self.EVERY) or queue.waiting(self.kinds):
                    break
        finally:
            self._looks.release()
            with self._some:
                self._some.notify_all()


def run(settings: Settings, dsn: str, providers, workers: int = 12, once: bool = False) -> None:
    """Work until stopped, or with once=True until nothing is ready."""
    stop = threading.Event()
    if threading.current_thread() is threading.main_thread():
        for s in (signal.SIGTERM, signal.SIGINT):
            signal.signal(s, lambda *_: stop.set())

    def loop(door):
        while not stop.is_set():
            try:
                with psycopg.connect(dsn, autocommit=True) as conn:
                    queue = Queue(conn)
                    while not stop.is_set():
                        job = next((j for k in door.kinds if (j := queue.claim(k, lease_seconds=LEASE))), None)
                        if job:
                            handle(conn, settings, providers, queue, job)
                        elif once:
                            return
                        else:
                            door.wait(queue)
            except psycopg.OperationalError:  # the database restarted
                if once:
                    raise
                time.sleep(5)

    def beat():  # the page shows whether anybody works, and with which keys: their names, never the keys
        while not stop.is_set():
            try:
                with psycopg.connect(dsn, autocommit=True) as conn:
                    while not stop.is_set():
                        work.alive(conn, "worker", {"providers": sorted(providers), "workers": workers, "mail": bool(guests.post()), "does": ["face", "lend", "mail", "name", "note", "publish", "stack"], "albums": vault.people(conn)})
                        stop.wait(10)
            except psycopg.Error:
                stop.wait(5)
    # Albums one at a time: they must not wait behind hundreds of detections, nor race each other.
    threads = [threading.Thread(target=loop, args=(Door(["lend", "publish", "mail", "stack", "note", "name", "face"], stop),))]
    models = Door(["detect", "caption", "weigh", "score"], stop)
    threads += [threading.Thread(target=loop, args=(models,)) for _ in range(workers)]
    threads.append(threading.Thread(target=beat, daemon=True))
    for t in threads:
        t.start()
    for t in threads[:-1]:
        t.join()
