"""Download public labelled photos and build fixed samples. Nothing here is committed."""
from __future__ import annotations

import csv
import io
import json
import random
import sys
import time
import urllib.error
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor

from benchkit import DATA

CUFED = "https://huggingface.co/datasets/Shawn-Huang/CUFED-AlbumBench/resolve/main/"
KONIQ = "https://huggingface.co/datasets/xyliu6/koniq10k-1024x768/resolve/main/koniq10k_1024x768.zip"
KONIQ_SCORES = "https://raw.githubusercontent.com/subpic/koniq/master/metadata/koniq10k_distributions_sets.csv"
SEED = 7


def _get(url, headers=None):
    for attempt in range(8):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers or {}), timeout=60) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504) or attempt == 7:
                raise
            wait = e.headers.get("Retry-After") or ""
            time.sleep(min(float(wait) if wait.isdigit() else 5 * 2 ** attempt, 300))


def _save(url, path):
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        body = _get(url)
        tmp = path.with_suffix(".part")
        tmp.write_bytes(body)
        tmp.rename(path)
    return path


class _HttpFile(io.RawIOBase):
    """Read single members of a remote zip without downloading all 5.6 GB."""

    def __init__(self, url):
        head = urllib.request.urlopen(urllib.request.Request(url, headers={"Range": "bytes=0-0"}), timeout=60)
        self.url, self.pos, self.size = url, 0, int(head.headers["Content-Range"].rsplit("/", 1)[1])

    def seekable(self): return True
    def readable(self): return True
    def tell(self): return self.pos

    def seek(self, offset, whence=0):
        self.pos = {0: offset, 1: self.pos + offset, 2: self.size + offset}[whence]
        return self.pos

    def readinto(self, buf):
        if self.pos >= self.size:
            return 0
        end = min(self.pos + len(buf), self.size) - 1
        body = _get(self.url, {"Range": f"bytes={self.pos}-{end}"})
        buf[:len(body)] = body
        self.pos += len(body)
        return len(body)


def _even(items, n):
    return [items[round(i * (len(items) - 1) / (n - 1))] for i in range(n)] if len(items) > n else items


def _write(name, obj):
    (DATA / f"{name}.json").write_text(json.dumps(obj))


def cufed():
    """Albums with event types and per-photo importance."""
    rng = random.Random(SEED)
    root = DATA / "cufed"
    labels = json.loads(_save(CUFED + "event_type.json", root / "event_type.json").read_text())
    scores = json.loads(_save(CUFED + "image_importance.json", root / "image_importance.json").read_text())
    albums = {a: sorted((key, value) for _, key, value in rows) for a, rows in scores.items()}
    events = [{"id": a, "labels": labels[a], "images": [k for k, _ in _even(rows, 12)]}
              for a, rows in sorted(albums.items())]
    chosen = sorted(rng.sample([a for a in sorted(albums) if len(albums[a]) >= 30], 40))
    importance = [{"album": a, "labels": labels[a], "images": [{"id": k, "human": v} for k, v in _even(albums[a], 16)]}
                  for a in chosen]
    for n, obj in (("events", events), ("importance", importance), ("albums", dict(sorted(albums.items())))):
        _write(n, obj)
    # Benchmark photos first, then the rest (only used to train the local baseline).
    first = [k for a in events for k in a["images"]] + [p["id"] for a in importance for p in a["images"]]
    keys = list(dict.fromkeys(first + [k for rows in albums.values() for k, _ in rows]))
    with ThreadPoolExecutor(8) as pool:
        for n, _ in enumerate(pool.map(lambda k: _save(CUFED + f"images/{k}.jpg", root / "images" / f"{k}.jpg"), keys)):
            if n % 500 == 0:
                print("cufed", n, "of", len(keys), flush=True)
    print("cufed done", flush=True)


def koniq():
    """Photos with a human technical-quality score."""
    rng = random.Random(SEED)
    root = DATA / "koniq"
    rows = list(csv.DictReader(_save(KONIQ_SCORES, root / "scores.csv").read_text().splitlines()))
    rng.shuffle(rows)
    rows = rows[:900]
    (root / "images").mkdir(parents=True, exist_ok=True)
    missing = [r["image_name"] for r in rows if not (root / "images" / r["image_name"]).exists()]

    def fetch(names):
        with zipfile.ZipFile(io.BufferedReader(_HttpFile(KONIQ), 1 << 20)) as z:
            for n in names:
                (root / "images" / n).write_bytes(z.read("1024x768/" + n))
    if missing:
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(fetch, [missing[i::4] for i in range(4)]))
    quality = [{"id": r["image_name"], "human": float(r["MOS"]), "test": i < 300} for i, r in enumerate(rows)]
    _write("quality", quality)
    print("koniq done", flush=True)


if __name__ == "__main__":
    {"cufed": cufed, "koniq": koniq}[sys.argv[1]]()
