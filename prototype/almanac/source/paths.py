"""Translate paths stored by Immich (container view) into paths this process can read."""
from __future__ import annotations

from posixpath import normpath


def map_path(stored: str, path_map: dict[str, str]) -> str | None:
    """Plain text work: a library is sorted with a hundred thousand of these."""
    if ".." in stored.split("/"):
        return None
    stored = normpath(stored)
    for prefix in sorted(path_map, key=len, reverse=True):
        base = normpath(prefix)
        if stored == base or stored.startswith(base if base == "/" else base + "/"):
            return normpath(f"{path_map[prefix]}/{stored[len(base):]}")
    return None
