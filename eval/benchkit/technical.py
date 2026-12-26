"""Learns the technical score, 0 to 10, from KonIQ-10k (CC BY 4.0) and writes contracts/technical.json.

    python -m benchkit.data koniq; BENCH_ML_URL=... python -m benchkit.local embed; python -m benchkit.technical

Every KonIQ photo has the mean opinion of about 120 people. Learned on two thirds of ours; the figures in the file are for the rest.
"""
from __future__ import annotations

import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from almanac.quality import COLUMNS, measure
from benchkit import DATA
from benchkit.local import MODEL, features, ridge
from benchkit.tasks import _load

OUT = Path(__file__).resolve().parents[2] / "contracts/technical.json"


def rank(a, b) -> float:
    order = lambda x: np.argsort(np.argsort(x))
    return float(np.corrcoef(order(a), order(b))[0, 1])


def _read(name):
    said = measure(DATA / "koniq" / "images" / name)
    return [said[c] for c in COLUMNS]


def main():
    emb = features()
    photos = [p for p in _load("quality") if p["id"] in emb]
    with ProcessPoolExecutor(6) as pool:
        pixels = np.array(list(pool.map(_read, [p["id"] for p in photos], chunksize=10)), float)
    test, human = np.array([bool(p["test"]) for p in photos]), np.array([p["human"] for p in photos], float) / 10
    mean, spread = pixels[~test].mean(0), pixels[~test].std(0) + 1e-6
    looks, pixels = np.stack([emb[p["id"]][:512] for p in photos]).astype(float), (pixels - mean) / spread
    learn = np.flatnonzero(~test)
    inner, check = learn[: len(learn) * 3 // 4], learn[len(learn) * 3 // 4:]
    tried = []
    for scale in (0.03, 0.06, 0.12):
        x = np.c_[looks, pixels * scale]
        tried += [(rank(ridge(x[inner], human[inner], a)(x[check]), human[check]), a, scale) for a in (0.1, 0.3, 1, 3)]
    _, alpha, scale = max(tried)
    x = np.c_[looks, pixels * scale]
    fit = ridge(x[learn], human[learn], alpha)
    at0 = float(fit(np.zeros((1, x.shape[1])))[0])
    w = fit(np.eye(x.shape[1])) - at0
    said = fit(x[test])
    only = lambda x: round(rank(ridge(x[learn], human[learn], alpha)(x[test]), human[test]), 3)
    agrees = {"photos": int(test.sum()), "rank": round(rank(said, human[test]), 3), "off_by": round(float(np.abs(said - human[test]).mean()), 2),
              "pixels_alone": only(pixels * scale), "looks_alone": only(looks)}
    OUT.write_text(json.dumps({"learned_from": "KonIQ-10k, Hosu et al. 2020, CC BY 4.0", "looks": MODEL, "agrees": agrees, "columns": list(COLUMNS), "base": round(at0, 5),
                               "mean": [round(v, 5) for v in mean], "spread": [round(v, 5) for v in spread],
                               "pixels": [round(float(v) * scale, 5) for v in w[512:]], "weights": [round(float(v), 4) for v in w[:512]]}) + "\n")
    print(agrees, alpha, scale)


if __name__ == "__main__":
    main()
