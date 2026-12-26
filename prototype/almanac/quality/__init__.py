"""How good a photo is, measured on this server. What counts as good depends on the kind of photo: contracts/quality.toml.

Nothing here rejects or picks a photo yet. The numbers are first compared with what people say: docs/pipeline/quality-gate.md
"""
from __future__ import annotations

import json
import tomllib
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

CONTRACT = tomllib.loads((Path(__file__).resolve().parents[3] / "contracts/quality.toml").read_text())
KINDS, QUESTIONS, DIMENSIONS, SCALE, FEELING = (CONTRACT[k] for k in ("kinds", "questions", "dimensions", "scale", "feeling"))
VERSION = 2
COLUMNS = ("part", "all", "whole", "light", "black", "white", "mid", "contrast", "range", "noise", "vivid")   # what the technical score reads
SIDE, GRID = 1024, 8       # every photo is measured at the same size, in 8 x 8 parts
FACE, SMALL = 160, 40      # faces are compared at 160 pixels; under 40 there is nothing to measure
LONG = 1.0                 # seconds: a photo exposed this long is of the night, or streaks on purpose


def _edges(g: np.ndarray) -> np.ndarray:
    return 4 * g[1:-1, 1:-1] - g[:-2, 1:-1] - g[2:, 1:-1] - g[1:-1, :-2] - g[1:-1, 2:]


def _sharp(g: np.ndarray) -> float:
    return float(np.log10(_edges(g).var() + 1))


def measure(path, faces=()) -> dict:
    """faces: boxes as (left, top, right, bottom), each from 0 to 1. Sharpness is on a log scale: 0.3 more is twice the detail."""
    from almanac.quality import craft
    image = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    full = image.convert("L")
    image.thumbnail((SIDE, SIDE))
    said = craft.read(image)
    image = full.copy()
    image.thumbnail((SIDE, SIDE))
    g = np.asarray(image, np.float32)
    lap = _edges(g)
    h, w = lap.shape[0] // GRID, lap.shape[1] // GRID
    if not h or not w:
        raise OSError("too small to measure")
    parts = np.log10(lap[:h * GRID, :w * GRID].reshape(GRID, h, GRID, w).var((1, 3)) + 1)
    out = {"part": float(np.percentile(parts, 90)), "all": float(np.percentile(parts, 40)), "whole": _sharp(g),
           "light": float(g.mean() / 255), "black": float((g < 8).mean()), "white": float((g > 250).mean()), "faces": [],
           "cut": sum(min(a, b, 1 - c, 1 - d) < 0.005 and (c - a) * (d - b) > 0.005 for a, b, c, d in faces), **said}
    for a, b, c, d in faces:
        box = (max(0, a) * full.width, max(0, b) * full.height, min(1, c) * full.width, min(1, d) * full.height)
        if box[2] - box[0] < SMALL or box[3] - box[1] < SMALL:
            continue
        crop = full.crop(tuple(map(int, box)))
        crop = np.asarray(crop.resize((FACE, max(3, round(FACE * crop.height / crop.width))), Image.Resampling.LANCZOS), np.float32)
        out["faces"].append([round((c - a) * (d - b), 4), round(_sharp(crop), 3), round(float(crop.mean() / 255), 3)])
    out["faces"].sort(reverse=True)
    out["eye"] = {k: round(v, 3) for k, v in out["eye"].items()}
    return {k: round(v, 4) if isinstance(v, float) else v for k, v in out.items()}


def kinds(vecs: np.ndarray, text, faces: np.ndarray, shutter: np.ndarray) -> tuple[list[str], np.ndarray]:
    """(kind, how sure) per photo. text: phrases to vectors, as Tagger.text. faces: how many. shutter: seconds, NaN if unknown."""
    looks = [x for k in KINDS.values() for x in k["looks"]]
    logits = 100 * vecs @ text(looks).T
    p = np.exp(logits - logits.max(1, keepdims=True))
    ends = np.cumsum([len(k["looks"]) for k in KINDS.values()])
    p = np.stack([x.sum(1) for x in np.split(p, ends[:-1], axis=1)], 1)
    p /= p.sum(1, keepdims=True)
    # First whether people, an animal or neither is in it. Recognised faces are people whatever the picture looks like.
    who = CONTRACT["who"]
    q = 100 * vecs @ text([x for v in who.values() for x in v]).T
    q = np.exp(q - q.max(1, keepdims=True))
    q = {k: x.sum(1) / q.sum(1) for k, x in zip(who, np.split(q, np.cumsum([len(v) for v in who.values()])[:-1], axis=1))}
    q["people"] = np.where(faces > 0, np.maximum(q["people"], 0.5), q["people"])
    for n, k in enumerate(KINDS.values()):
        p[:, n] *= np.maximum(q[k["who"]], 0.02) if "who" in k else 0.5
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


@lru_cache(1)
def _learned() -> dict | None:
    path = Path(__file__).resolve().parents[3] / "contracts/technical.json"
    if not path.is_file():
        return None
    said = json.loads(path.read_text())
    return said | {k: np.array(said[k], float) for k in ("mean", "spread", "pixels", "weights")}


def technical(vec: np.ndarray, said: dict, kind: str | None = None) -> float | None:
    """0 to 10: how good strangers would find this photo as a piece of craft, sharp, clean and well exposed. It says nothing about the moment
    or the story. vec: from Immich's own CLIP model; with another model than the one it was learned with there is no score,
    and none for the night sky, which looks dark and blurred to those who rated."""
    t = _learned()
    if t is None or kind in KINDS and KINDS[kind]["focus"] == "none" or len(vec) != len(t["weights"]) or not np.any(vec):
        return None
    x = (np.array([said[c] for c in COLUMNS]) - t["mean"]) / t["spread"]
    return round(float(np.clip(t["base"] + vec @ t["weights"] + x.clip(-3, 3) @ t["pixels"], 0, 10)), 1)
