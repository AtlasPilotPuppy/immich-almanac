"""Moments from one person's photos: a pause, or a pause with a change of scene. See docs/pipeline/moments-and-trips.md."""
from __future__ import annotations

import re

import numpy as np

PAUSE = 1800  # seconds


def unit(x):
    x = np.asarray(x, dtype=np.float32)
    return x / np.maximum(np.linalg.norm(x, axis=-1, keepdims=True), 1e-9)


def stray(name, camera, own):
    """Why a photo probably does not belong to the occasion, or None. own: most photos there have a camera."""
    if re.match(r"(?i)screen", name):
        return "screenshot"
    if not camera and own:
        return "from WhatsApp" if re.search(r"-WA\d", name) else "no camera details, probably received or saved"
    return None


def strays(ids, known):
    """{photo: why}. known[i] is (file name, has camera details). Empty when everything looks odd: a set of only
    screenshots is about the screenshots."""
    own = sum(bool(known[i][1]) for i in ids) > len(ids) / 2
    found = {i: why for i in ids if (why := stray(*known[i], own))}
    return found if len(found) < len(ids) else {}


def split(ids, when, vecs, gap=600, alike=0.65):
    """Cut where a pause of `gap` seconds also changes the scene."""
    def same(c):
        a, b = vecs[ids[:c]].mean(0), vecs[ids[c:]].mean(0)
        return float(unit(a) @ unit(b)) if a.any() and b.any() else 1.0  # no vector yet: no evidence of a change
    cuts = [(same(c), c) for c in range(2, len(ids) - 1) if when[ids[c]] - when[ids[c - 1]] >= gap]
    if not cuts or min(cuts)[0] >= alike:
        return [ids]
    c = min(cuts)[1]
    return split(ids[:c], when, vecs, gap, alike) + split(ids[c:], when, vecs, gap, alike)


def moments(when, vecs, known, never=None):
    """[(photos that count, {left out photo: why})] for one person's photos in time order. never: {photo: why} for those
    that are no memory at all. They do not hold a moment together, and one with nothing else has no photos that count."""
    if not len(when):
        return []
    out = []
    starts = np.flatnonzero(np.r_[True, np.diff(when) > PAUSE])
    for a, b in zip(starts, np.r_[starts[1:], len(when)]):
        ids = list(range(int(a), int(b)))
        out_for_good = {i: never[i] for i in ids if i in never} if never else {}
        rest = [i for i in ids if i not in out_for_good]
        if not rest:
            out.append(([], out_for_good))
            continue
        odd = strays(rest, known) | out_for_good
        parts = split([i for i in rest if i not in odd], when, vecs)
        for part in parts:
            out.append((part, {}))
        for i, why in odd.items():  # shown with the moment it fell into, so a person can put it back
            home = min(range(len(parts)), key=lambda p: min(abs(when[i] - when[parts[p][0]]), abs(when[i] - when[parts[p][-1]])))
            out[home - len(parts)][1][i] = why
    return out


def even(items, n):
    if n == 1:
        return items[len(items) // 2:][:1]
    return [items[round(i * (len(items) - 1) / (n - 1))] for i in range(n)] if len(items) > n else list(items)
