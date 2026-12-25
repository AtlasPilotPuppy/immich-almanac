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


def check(change: Change, state: dict[UUID, dict]) -> tuple[Change | None, str]:
    """The rules every backend obeys: own assets only, never overwrite the user's curation."""
    ids = _asset_ids(change)
    if not ids:
        return None, "no assets"
    if any(i not in state for i in ids):
        return None, "asset missing or deleted"
    # Albums and memories may hold family members' photos; asset edits may not cross owners.
    if change.op in {"create_stack", "set_rating", "set_visibility"} and \
            any(state[i]["owner_id"] != change.owner_id for i in ids):
        return None, "asset belongs to another user"
    if change.op == "create_stack" and len(set(ids)) < 2:
        return None, "a stack needs two assets"
    if change.op == "create_stack" and any(state[i]["visibility"] not in {"timeline", "archive"} for i in ids):
        return None, "hidden or locked asset"
    if change.op == "create_stack" and any(state[i]["stack_id"] for i in ids):
        return None, "already stacked"
    if change.op == "set_rating":
        if state[ids[0]]["rating"] is not None:
            return None, "already rated"
        return replace(change, before={"rating": None}), ""
    if change.op == "set_visibility":
        if state[ids[0]]["visibility"] != "timeline":
            return None, "not on the timeline"
        now = state[ids[0]]
        if now["favorite"] or (now["rating"] or 0) > 1:
            return None, "the user or Almanac values this photo"
        if now["stack_id"]:
            return None, "stacked"  # archiving a primary can hide the whole stack
        return replace(change, before={"visibility": "timeline"}), ""
    return change, ""


class DryRunPublisher:
    """Validates against live state and records what would happen. Writes nothing to Immich."""

    def __init__(self, source: StateReader, ledger: Ledger):
        self.source, self.ledger = source, ledger

    def publish(self, run_id: UUID, changes: list[Change]) -> Result:
        result = Result()
        claimed: set[UUID] = set()  # assets already stacked earlier in this same batch
        for change in changes:
            ids = _asset_ids(change)
            checked, reason = check(change, self.source.current_state(ids) if ids else {})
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
