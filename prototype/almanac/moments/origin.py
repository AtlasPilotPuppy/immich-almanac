"""Whose picture is it? Only a person's own camera says where they were. A picture somebody sent may still carry the
place it was taken, and would put its receiver there."""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from datetime import date

import numpy as np

from almanac.moments.timeline import AWAY_KM, fill, km

RARE = 0.1        # a camera with less than this share of the photos around that time is somebody else's
KMH = 900         # faster than this between two photos, nobody was at both
ELSEWHERE, UNPLACED = "received, taken somewhere else", "received, place unknown"
MISDATED = "dated when the file was copied"
SCANNED = "scan of an old photo"  # dated the day it was scanned, so it belongs to no day here. Not if somebody gave it the date of the picture
_SCAN = re.compile(r"(?i)^(photo_?)?scan[ _-]?\d"), re.compile(r"(?i)shoebox|photoscan|scansnap|canoscan|perfection v|epson (ff|v)\d")


def scanned(file, camera) -> bool:
    return bool(_SCAN[0].search(file) or _SCAN[1].search(camera or ""))


def scans(rows) -> tuple[np.ndarray, np.ndarray]:
    """(scans dated when they were scanned, scans somebody gave the date of the picture: their file was written long after the day they are filed under)."""
    scan, dated = np.array([scanned(f, c) for f, c in zip(rows["file"], rows["camera"])], bool), np.array([bool(x) for x in rows["redated"]], bool)
    return scan & ~dated, scan & dated


_NAMED = re.compile(r"(?<!\d)((?:19|20)\d\d)[-_]?(0[1-9]|1[0-2])[-_]?(0[1-9]|[12]\d|3[01])(?!\d)")
DIGITAL = 946684800  # 2000: what is dated before was hardly taken with a digital camera
EARLIER, COPIED = 3, 50  # days a name may differ; files stamped with their copying time on one day


def day_in_name(file) -> int | None:
    """The day a file name gives, such as IMG-20180612-WA0003.jpg, in days since 1970."""
    m = _NAMED.search(file)
    try:
        return (date(*map(int, m.groups())) - date(1970, 1, 1)).days if m else None
    except ValueError:
        return None


def real_year(file: str, folder: int | None) -> int | None:
    """The year a photo is from, for one that Immich dates by when its file was copied: from its name, else its folder."""
    day = day_in_name(file)
    return folder if day is None else date.fromordinal(date(1970, 1, 1).toordinal() + day).year


def misdated(rows, day) -> np.ndarray:
    """Photos dated when their file was copied or unpacked, such as an export from Google Photos: the name or folder gives
    an earlier date. When many files of one day do, the others stamped the same way are not believed either."""
    n = len(day)
    named = [day_in_name(f) for f in rows["file"]]
    year = [date(1970, 1, 1).toordinal() + int(d) for d in day]
    year = [date.fromordinal(y).year for y in year]
    out = np.array([d is not None and d < day[i] - EARLIER or bool(y) and y < year[i] for i, (d, y) in enumerate(zip(named, rows["folder_year"]))], bool)
    stamped = np.array([bool(x) for x in rows["filetime"]], bool)
    tells = np.array([d is not None or bool(y) for d, y in zip(named, rows["folder_year"])], bool)
    minute = np.array([int(t // 60) for t in rows["when"]])
    for d in np.unique(day[stamped]) if n else ():
        ix = np.flatnonzero(stamped & (day == d))
        if len(ix) < COPIED:
            continue
        known = ix[tells[ix]]
        nameless = np.mean([not rows["camera"][i] for i in ix])
        if len(known) >= 10 and out[known].mean() >= 0.5 or nameless >= 0.9 and len(ix) >= 15 * len(np.unique(minute[ix])):
            out[ix[~tells[ix] | out[ix]]] = True
    return out


def impossible(place, utc) -> list[int]:
    """Of places in time order, those of a short stretch that cannot lie between the longer ones around it."""
    runs: list[list[int]] = []
    for i in range(len(utc)):
        if runs and km(place[i], place[runs[-1][-1]]) <= AWAY_KM:
            runs[-1].append(i)
        else:
            runs.append([i])
    ok = lambda i, j: km(place[i], place[j]) <= AWAY_KM + KMH * abs(utc[j] - utc[i]) / 3600
    out, n = [], 1
    while n < len(runs) - 1:
        a, b, c = runs[n - 1:n + 2]
        against = [len(x) for x, fits in ((a, ok(a[-1], b[0])), (c, ok(b[-1], c[0]))) if not fits]
        if against and ok(a[-1], c[0]) and len(b) < min(against):
            out += runs.pop(n)
        else:
            n += 1
    return out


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
    scan, dated = scans(r)
    p.guest[misdated(r, p.day)] = MISDATED
    p.guest[dated] = None  # its name may say when it was scanned
    p.guest[scan] = SCANNED
    p.scans = {r["id"][i] for i in np.flatnonzero(dated | (p.when < DIGITAL) & ~scan)}
    scan = p.guest != None  # noqa: E711  neither says anything about the day it is filed under
    if scan.any():
        p.own_place = p.own_place.copy()
        p.own_place[scan] = np.nan
        p.place = np.full_like(p.own_place, np.nan)
        p.place[~scan] = fill(p.when[~scan], p.own_place[~scan])
    has = ~np.isnan(p.own_place[:, 0])
    if not n or np.mean([bool(c) for c, h in zip(r["camera"], has) if h] or [0]) < 0.5:
        return  # a library whose files lost their camera details: nothing to tell them apart by
    kind = np.full(n, "scan", object)
    ok = np.flatnonzero(~scan & ~dated)  # a scanner is nobody's camera, and the family's own album was not sent by anybody
    kind[ok] = kinds([r["file"][i] for i in ok], [r["camera"][i] for i in ok], p.day[ok])
    own = p.sure = kind == "own"
    anchors = np.flatnonzero(own & has)
    utc = np.array(r["utc"], float)
    order = anchors[np.argsort(utc[anchors], kind="stable")]
    on_day, unplaced = defaultdict(list), Counter(p.day[own & ~has].tolist())
    for i in anchors:
        on_day[int(p.day[i])].append(i)

    def reachable(i):
        at = np.searchsorted(utc[order], utc[i])
        return all(km(p.own_place[i], p.own_place[j]) <= AWAY_KM + KMH * abs(utc[i] - utc[j]) / 3600 for j in order[max(0, at - 1):at + 1])

    # The same camera model in somebody else's hand: a place nobody could have come from and gone to in that time.
    for i in impossible(p.own_place[order], utc[order]):
        p.guest[order[i]] = ELSEWHERE
        on_day[int(p.day[order[i]])].remove(order[i])
    order = order[[p.guest[i] is None for i in order]] if len(order) else order

    for i in np.flatnonzero(~own & ~scan & ~dated):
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
