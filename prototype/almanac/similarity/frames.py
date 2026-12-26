"""Frames of one picture: a burst, or the same view tried again. Found before anything is grouped, shown or sent, so that one frame
stands for all of them. No photo is removed."""
from __future__ import annotations

from almanac import quality

ALIKE, AGAIN = 0.95, 300  # this alike and within so many seconds of the first frame, from the same camera
LOOK_BACK = 12            # pictures: somebody may turn to another subject and back


def stacked(p, shown) -> list[list[int]]:
    """[[frame, frame, ...]] of one person's photos, in time order, without RAW files that have a finished picture. shown: indices that
    are not held back. Every frame is compared with the first, so a slow turn does not become one picture."""
    second, out = p.finished(), []
    for i in sorted(shown):
        if second.get(p.rows["id"][i]):
            continue
        near = next((s for s in reversed(out[-LOOK_BACK:]) if p.when[i] - p.when[s[0]] <= AGAIN and p.rows["camera"][i] == p.rows["camera"][s[0]]
                     and float(p.vecs[i] @ p.vecs[s[0]]) >= ALIKE), None) if p.vecs is not None and p.vecs[i].any() else None
        near.append(i) if near else out.append([i])
    return out


def best_first(stack: list[int], liked, kind: str, measured: list[dict | None]) -> list[int]:
    """liked: as almanac.moments.trips.Photos.rank. The one a person marked, else the one that is clearly sharper where this kind of photo has to be sharp, else the first."""
    top = max(range(len(stack)), key=lambda n: (liked[stack[n]], -n))
    fine = [n for n in range(len(stack)) if liked[stack[n]] >= 0]  # not what a person wants left out
    if liked[stack[top]] == 0 and all(measured[n] for n in fine):
        top = fine[quality.sharpest(kind, [measured[n] for n in fine]) or 0]
    return [stack[top], *(x for n, x in enumerate(stack) if n != top)]
