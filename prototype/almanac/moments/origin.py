"""Whose picture is it? Only a person's own camera says where they were. A picture somebody sent may still carry the
place it was taken, and would put its receiver there."""
from __future__ import annotations

import re
from collections import Counter, defaultdict

import numpy as np

from almanac.moments.timeline import AWAY_KM, fill, km

RARE = 0.1        # a camera with less than this share of the photos around that time is somebody else's
KMH = 900         # faster than this between two photos, nobody was at both
ELSEWHERE, UNPLACED = "received, taken somewhere else", "received, place unknown"


def kinds(files, cameras, day) -> np.ndarray:
    """"own", "other" (an original from another camera) or "sent" (came through a messenger, or was saved from an app)."""
    cameras = [c or "" for c in cameras]
    month, count = day // 30, defaultdict(Counter)
    for m, c in zip(month, cameras):
        if c:
            count[int(m)][c] += 1
    out = []
    for f, c, m in zip(files, cameras, month):
        near = [count[int(m) + k] for k in (-1, 0, 1)]
        if not c or re.search(r"-WA\d", f) or "Apple" in c and f.endswith(".jpeg"):  # an iPhone's own files are .HEIC or .JPG
            out.append("sent")
        else:
            out.append("other" if sum(n[c] for n in near) < RARE * sum(sum(n.values()) for n in near) else "own")
    return np.array(out, object)


def sort_out(p) -> None:
    """Take the place away from pictures that cannot say where this person was, and note in p.guest why they are in no trip."""
    r, n, p.every_place = p.rows, len(p), p.own_place
    p.guest = np.full(n, None, object)
    has = ~np.isnan(p.own_place[:, 0])
    if not n or np.mean([bool(c) for c, h in zip(r["camera"], has) if h] or [0]) < 0.5:
        return  # a library whose files lost their camera details: nothing to tell them apart by
    kind = kinds(r["file"], r["camera"], p.day)
    own = kind == "own"
    anchors = np.flatnonzero(own & has)
    utc = np.array(r["utc"], float)
    order = anchors[np.argsort(utc[anchors], kind="stable")]
    on_day, unplaced = defaultdict(list), Counter(p.day[own & ~has].tolist())
    for i in anchors:
        on_day[int(p.day[i])].append(i)

    def reachable(i):
        at = np.searchsorted(utc[order], utc[i])
        return all(km(p.own_place[i], p.own_place[j]) <= AWAY_KM + KMH * abs(utc[i] - utc[j]) / 3600 for j in order[max(0, at - 1):at + 1])

    for i in np.flatnonzero(~own):
        d = int(p.day[i])
        if not has[i]:
            if kind[i] == "sent":
                p.guest[i] = UNPLACED
        elif on_day[d]:
            if km(p.own_place[on_day[d]], p.own_place[i]).min() > AWAY_KM:
                p.guest[i] = ELSEWHERE
        elif kind[i] == "sent" or not unplaced[d] or not reachable(i):
            p.guest[i] = ELSEWHERE
    # On a day without a place of their own, a picture that agrees with a place settled within two days is believed.
    settled = np.flatnonzero(has & (p.guest == None))  # noqa: E711
    for i in np.flatnonzero(p.guest == ELSEWHERE):
        close = settled[np.abs(p.day[settled] - p.day[i]) <= 2]
        if not on_day[int(p.day[i])] and len(close) and km(p.own_place[close], p.own_place[i]).min() <= AWAY_KM:
            p.guest[i] = None
    lost = p.guest == ELSEWHERE
    p.own_place = p.own_place.copy()
    p.own_place[lost] = np.nan
    for i in np.flatnonzero(lost):
        r["city"][i] = r["state"][i] = r["country"][i] = None
    trusted = p.guest == None  # noqa: E711  a place is borrowed only from pictures that have a say
    p.place = np.full_like(p.own_place, np.nan)
    p.place[trusted] = fill(p.when[trusted], p.own_place[trusted])
