"""Translate paths stored by Immich (container view) into paths this process can read."""
from __future__ import annotations

from pathlib import PurePosixPath


def map_path(stored: str, path_map: dict[str, str]) -> str | None:
    p = PurePosixPath(stored)
    if ".." in p.parts:
        return None
    for prefix in sorted(path_map, key=len, reverse=True):
        if p.is_relative_to(prefix):
            return str(PurePosixPath(path_map[prefix]) / p.relative_to(prefix))
    return None
