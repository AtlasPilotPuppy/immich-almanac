"""Free baselines: Immich's own CLIP model, a public aesthetic head, blur, and small learned heads.

    BENCH_ML_URL=http://<ml container>:3003 python -m benchkit.local embed|score
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import sys
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor

import httpx
import numpy as np
from PIL import Image

from benchkit import DATA
from benchkit.data import _get
from benchkit.tasks import EVENTS, _load, jpeg

MODEL = "ViT-B-32__openai"
HEAD = "https://raw.githubusercontent.com/LAION-AI/aesthetic-predictor/main/sa_0_4_vit_b_32_linear.pth"
HEAD_SHA = "c7b14cead230694acc7b9447974d3cad78003c72da032e402a303b6c2429e85f"


def _unit(x):
    x = np.asarray(x, dtype=np.float32)
    return x / np.linalg.norm(x, axis=-1, keepdims=True)


def _predict(client, kind, payload):
    entries = json.dumps({"clip": {kind: {"modelName": MODEL}}})
    files = {"image": payload} if kind == "visual" else None
    data = {"entries": entries} | ({"text": payload} if kind == "textual" else {})
    r = client.post(os.environ["BENCH_ML_URL"] + "/predict", data=data, files=files, timeout=120)
    r.raise_for_status()
    return np.array(json.loads(r.json()["clip"]), dtype=np.float32)


def sharpness(path) -> float:
    image = Image.open(path).convert("L")
    image.thumbnail((512, 512))
    g = np.asarray(image, dtype=np.float32)
    lap = -4 * g[1:-1, 1:-1] + g[:-2, 1:-1] + g[2:, 1:-1] + g[1:-1, :-2] + g[1:-1, 2:]
    return float(np.log(lap.var() + 1))


def _paths():
    for rows in _load("albums").values():
        for key, _ in rows:
            yield key, DATA / "cufed" / "images" / f"{key}.jpg"
    if (DATA / "quality.json").exists():
        for p in _load("quality"):
            yield p["id"], DATA / "koniq" / "images" / p["id"]


def features():
    out = {}
    for path in sorted((DATA / "features").glob("*.npz")):
        with np.load(path) as z:
            out.update({k: z[k] for k in z.files})
    return out


def embed(batch=400):
    """Resumable: each finished batch is its own file."""
    store = DATA / "features"
    store.mkdir(exist_ok=True)
    have = features()
    todo = [(k, p) for k, p in _paths() if k not in have and p.exists()]
    with httpx.Client() as client, ThreadPoolExecutor(12) as pool:
        def one(kp):
            key, path = kp
            return key, np.append(_unit(_predict(client, "visual", jpeg(path, 512))), sharpness(path))
        for i in range(0, len(todo), batch):
            start = time.monotonic()
            done = dict(pool.map(one, todo[i:i + batch]))
            np.savez(store / f"{time.time_ns()}.npz", **done)
            print(f"{i + len(done)} of {len(todo)}, {len(done) / (time.monotonic() - start):.0f}/s", flush=True)


def aesthetic_head():
    path = DATA / "aesthetic_head.pth"
    if not path.exists():
        path.write_bytes(_get(HEAD))
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != HEAD_SHA:
        raise ValueError("aesthetic head changed")
    z = zipfile.ZipFile(io.BytesIO(raw))  # two plain float arrays: no unpickling
    return np.frombuffer(z.read("archive/data/0"), "<f4"), np.frombuffer(z.read("archive/data/1"), "<f4")[0]


def ridge(x, y, alpha):
    mean = x.mean(0)
    a = x - mean
    w = np.linalg.solve(a.T @ a + alpha * np.eye(x.shape[1]), a.T @ (y - y.mean()))
    return lambda q: (q - mean) @ w + y.mean()


def _save(arm, task, rows):
    path = DATA / "results" / f"{arm}__{task}.jsonl"
    path.parent.mkdir(exist_ok=True)
    path.write_text("".join(json.dumps({"id": i, "meta": m, "answers": a, "usd": 0.0}) + "\n" for i, m, a in rows))


def score():
    feats = features()
    emb = {k: v[:512] for k, v in feats.items()}
    blur = {k: float(v[512]) for k, v in feats.items()}
    with httpx.Client() as client:
        text = lambda s: _unit(_predict(client, "textual", s))
        events = {k: text(f"a photo of a {d}") for k, d in EVENTS.items()}
        good, bad = text("a sharp, well exposed, beautiful photo"), text("a blurry, dark, badly taken photo")
    names, matrix = list(events), np.stack(list(events.values()))

    rows, tags = [], {}
    for a in _load("events"):
        logits = 100 * matrix @ np.mean([emb[k] for k in a["images"]], axis=0)
        p = np.exp(logits - logits.max())
        p /= p.sum()
        rows.append((a["id"], {"labels": a["labels"]}, {"event": dict(zip(names, map(float, p)))}))
        tags[a["id"]] = [f"{names[i]}: {p[i]:.2f}" for i in np.argsort(-p)[:6]]
    _save("clip-zeroshot", "event", rows)
    (DATA / "local_event_tags.json").write_text(json.dumps(tags))

    w, b = aesthetic_head()
    albums = _load("albums")
    # Learned head: predict importance relative to the album; the album being scored is never in training.
    centre = {a: np.mean([emb[k] for k, _ in r], axis=0) for a, r in albums.items()}
    human = {a: np.mean([v for _, v in r]) for a, r in albums.items()}
    vec = lambda a, k: np.concatenate([emb[k], emb[k] - centre[a], [blur[k] / 10]])
    order, learned = sorted(albums), {}
    for fold in range(10):
        test = set(order[fold::10])
        train = [(a, k, v) for a in order if a not in test for k, v in albums[a]]
        fit = ridge(np.stack([vec(a, k) for a, k, _ in train]), np.array([v - human[a] for a, _, v in train]), 30.0)
        for a in test:
            for k, _ in albums[a]:
                learned[k] = float(fit(vec(a, k)))
    scorers = {"aesthetic-head": lambda k: float(emb[k] @ w + b), "clip-good-bad": lambda k: float(emb[k] @ (good - bad)),
               "sharpness": blur.get, "learned-head": learned.get}
    for name, f in scorers.items():
        _save(name, "importance", [(p["id"], {"album": a["album"], "human": p["human"]},
                                    {"importance": {"value": f(p["id"])}})
                                   for a in _load("importance") for p in a["images"]])
    if (DATA / "quality.json").exists():
        photos = [p for p in _load("quality") if p["id"] in emb]
        train = [p for p in photos if not p["test"]]
        full = lambda p: np.append(emb[p["id"]], blur[p["id"]] / 10)
        fit = ridge(np.stack([full(p) for p in train]), np.array([p["human"] for p in train]) / 100, 1.0)
        scorers["learned-head"] = None
        for name, f in scorers.items():
            g = (lambda p: float(fit(full(p)))) if f is None else (lambda p, f=f: f(p["id"]))
            _save(name, "quality", [(p["id"], {"human": p["human"]}, {"quality": {"value": g(p)}})
                                    for p in photos if p["test"]])


if __name__ == "__main__":
    {"embed": embed, "score": score}[sys.argv[1]]()
