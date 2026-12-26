"""One shot saved twice: as RAW and as a finished picture (JPEG or HEIC). Albums use the finished one."""
from __future__ import annotations

import re
from collections import defaultdict

RAW = re.compile(r"\.(dng|cr2|cr3|nef|nrw|arw|raf|rw2|orf|pef|srw)$", re.IGNORECASE)
STAMP = re.compile(r"\d{8}_\d{6,9}")  # a name with date and time belongs to one shot only
SAME = 2.0                            # seconds. Camera numbers such as IMG_0001 come round again, so the time must agree


def is_raw(file: str) -> bool:
    return bool(RAW.search(file))


def _name(file: str) -> str:
    """PXL_20260101_101112123.RAW-02.ORIGINAL.dng and PXL_20260101_101112123.RAW-01.COVER.jpg are one shot; so is an edit, IMG_1~2.jpg."""
    return file.split(".")[0].split("~")[0].casefold()


def held(shots, private, fine) -> set:
    """Photos to hold back because another version of the same shot is. A person's word on one version counts for all; private: {photo: why}."""
    out = set()
    for s in shots:
        why = {private[i] for i in s if i in private}
        if "kept private" in why or why and not any(i in fine for i in s):
            out.update(s)
    return out


def shots(ids, files, when, liked) -> list[list]:
    """[[best finished picture, other finished ones, the RAW files]] of one person, for every shot that has both kinds."""
    finished, raws = defaultdict(list), defaultdict(list)
    for i, f in enumerate(files):
        (raws if is_raw(f) else finished)[_name(f)].append(i)
    out = []
    for name, group in raws.items():
        stamped = bool(STAMP.search(name))
        while group:
            raw = [i for i in group if stamped or abs(when[i] - when[group[0]]) <= SAME]
            group = [i for i in group if i not in raw]
            same = [i for i in finished.get(name, ()) if stamped or abs(when[i] - when[raw[0]]) <= SAME]
            if same:
                # What the person likes, then their edit, then the plain name.
                same.sort(key=lambda i: (-liked[i], "~" not in files[i], len(files[i]), files[i]))
                out.append([ids[i] for i in (*same, *raw)])
    return out
