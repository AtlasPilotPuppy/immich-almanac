"""Turns intended changes into Immich state. This phase ships the dry run only.

The API and SQL backends are specified in docs/research/immich-api.md and
docs/research/immich-capabilities.md.
"""
from __future__ import annotations

from dataclasses import replace
from typing import Protocol
from uuid import UUID

from almanac.ledger import Change, Ledger


class StateReader(Protocol):
    def current_state(self, asset_ids: list[UUID]) -> dict[UUID, dict]: ...

    def album_owner(self, album_id: UUID) -> UUID | None: ...


class Publisher(Protocol):
    def publish(self, run_id: UUID, changes: list[Change]) -> "Result": ...


class Result:
    def __init__(self) -> None:
        self.accepted: list[Change] = []
        self.rejected: list[tuple[Change, str]] = []


def _asset_ids(change: Change) -> list[UUID]:
    t = change.target
    raw = t.get("asset_ids") or ([t["asset_id"]] if "asset_id" in t else [])
    return [UUID(str(a)) for a in raw]


_SINGLE = {"set_rating", "set_visibility"}
_SUPPORTED = _SINGLE | {"create_stack", "create_album", "add_album_assets", "create_memory"}


def check(change: Change, state: dict[UUID, dict], sharers: frozenset[UUID] = frozenset(),
          album_owner: UUID | None = None) -> tuple[Change | None, str]:
    """The rules every backend obeys: own assets only, never overwrite the user's curation.

    `sharers` are the users who have opted in to family albums. It is empty by default.
    """
    if change.op not in _SUPPORTED:
        return None, "unsupported operation"  # deny by default; deletions come from the ledger
    if change.op in _SINGLE and ("asset_ids" in change.target or "asset_id" not in change.target):
        return None, "needs exactly one asset_id"
    ids = _asset_ids(change)
    if not ids:
        return None, "no assets"
    if any(i not in state for i in ids):
        return None, "asset missing or deleted"
    if any(state[i]["visibility"] not in {"timeline", "archive"} for i in ids):
        return None, "hidden or locked asset"
    if change.op == "add_album_assets" and album_owner != change.owner_id:
        return None, "not the owner's album"
    for i in ids:
        other = state[i]["owner_id"]
        if other == change.owner_id:
            continue
        # Only albums may cross users, and only when both sides opted in: adding discloses the photo.
        if change.op not in {"create_album", "add_album_assets"} or \
                not {change.owner_id, other} <= sharers:
            return None, "asset belongs to another user"
    if change.op == "create_stack":
        if len(set(ids)) < 2:
            return None, "a stack needs two assets"
        if any(state[i]["stack_id"] for i in ids):
            return None, "already stacked"
    now = state[ids[0]]
    if change.op == "set_rating":
        if now["rating"] is not None:
            return None, "already rated"
        return replace(change, before={"rating": None}), ""
    if change.op == "set_visibility":
        if change.after != {"visibility": "archive"}:
            return None, "only archiving is allowed"
        if now["visibility"] != "timeline":
            return None, "not on the timeline"
        if now["favorite"] or (now["rating"] or 0) > 1:
            return None, "the user or Almanac values this photo"
        if now["stack_id"]:
            return None, "stacked"  # archiving a primary can hide the whole stack
        return replace(change, before={"visibility": "timeline"}), ""
    return change, ""


class DryRunPublisher:
    """Validates against live state and records what would happen. Writes nothing to Immich."""

    def __init__(self, source: StateReader, ledger: Ledger, sharers: frozenset[UUID] = frozenset()):
        self.source, self.ledger, self.sharers = source, ledger, sharers

    def publish(self, run_id: UUID, changes: list[Change]) -> Result:
        result = Result()
        claimed: set[UUID] = set()  # assets already stacked earlier in this same batch
        for change in changes:
            ids = _asset_ids(change)
            album = change.target.get("album_id") if change.op == "add_album_assets" else None
            checked, reason = check(change, self.source.current_state(ids) if ids else {}, self.sharers,
                                    self.source.album_owner(UUID(str(album))) if album else None)
            if checked and change.op == "set_visibility" and claimed.intersection(ids):
                checked, reason = None, "stacked"
            if checked and change.op == "create_stack":
                if claimed.intersection(ids):
                    checked, reason = None, "already stacked in this run"
                else:
                    claimed.update(ids)
            if checked is None:
                result.rejected.append((change, reason))
                continue
            self.ledger.record(run_id, checked)
            result.accepted.append(checked)
        return result
