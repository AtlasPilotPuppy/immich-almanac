"""The only process that holds keys. It takes jobs a person released, calls models, and makes approved albums.

It needs the almanac schema and the folder with contact sheets, never Immich's database or photo folders.
"""
from __future__ import annotations

import hashlib
import re
import signal
import threading
import time

import httpx
import psycopg
from psycopg.types.json import Jsonb

from almanac import captions, detect, places, profile, taxonomy
from almanac.config import Settings, cloud_allowed, env_secret
from almanac.jobs import Job, NotReady, Queue
from almanac.ledger import BudgetExceeded
from almanac.models import ConsentDenied, Gateway
from almanac.publish import albums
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
                       "almanac.moment_asset WHERE moment_id = id AND left_out IS NULL), allowed_to FROM almanac.moment WHERE id=%s",
                       (CHECKED, payload["moment"])).fetchone()
    if not row or row[3] != "allowed" or row[2] != payload["sha"]:
        return  # refused, rebuilt or redrawn since: the go-ahead no longer holds
    if not {settings.models[m].provider for m in settings.routes[payload["route"]].models} <= set(row[6] or ()):
        return  # the page did not name one of these providers when somebody said yes
    if not row[4]:
        raise NotReady("sharing is checked once more before a set is sent: open the page")
    if not re.fullmatch(r"[0-9a-f]{16}", payload["moment"]):
        raise ValueError("unexpected moment id")
    image = (settings.data_dir / "sheets" / f"{payload['moment']}.jpg").read_bytes()
    if hashlib.sha256(image).hexdigest() != payload["sha"]:
        return
    owner, level = row[0], profile.load(conn, row[0]).places or settings.places_level
    known = dict(conn.execute("SELECT source, answer FROM almanac.answer WHERE moment_id=%s", (payload["moment"],)).fetchall())
    request = detect.request(row[1], image, own_names(conn, settings, owner), level)
    for model, answer in detect.ask(Gateway(settings, conn, providers), settings, payload["route"], request, owner, known):
        conn.execute("INSERT INTO almanac.answer (moment_id, source, answer, photos) VALUES (%s,%s,%s,%s) "
                     "ON CONFLICT (moment_id, source) DO UPDATE SET answer=excluded.answer, photos=excluded.photos, created_at=now()",
                     (payload["moment"], model, Jsonb(answer), row[5]))
        go = conn.execute("SELECT upload = 'allowed' AND allowed_sha = %s FROM almanac.moment WHERE id=%s",
                          (payload["sha"], payload["moment"])).fetchone()
        if not (go and go[0] and queue.renew(job, LEASE)):
            return  # refused meanwhile, or another worker has the job: ask no more models


def do_caption(conn: psycopg.Connection, settings: Settings, providers, queue: Queue, job: Job) -> None:
    """Write one caption in one voice. The check asks once more for what is surely wrong; what is left is a flag for a person, not a reason
    to hide the text. Whatever stops the writing is noted, and the page shows it."""
    p = job.payload
    row = conn.execute("SELECT kind, moments, owners, builds_on, card, sha, sheets, photos, level, people, names, signs, "
                       "(SELECT members FROM almanac.trip WHERE id = trip_id) FROM almanac.caption WHERE id=%s", (p["caption"],)).fetchone()
    if not row or not re.fullmatch(r"[0-9a-f]{16}", p["caption"]) or "voice" not in p:
        return
    kind, moments, owners, builds_on, card, sha, sheets, photos, level, people, names, signs, members = row
    order, rests_on, them, model = places.LEVELS.index, sorted(sheets), [profile.load(conn, m) for m in members], settings.models[p["model"]]

    def stop(why: str) -> None:
        conn.execute("UPDATE almanac.caption SET stopped=%s WHERE id=%s", (why, p["caption"]))

    if not set(moments) <= set(sheets) or not captions.standing(conn, [sheets])[0]:
        return stop("withdrawn")
    counted = {r[0] for r in conn.execute("SELECT asset_id FROM almanac.moment_asset WHERE moment_id = ANY(%s) AND left_out IS NULL", (moments,))}
    if not set(photos) <= counted:
        return stop("held back")
    now = profile.told(them, settings)
    if level is None or order(level) > min(order(x.places or settings.places_level) for x in them) or names > now[0] or signs > now[1]:
        return stop("settings")  # they tell less now than this card does
    if conn.execute("SELECT 1 FROM almanac.moment WHERE id = ANY(%s) AND (%s = ANY(allowed_to)) IS NOT TRUE", (rests_on, model.provider)).fetchone():
        return stop("provider")
    if conn.execute("SELECT 1 FROM almanac.moment WHERE id = ANY(%s) AND (checked_at > now() - %s::interval) IS NOT TRUE", (rests_on, CHECKED)).fetchone():
        raise NotReady("sharing is checked once more before anything is sent: open the page")
    image = None
    if sha:
        own = settings.data_dir / "sheets" / f"cap-{p['caption']}.jpg"
        image = (own if len(moments) > 1 or kind == "photo" else settings.data_dir / "sheets" / f"{moments[0]}.jpg").read_bytes()
        if hashlib.sha256(image).hexdigest() != sha:
            return stop("redrawn")
    if builds_on:
        done = {i: (a, bad, c) for i, a, bad, c in conn.execute(
            "SELECT DISTINCT ON (c.id) c.id, t.answer, t.problems, c.card FROM almanac.caption c JOIN almanac.caption_text t ON t.caption_id = c.id WHERE c.id = ANY(%s) AND (%s OR t.voice=%s) AND t.names <= %s AND t.signs <= %s "
            "ORDER BY c.id, (t.voice=%s) DESC, t.better DESC NULLS LAST, t.created_at", (builds_on, p["sample"], p["voice"], names, signs, p["voice"]))}  # none that was told more than this one may be
        if len(done) < len(builds_on) and not p["sample"]:
            raise NotReady("the occasions are written first")
        card = {**card, "written": [(f"{c['measured'][0]}: " if kind == "album" else "") + (captions.plain(c) if "empty" in bad else captions.words(a))
                                    for a, bad, c in (done[i] for i in builds_on if i in done)],
                "doubtful": sorted({n for _, bad, _ in done.values() for n in captions.doubtful(bad)})}
    if names:
        card = captions.with_names(card, people)
    gateway, ask = Gateway(settings, conn, providers), lambda fault=None: captions.request(kind, card, image, fault, p["prompt"], names)
    answer = gateway.run(model, ask(), owners)
    bad = captions.problems(kind, card, answer)
    if (wrong := captions.must_fix(bad)) and queue.renew(job, LEASE):
        answer = gateway.run(model, ask("; ".join(wrong)), owners)
        bad = captions.problems(kind, card, answer)
    conn.execute("INSERT INTO almanac.caption_text (caption_id, variant, voice, prompt, answer, problems, names, signs) SELECT id, %s, %s, %s, %s, %s, %s, %s FROM almanac.caption WHERE id=%s "
                 "ON CONFLICT (caption_id, variant) DO UPDATE SET answer=excluded.answer, prompt=excluded.prompt, problems=excluded.problems, names=excluded.names, signs=excluded.signs, verdict=NULL, better=NULL, created_at=now()",
                 (f"{p['model']}:{p['voice']}", p["voice"], captions.version(kind, p["prompt"]), Jsonb(answer), bad, names, signs, p["caption"]))
    conn.execute("UPDATE almanac.caption SET stopped=NULL WHERE id=%s", (p["caption"],))


def do_publish(conn: psycopg.Connection, settings: Settings, payload: dict) -> None:
    row = conn.execute("SELECT members, status, checked_at > now() - %s::interval FROM almanac.trip WHERE id=%s",
                       (CHECKED, payload["trip"])).fetchone()
    if not row:
        return
    name = next((settings.immich_keys[str(m)] for m in row[0] if str(m) in settings.immich_keys), None)
    if name is None:
        raise NotReady("nobody on this trip has added an Immich key")
    if payload.get("undo"):
        albums.take_back(conn, ImmichAPI(settings.immich_url, env_secret(name)), payload["trip"])
    elif row[1] == "approved" and not row[2]:
        # This process cannot read who shares with whom. The page can, and does while it is open.
        raise NotReady("sharing is checked once more before the album is made: open the page")
    else:
        albums.make(conn, ImmichAPI(settings.immich_url, env_secret(name)), payload["trip"])


def handle(conn, settings, providers, queue: Queue, job: Job) -> None:
    try:
        if job.kind == "publish":
            do_publish(conn, settings, job.payload)
        else:
            {"detect": do_detect, "caption": do_caption}[job.kind](conn, settings, providers, queue, job)
        queue.complete(job)
    except BudgetExceeded as e:
        queue.release(job, str(e), retry_in=600)
    except ConsentDenied:
        queue.complete(job)  # withdrawn: nothing to do, and nothing was sent
    except NotReady as e:
        queue.release(job, str(e), retry_in=20)
    except httpx.HTTPStatusError as e:  # status only: a request in an error message could hold a key
        queue.fail(job, f"HTTP {e.response.status_code} from {e.request.url.host}", retry_in=30)
    except httpx.TransportError as e:
        queue.fail(job, f"{type(e).__name__} while calling a service", retry_in=30)
    except Exception as e:
        queue.fail(job, f"{type(e).__name__}: {e}", retry_in=30)


def run(settings: Settings, dsn: str, providers, workers: int = 12, once: bool = False) -> None:
    """Work until stopped, or with once=True until nothing is ready."""
    stop = threading.Event()
    if threading.current_thread() is threading.main_thread():
        for s in (signal.SIGTERM, signal.SIGINT):
            signal.signal(s, lambda *_: stop.set())

    def loop(kinds):
        while not stop.is_set():
            try:
                with psycopg.connect(dsn, autocommit=True) as conn:
                    queue = Queue(conn)
                    while not stop.is_set():
                        job = next((j for k in kinds if (j := queue.claim(k, lease_seconds=LEASE))), None)
                        if job:
                            handle(conn, settings, providers, queue, job)
                        elif once:
                            return
                        else:
                            stop.wait(3)
            except psycopg.OperationalError:  # the database restarted
                if once:
                    raise
                time.sleep(5)
    # Albums one at a time: they must not wait behind hundreds of detections, nor race each other.
    threads = [threading.Thread(target=loop, args=(["publish"],))]
    threads += [threading.Thread(target=loop, args=(["detect", "caption"],)) for _ in range(workers)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
