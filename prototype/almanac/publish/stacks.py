"""Stacks RAW and finished pictures of one shot in Immich, for a person who asked for it, with their own key. Can be taken back."""
from __future__ import annotations

from uuid import UUID

import httpx
import psycopg
from psycopg.types.json import Jsonb

from almanac.ledger import Change, Ledger
from almanac.source.api import ImmichAPI
from almanac.source.db import SUPPORTED_VERSIONS, UnsupportedImmichVersion


def _gone(e: httpx.HTTPStatusError) -> bool:
    return e.response.status_code in (400, 404)


def _photo(api, asset) -> dict | None:
    try:
        return api.asset(asset)
    except httpx.HTTPStatusError as e:
        if _gone(e):
            return None
        raise


def _stack(api, stack) -> tuple[str, set] | None:
    """(photo on top, all photos), or None if it is gone."""
    try:
        s = api.stack(stack)
    except httpx.HTTPStatusError as e:
        if _gone(e):
            return None
        raise
    return s["primaryAssetId"], {a["id"] for a in s["assets"]}


def _mine(api, owner: UUID) -> None:
    if (version := api.version()) not in SUPPORTED_VERSIONS:
        raise UnsupportedImmichVersion(f"Immich {version} has not been tested")
    if UUID(api.me()) != owner:
        raise PermissionError("this key belongs to somebody else")


def make(conn: psycopg.Connection, api: ImmichAPI, owner: UUID, shots: list[list[str]]) -> int:
    """The first of each shot goes on top. Whatever is in a stack already, deleted, or not on the same shelf stays as it is."""
    _mine(api, owner)
    ledger, run, n = Ledger(conn), None, 0
    for ids in shots:
        photos = [_photo(api, i) for i in ids]
        if len(ids) < 2 or any(p is None or p["ownerId"] != str(owner) or p.get("isTrashed") for p in photos):
            continue
        if len({p["visibility"] for p in photos}) > 1 or photos[0]["visibility"] not in ("timeline", "archive"):
            continue
        if any(p["isFavorite"] for p in photos[1:]) and not photos[0]["isFavorite"]:
            continue  # it would disappear behind one they did not choose
        planned = conn.execute("SELECT id FROM almanac.change WHERE op='create_stack' AND status='planned' AND owner_id=%s AND target->'asset_ids' = %s",
                               (owner, Jsonb(ids))).fetchone()
        found = {p["stack"]["id"] for p in photos if p.get("stack")}
        if found:  # theirs, or ours from a run that was cut off
            if planned and len(found) == 1 and _stack(api, s := found.pop()) == (ids[0], set(ids)):
                ledger.applied(planned[0], {"asset_ids": ids, "stack_id": s})
            continue
        if planned:
            change = planned[0]
        else:
            run = run or ledger.start_run("stacks", dry_run=False)
            change = ledger.record(run, Change("create_stack", owner, {"asset_ids": ids}))
        ledger.applied(change, {"asset_ids": ids, "stack_id": api.create_stack(ids)})
        n += 1
    return n


def take_back(conn: psycopg.Connection, api: ImmichAPI, owner: UUID) -> int:
    """Take apart what Almanac stacked, except stacks a person has changed since: those are theirs. No photo is deleted."""
    _mine(api, owner)
    n = 0
    for change, target in conn.execute("SELECT id, target FROM almanac.change WHERE op='create_stack' AND status='applied' AND owner_id=%s ORDER BY id DESC", (owner,)).fetchall():
        if _stack(api, target["stack_id"]) == (target["asset_ids"][0], set(target["asset_ids"])):
            api.delete_stack(target["stack_id"])
            n += 1
        conn.execute("UPDATE almanac.change SET status='undone' WHERE id=%s", (change,))
    return n
