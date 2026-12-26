"""Sample a real library for the bake-off, with a person approving every moment before any upload.

    python -m benchkit.family vectors   # BENCH_DSN: copy Immich's CLIP vectors out of a restored dump
    python -m benchkit.family traits    # BENCH_DSN: which photos look received or are screenshots
    python -m benchkit.family pick      # BENCH_ML_URL, BENCH_PATHS: choose moments, render small copies
    python -m benchkit.family review    # local page: label, or refuse, each moment
    python -m benchkit.family baseline  # after review: CLIP's answers, for comparison
    python -m benchkit.family odd       # BENCH_DSN: list the strays in the chosen moments
BENCH_FAMILY=family-large makes `pick-large`, `odd` and `review` use a second sample in its own folder.
Runs on the host, never in the container that holds provider keys.
"""
from __future__ import annotations

import json
import os
import random
import re
import secrets
import sys
import threading
from concurrent.futures import ProcessPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np

from benchkit import DATA
from benchkit.data import SEED, _even
from benchkit.local import _predict, _save, _unit
from benchkit.tasks import FAMILY, SAMPLE, best_photos, facets, fingerprint, jpeg, own_names, screened, sheet, taxonomy, tiles

LOCAL = DATA.parents[1] / "local"  # ids and paths stay here, outside the folder the key container sees
SENSITIVE = ["a nude or partly undressed person", "a baby or child in the bath", "a person in underwear",
             "a woman breastfeeding", "a childbirth or hospital delivery photo", "a wound, rash or medical photo",
             "a passport or identity card", "a bank card, bank statement or tax form",
             "a medical report or prescription", "a screenshot of a private chat"]
ORDINARY = ["people smiling at the camera", "a landscape", "a group of friends", "a building", "food on a table",
            "a child playing outdoors", "a street", "people at a party", "an animal", "people in winter clothes",
            "people at the beach", "a room in a house", "a car", "a portrait of a person",
            "a screenshot of a website or app", "a computer screen", "a printed document or letter",
            "a product label", "a receipt"]


def vectors():
    import psycopg
    out = LOCAL / "family-vectors"
    out.mkdir(parents=True, exist_ok=True)
    with psycopg.connect(os.environ["BENCH_DSN"]) as conn, conn.cursor(name="v") as cur:
        cur.itersize = 5000
        cur.execute("""
            select a.id::text, a."ownerId"::text, extract(epoch from a."localDateTime")::float8, f.path,
                   e.city, e.country, s.embedding::real[]
            from asset a join smart_search s on s."assetId" = a.id left join asset_exif e on e."assetId" = a.id
            join lateral (select path from asset_file where "assetId" = a.id and type = 'preview'
                          order by "isEdited" desc limit 1) f on true
            where a.type = 'IMAGE' and a."deletedAt" is null and a.visibility = 'timeline'
              and a."localDateTime" >= '2022-01-01'
            order by a."ownerId", a."localDateTime", a.id""", binary=True)
        meta, vecs = [], []
        for *row, vec in cur:
            meta.append(row)
            vecs.append(np.array(vec, dtype=np.float16))
    np.save(out / "vectors.npy", np.stack(vecs))
    (out / "meta.json").write_text(json.dumps(meta))
    print(len(meta), "photos")


def _render(job):
    """Small copies of Immich's previews, without metadata. None if any cannot be read."""
    moment, tiles, photos = job
    try:
        if tiles:
            (FAMILY / "sheets" / f"{moment}.jpg").write_bytes(sheet(tiles, 4, 256))
        for name, path in photos:
            (FAMILY / "photos" / f"{name}.jpg").write_bytes(jpeg(path, 1080))
        return moment
    except Exception:
        return None


def _share(vecs, wanted, neutral):
    logits = 100 * vecs @ np.concatenate([wanted, neutral]).T
    p = np.exp(logits - logits.max(1, keepdims=True))
    return p[:, :len(wanted)].sum(1) / p.sum(1)


def stray(name, camera, own):
    """Why a photo probably does not belong to the occasion, or None. own: most photos there have a camera."""
    if re.match(r"(?i)screen", name):
        return "screenshot"
    if not camera and own:
        return "from WhatsApp" if re.search(r"-WA\d", name) else "no camera details, probably received or saved"
    return None


def traits():
    import psycopg
    folder = LOCAL / "family-vectors"
    with psycopg.connect(os.environ["BENCH_DSN"]) as conn:
        rows = dict((r[0], r[1:]) for r in conn.execute("""
            select a.id::text, a."originalFileName", coalesce(e.make, '') <> ''
            from asset a left join asset_exif e on e."assetId" = a.id where a.type = 'IMAGE'"""))
    _write(folder / "traits.json", [rows.get(m[0], ("", False)) for m in json.loads((folder / "meta.json").read_text())])


def without_strays(ids, known):
    own = sum(known[i][1] for i in ids) > len(ids) / 2
    return [i for i in ids if not stray(*known[i], own)] or ids


def split(ids, when, vecs, gap=600, alike=0.65):
    """Cut where a pause of `gap` seconds also changes the scene; see docs/pipeline/moments-and-trips.md."""
    cuts = [(float(_unit(vecs[ids[:c]].mean(0)) @ _unit(vecs[ids[c:]].mean(0))), c)
            for c in range(2, len(ids) - 1) if when[ids[c]] - when[ids[c - 1]] >= gap]
    if not cuts or min(cuts)[0] >= alike:
        return [ids]
    c = min(cuts)[1]
    return split(ids[:c], when, vecs, gap, alike) + split(ids[c:], when, vecs, gap, alike)


def pick(activities=90, at_random=40, best=30, rounds=1, letter="f"):
    import httpx
    if any((FAMILY / f).exists() for f in ("labels.json", "screened.json", "tiles.json")):
        raise SystemExit("answers for an earlier sample exist: move eval/data/family and its results away first")
    folder = LOCAL / "family-vectors"
    meta, vecs = json.loads((folder / "meta.json").read_text()), _unit(np.load(folder / "vectors.npy"))
    with httpx.Client() as c:
        text = lambda items: np.stack([_unit(_predict(c, "textual", f"a photo of {t}")) for t in items])
        known = {f"{g}/{k}": d for g, v in taxonomy().items() if g != "other" for k, d in v["activities"].items()}
        names = list(known)
        acts, sensitive, ordinary = text(list(known.values())), text(SENSITIVE), text(ORDINARY)
    held = _share(vecs, sensitive, ordinary) > 0.3
    maps = [pair.split("=", 1) for pair in os.environ["BENCH_PATHS"].split(";")]  # container=host;...

    def host(path):
        for a, b in maps:
            if path.startswith(a + "/"):
                return b + path[len(a):]
        return ""

    owner, when = np.array([m[1] for m in meta]), np.array([m[2] for m in meta])
    starts = np.flatnonzero(np.r_[True, (owner[1:] != owner[:-1]) | (np.diff(when) > 1800)])
    known_as = json.loads((folder / "traits.json").read_text())
    moments, unreadable, used = [], 0, set()
    for path in LOCAL.glob("family*-map.json"):  # never the same day twice, in any sample
        if path.name != f"{SAMPLE}-map.json":
            used |= {i for ids in json.loads(path.read_text()).values() for i in ids}
    taken = {(m[1], int(m[2] // 86400)) for m in meta if m[0] in used}
    sessions = (without_strays(list(range(a, b)), known_as) for a, b in zip(starts, np.r_[starts[1:], len(meta)]))
    parts = [part for ids in sessions for part in split(ids, when, vecs)]
    print(f"{len(starts)} sessions, {len(parts)} moments after splitting at scene changes")
    for ids in parts:
        ok = [i for i in ids if not held[i]]
        if len(ok) < 6 or (owner[ok[0]], int(when[ok[0]] // 86400)) in taken:
            continue
        if not os.access(host(meta[ok[0]][3]), os.R_OK):
            unreadable += 1
            continue
        moments.append((ok, acts @ vecs[ok].mean(0)))
    print(f"{len(meta)} photos, {held.mean():.1%} held back, {len(moments)} moments, {unreadable} unreadable")
    rng = random.Random(SEED)
    logits = np.stack([m[1] for m in moments]) * 100
    probs = np.exp(logits - logits.max(1, keepdims=True))
    probs /= probs.sum(1, keepdims=True)
    chosen, days = {}, set()

    def take(i, why):
        day = (owner[moments[i][0][0]], int(when[moments[i][0][0]] // 86400))
        if i in chosen or day in days:
            return False
        chosen[i] = why
        days.add(day)
        return True
    for j in list(np.argsort(-probs.max(0))) * rounds:  # activities most likely to be here come first
        if len(chosen) < activities:
            any(take(int(i), "activity") for i in np.argsort(-probs[:, j]))
    order = rng.sample(range(len(moments)), len(moments))
    goal = len(chosen) + at_random
    for i in order:
        if len(chosen) == goal:
            break
        take(i, "random")
    picked = [i for i in order if i in chosen]  # shuffled, so the reviewer cannot tell which is which
    large = [i for i in picked if len(moments[i][0]) >= 16]
    large = set(large[:best])
    for sub in ("sheets", "photos"):
        (FAMILY / sub).mkdir(parents=True, exist_ok=True)
    jobs, rows, private = [], [], {}
    for n, i in enumerate(picked):
        ids, mid = moments[i][0], f"{letter}{n:03}"
        sixteen = _even(ids, 16) if i in large else []
        photos = [f"{mid}_{k:02}" for k in range(len(sixteen))]
        jobs.append((mid, [host(meta[k][3]) for k in _even(ids, 12)],
                     [(name, host(meta[k][3])) for name, k in zip(photos, sixteen)]))
        first = np.datetime64(int(when[ids[0]]), "s").item()
        places = sorted({", ".join(filter(None, meta[k][4:6])) for k in ids} - {""})[:3]
        top = np.argsort(-probs[i])[:6]
        context = "\n".join([f"Taken: {first:%A}, {first:%B}, from {first:%H}:00, "
                             f"over {(when[ids[-1]] - when[ids[0]]) / 60:.0f} minutes; {len(ids)} photos.",
                             "Place: " + ("; ".join(places) or "unknown"),
                             "Local image tagger, match strength: "
                             + ", ".join(f"{known[names[t]]} {probs[i][t]:.2f}" for t in top)])
        rows.append({"id": mid, "stages": ["event", "best"] if photos else ["event"], "photos": photos,
                     "context": context, "picked_by": chosen[i],
                     "clip": {k: round(float(p), 5) for k, p in zip(names, probs[i])}})
        private[mid] = [meta[k][0] for k in ids]
    with ProcessPoolExecutor(8) as pool:
        fine = set(pool.map(_render, jobs)) - {None}
    (FAMILY / "moments.json").write_text(json.dumps([r for r in rows if r["id"] in fine]))
    (LOCAL / f"{SAMPLE}-map.json").write_text(json.dumps(private))
    print(f"{len(fine)} moments ready ({len(jobs) - len(fine)} failed to render), "
          f"{sum(bool(r['photos']) for r in rows if r['id'] in fine)} with a best-of-16 question")


PAGE = Path(__file__).with_name("review.html")


def review(port=8765):
    moments = json.loads((FAMILY / "moments.json").read_text())
    store, lock, token = FAMILY / "labels.json", threading.Lock(), secrets.token_urlsafe(16)
    labels = json.loads(store.read_text()) if store.exists() else {}
    if any(fingerprint(m["id"]) is None for m in moments):
        raise SystemExit("run 'python -m benchkit.family odd' first: received pictures have not been looked for")
    known = {f"{s}:{m['id']}": m for m in moments for s in m["stages"]}
    drafts = {k: draft(v) for k, v in labels.items() if k.startswith("event:") and v["send"] and "facets" not in v}
    shown = [{k: v for k, v in m.items() if k not in ("clip", "picked_by")} for m in moments]  # no hints
    files = {f"sheets/{m['id']}.jpg" for m in moments} | {f"photos/{p}.jpg" for m in moments for p in m["photos"]}

    class Handler(BaseHTTPRequestHandler):
        def reply(self, code, kind="text/plain", data=b""):
            self.send_response(code)
            for k, v in (("Content-Type", kind), ("Content-Length", str(len(data))), ("Cache-Control", "no-store"),
                         ("Referrer-Policy", "no-referrer"), ("X-Content-Type-Options", "nosniff")):
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(data)

        def path_after_token(self):
            got = self.path.split("?")[0].removeprefix("/").split("/", 1)
            ok = len(got) == 2 and secrets.compare_digest(got[0].encode(), token.encode())
            return got[1] if ok else None

        def do_GET(self):
            path = self.path_after_token()
            if path == "":
                self.reply(200, "text/html; charset=utf-8", PAGE.read_bytes())
            elif path == "state":
                with lock:
                    for m in shown:
                        m["photos"] = best_photos(known[f"event:{m['id']}"], labels.get(f"event:{m['id']}"))
                    state = {"moments": shown, "labels": labels, "groups": taxonomy(), "own": own_keys(),
                             "facets": facets(), "drafts": drafts, "version": 7,
                             "prints": {m["id"]: fingerprint(m["id"]) for m in moments},
                             "tiles": {m["id"]: tiles(m["id"]) for m in moments},
                             "screened": sorted(screened()), "guesses": suggestions(labels)}
                    self.reply(200, "application/json", json.dumps(state).encode())
            elif path == "guesses":
                with lock:
                    self.reply(200, "application/json", json.dumps(suggestions(labels)).encode())
            elif path in files:
                self.reply(200, "image/jpeg", (FAMILY / path).read_bytes())
            else:
                self.reply(404)

        def do_POST(self):
            size = int(self.headers.get("Content-Length") or 0)
            path = self.path_after_token()
            if path not in ("label", "own", "screen") or not 0 < size < (100_000 if path == "screen" else 10_000):
                return self.reply(404)
            if path == "screen":
                try:
                    body = json.loads(self.rfile.read(size))
                    with lock:
                        refused, allowed = screen(body, {m["id"] for m in moments if f"event:{m['id']}" not in labels})
                        labels.update({f"event:{i}": {"send": False} for i in refused})
                        _write(store, labels)
                        _write(FAMILY / "screened.json", {"allowed": allowed})
                except (ValueError, KeyError, TypeError, AttributeError):
                    return self.reply(400)
                return self.reply(204)
            if path == "own":
                try:
                    with lock:
                        key = add_own(json.loads(self.rfile.read(size)))
                        data = json.dumps({"key": key, "groups": taxonomy(), "own": own_keys(),
                                           "facets": facets()}).encode()
                except (ValueError, KeyError, TypeError, AttributeError):
                    return self.reply(400)
                return self.reply(200, "application/json", data)
            try:
                key, label = clean(json.loads(self.rfile.read(size)), known)
            except (ValueError, KeyError, TypeError):
                return self.reply(400)
            with lock:
                labels[key] = label
                _write(store, labels)
                moment = known[key]
                data = json.dumps({"photos": best_photos(moment, labels.get(f"event:{moment['id']}"))}).encode()
            self.reply(200, "application/json", data)

        def log_message(self, *args):
            pass

    print(f"http://localhost:{port}/{token}/", flush=True)
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()


def _write(path, obj):
    tmp = path.with_suffix(".part")
    tmp.write_text(json.dumps(obj))
    tmp.rename(path)


def own_keys():
    return [f"{g}/{k}" for g, v in own_names().items() for k in ["", *v["activities"]]
            if k or g.startswith("own_")]


def draft(label):
    """An earlier answer sorted into the new dimensions. Only a suggestion: a person confirms it.

    The word lists are personal, so they live beside the labels: {"tags": {old tag: {"activity", "place",
    facet: option}}, "words": {word in the place field: {facet: option}}}.
    """
    rules = json.loads((FAMILY / "resort.json").read_text()) if (FAMILY / "resort.json").exists() else {}
    place = label.get("place", "")
    hits = [rules.get("tags", {}).get(x, {"activity": x}) for x in label["labels"]]
    hits += [hit for word, hit in rules.get("words", {}).items() if word in place.lower()]
    labels = list(dict.fromkeys(h["activity"] for h in hits if h.get("activity")))
    if len(labels) > 1:
        labels = [x for x in labels if x != "other/other"]
    return {"labels": labels[:6], "place": next((h["place"] for h in hits if h.get("place")), place),
            "facets": {f: list(dict.fromkeys(h[f] for h in hits if f in h)) for f in facets()}}


def add_own(body):
    """Add an activity, in an existing group or a new one. Returns its "group/activity" key."""
    def tidy(text):
        text = " ".join(str(text).split())[:60]
        slug = "".join(c if c.isalnum() else "_" for c in text.lower()).strip("_")
        if not slug:
            raise ValueError("empty name")
        return text, slug
    groups, store = taxonomy(), FAMILY / "own.json"
    own = json.loads(store.read_text()) if store.exists() else {}
    if body.get("facet"):
        facet = facets()[body["facet"]]
        text, slug = tidy(body["activity"])
        if slug not in facet["options"]:
            own.setdefault("@" + body["facet"], {"name": facet["name"], "activities": {}})["activities"][slug] = text
            _write(store, own)
        return f"@{body['facet']}/{slug}"
    if body.get("group") in groups:
        group, group_name = body["group"], groups[body["group"]]["name"]
    else:
        group_name, group = tidy(body["new_group"])
        group = "own_" + group
    text, slug = tidy(body["activity"])
    if slug not in groups.get(group, {"activities": {}})["activities"]:
        own.setdefault(group, {"name": group_name, "activities": {}})["activities"][slug] = text
        _write(store, own)
    return f"{group}/{slug}"


def baseline():
    """CLIP's own answers in the same format as a model's, for the report."""
    from benchkit.tasks import TASKS
    clip = {m["id"]: m["clip"] for m in json.loads((FAMILY / "moments.json").read_text())}
    for task in ("family_flat", "family_group", "family_specific"):
        rows = []
        for item in TASKS[task]():
            p = clip[item.id.split("/")[0]]
            if task == "family_group":
                answer = {}
                for k, v in p.items():
                    answer[k.split("/")[0]] = answer.get(k.split("/")[0], 0) + v
            else:
                answer = {k: v for k, v in p.items() if "group" not in item.meta or k.startswith(item.meta["group"] + "/")}
            if answer:  # activities the family added later have no CLIP score
                rows.append((item.id, item.meta, {"event": answer}))
        _save("clip-zeroshot", task, rows)


def odd():
    """Mark photos that were probably received, not taken there: no camera details among photos that have them."""
    import psycopg
    every = json.loads((LOCAL / f"{SAMPLE}-map.json").read_text())
    with psycopg.connect(os.environ["BENCH_DSN"]) as conn:
        rows = conn.execute("""
            select a.id::text, a."originalFileName", coalesce(e.make, '') <> ''
            from asset a left join asset_exif e on e."assetId" = a.id where a.id = any(%s::uuid[])""",
                            ([i for v in every.values() for i in v],)).fetchall()
    known, out = {r[0]: r[1:] for r in rows}, {}

    def strays(photos, own):
        why = ((i, stray(*known.get(p, ("", False)), own)) for i, p in enumerate(photos))
        found = {i: reason for i, reason in why if reason}
        return found if len(found) < len(photos) else {}  # a set of only screenshots is about the screenshots
    for m, ids in every.items():
        own = sum(known.get(i, ("", False))[1] for i in ids) > len(ids) / 2
        out[m] = {"n": len(_even(ids, 12)), "odd": strays(_even(ids, 12), own),
                  # Nothing could be told apart: the person is warned, and must allow the set one by one.
                  "unfiltered": not own,
                  "in_16": {k: _even(ids, 16).index(p) for k, p in enumerate(_even(ids, 12)) if p in _even(ids, 16)},
                  "odd_of_16": sorted(strays(_even(ids, 16), own))}
    _write(FAMILY / "tiles.json", out)
    print(sum(bool(v["odd"]) for v in out.values()), "sets with", sum(len(v["odd"]) for v in out.values()), "odd photos")


GUESSERS = ("fw-glm-flash", "luna", "fw-hy4-flash")


def suggestions(labels):
    """{moment: {dimension: {option: how many of the three models chose it}}} for sets not labelled yet."""
    from benchkit.report import _read
    votes = {}
    for arm in GUESSERS:
        path = DATA / "results" / f"{arm}__family_suggest.jsonl"
        for i, row in (_read(path) if path.exists() else {}).items():
            if f"event:{i}" in labels:
                continue
            mine = votes.setdefault(i, {"models": 0})
            mine["models"] += 1
            for dimension, answer in row.get("answers", {}).items():
                for option, p in (answer or {}).items():
                    if p >= 0.5:
                        mine.setdefault(dimension, {}).setdefault(option, 0)
                        mine[dimension][option] += 1
    return votes


def screen(body, unanswered):
    """(refused ids, {allowed id: fingerprint}). Only sets the page names are allowed, and only if the
    fingerprint it was showing is still the current one; anything else is simply shown again."""
    refused = unanswered & set(body["hold"])
    seen = {i: mark for i, mark in body["allow"].items()
            if i in unanswered and i not in refused and mark and mark == fingerprint(i)}
    return refused, {**{i: fingerprint(i) for i in sorted(screened() - refused)}, **seen}


def clean(body, known):
    """Accept only well-formed answers. Anything but an explicit send=true keeps the moment local."""
    key, moment = body["key"], known[body["key"]]
    if body["send"] is not True:
        return key, {"send": False}
    if key.startswith("event:"):
        groups = taxonomy()
        valid = {f"{g}/{k}" for g, v in groups.items() for k in ["", *v["activities"]]}
        chosen = [x for x in body["labels"] if x in valid]
        if not 1 <= len(chosen) <= 6:
            raise ValueError("one to six labels")
        ticked = {}
        for f, v in facets().items():
            ticked[f] = [x for x in body["facets"].get(f, []) if x in v["options"]]
            if len(ticked[f]) > v.get("max", 99):  # fewer than "min" is allowed and means "not answered"
                raise ValueError(f"{f}: wrong number of options")
        info = tiles(moment["id"])
        removed = sorted({int(i) for i in body.get("removed", []) if 0 <= int(i) < info["n"]})
        if len(removed) == info["n"]:
            raise ValueError("no photo left")
        return key, {"send": True, "removed": removed, "assisted": body.get("assisted") is True,
                     "labels": chosen, "place": str(body.get("place") or "")[:100], "facets": ticked}
    path = FAMILY / "labels.json"
    event = json.loads(path.read_text()).get(f"event:{moment['id']}") if path.exists() else None
    seen = [p for p in best_photos(moment, event) if p in set(body["shown"])]
    best = sorted(set(body["best"]) & set(seen))
    if len(best) != 4:
        raise ValueError("pick four")
    return key, {"send": True, "best": best, "shown": seen}


if __name__ == "__main__":
    {"vectors": vectors, "pick": pick, "review": review, "baseline": baseline, "odd": odd, "traits": traits,
     "pick-large": lambda: pick(activities=300, at_random=700, best=0, rounds=4, letter="g")}[sys.argv[1]]()
