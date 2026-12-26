"""How good a photo is, measured on this server. What counts as good depends on the kind of photo: contracts/quality.toml.

Nothing here rejects or picks a photo yet. The numbers are first compared with what people say: docs/pipeline/quality-gate.md
"""
from __future__ import annotations

import tomllib
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

CONTRACT = tomllib.loads((Path(__file__).resolve().parents[3] / "contracts/quality.toml").read_text())
KINDS, QUESTIONS = CONTRACT["kinds"], CONTRACT["questions"]
VERSION = 1
SIDE, GRID = 1024, 8       # every photo is measured at the same size, in 8 x 8 parts
FACE, SMALL = 160, 40      # faces are compared at 160 pixels; under 40 there is nothing to measure
LONG = 1.0                 # seconds: a photo exposed this long is of the night, or streaks on purpose


def _edges(g: np.ndarray) -> np.ndarray:
    return 4 * g[1:-1, 1:-1] - g[:-2, 1:-1] - g[2:, 1:-1] - g[1:-1, :-2] - g[1:-1, 2:]


def _sharp(g: np.ndarray) -> float:
    return float(np.log10(_edges(g).var() + 1))


def measure(path, faces=()) -> dict:
    """faces: boxes as (left, top, right, bottom), each from 0 to 1. Sharpness is on a log scale: 0.3 more is twice the detail."""
    full = ImageOps.exif_transpose(Image.open(path)).convert("L")
    image = full.copy()
    image.thumbnail((SIDE, SIDE))
    g = np.asarray(image, np.float32)
    lap = _edges(g)
    h, w = lap.shape[0] // GRID, lap.shape[1] // GRID
    if not h or not w:
        raise OSError("too small to measure")
    parts = np.log10(lap[:h * GRID, :w * GRID].reshape(GRID, h, GRID, w).var((1, 3)) + 1)
    out = {"part": float(np.percentile(parts, 90)), "all": float(np.percentile(parts, 40)), "whole": _sharp(g),
           "light": float(g.mean() / 255), "black": float((g < 8).mean()), "white": float((g > 250).mean()), "faces": []}
    for a, b, c, d in faces:
        box = (max(0, a) * full.width, max(0, b) * full.height, min(1, c) * full.width, min(1, d) * full.height)
        if box[2] - box[0] < SMALL or box[3] - box[1] < SMALL:
            continue
        crop = full.crop(tuple(map(int, box)))
        crop = np.asarray(crop.resize((FACE, max(3, round(FACE * crop.height / crop.width))), Image.Resampling.LANCZOS), np.float32)
        out["faces"].append([round((c - a) * (d - b), 4), round(_sharp(crop), 3), round(float(crop.mean() / 255), 3)])
    out["faces"].sort(reverse=True)
    return {k: round(v, 4) if isinstance(v, float) else v for k, v in out.items()}


def kinds(vecs: np.ndarray, text, faces: np.ndarray, shutter: np.ndarray) -> tuple[list[str], np.ndarray]:
    """(kind, how sure) per photo. text: phrases to vectors, as Tagger.text. faces: how many. shutter: seconds, NaN if unknown."""
    looks = [x for k in KINDS.values() for x in k["looks"]]
    logits = 100 * vecs @ text(looks).T
    p = np.exp(logits - logits.max(1, keepdims=True))
    ends = np.cumsum([len(k["looks"]) for k in KINDS.values()])
    p = np.stack([x.sum(1) for x in np.split(p, ends[:-1], axis=1)], 1)
    for n, k in enumerate(KINDS.values()):
        low, high = k["faces"]
        p[:, n] *= np.where((faces < low) | (faces > high), 0.05, 1)
    long = np.nan_to_num(np.asarray(shutter, float)) >= LONG
    for n, k in enumerate(KINDS):
        if k not in ("stars", "night"):
            p[long, n] *= 0.05
    p /= p.sum(1, keepdims=True)
    names = list(KINDS)
    return [names[i] for i in p.argmax(1)], p.max(1)


def focus(kind: str, said: dict) -> float | None:
    """How sharp the part is that has to be sharp in this kind of photo. None: that cannot be said."""
    need = KINDS[kind]["focus"]
    if need == "none":
        return None
    if need == "face":
        # The larger faces: whoever stands far behind does not count.
        seen = [s for size, s, _ in said["faces"] if size >= said["faces"][0][0] / 4]
        return float(np.median(seen)) if seen else said["part"]
    return said[need]


def compared(kind: str, frames: list[dict]) -> list[float] | None:
    """The sharpness of each frame of a burst, all by the same measure: by faces only if every frame has as many to measure."""
    if KINDS[kind]["focus"] == "face" and len({len(f["faces"]) for f in frames}) > 1:
        return [f["part"] for f in frames]
    scores = [focus(kind, f) for f in frames]
    return None if None in scores else scores


def sharpest(kind: str, frames: list[dict], margin: float = 0.15) -> int | None:
    """Which frame of a burst is clearly the sharpest where it counts, or None if they are alike."""
    scores = compared(kind, frames)
    if not scores or len(scores) < 2:
        return None
    order = np.argsort(scores)[::-1]
    return int(order[0]) if scores[order[0]] - scores[order[1]] >= margin else None
