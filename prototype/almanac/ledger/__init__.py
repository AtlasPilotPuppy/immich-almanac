"""Record of every intended or applied change and every model call."""
from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from almanac import credits
from almanac.jobs import NotReady

_BUDGET_LOCK = 0x616C6D62
LIMIT = "the spending limit of this run is reached"
CREDITS = "the credits of whoever started this are used up"
BUDGET = "the budget of this server is used up"
UNDER_WAY = "10 minutes"  # a call that is older is not coming back


class BudgetExceeded(RuntimeError):
    pass


@dataclass(frozen=True)
class Change:
    op: str
    owner_id: UUID
    target: dict
    before: dict | None = None
    after: dict | None = None


INVERSE = {
    "create_stack": "delete_stack",
    "create_album": "delete_album",
    "add_album_assets": "remove_album_assets",
    "set_rating": "set_rating",
    "set_visibility": "set_visibility",
    "create_memory": "delete_memory",
}


class Ledger:
    """Expects an autocommit connection."""

    def __init__(self, conn: psycopg.Connection):
        self.conn = conn

    def start_run(self, stage: str, dry_run: bool) -> UUID:
        return self.conn.execute("INSERT INTO almanac.run (stage, dry_run) VALUES (%s,%s) RETURNING id",
                                 (stage, dry_run)).fetchone()[0]

    def record(self, run_id: UUID, change: Change, status: str = "planned") -> int:
        if change.op not in INVERSE:
            raise ValueError(f"unknown operation {change.op}")
        j = lambda v: None if v is None else Jsonb(v)
        return self.conn.execute(
            "INSERT INTO almanac.change (run_id, owner_id, op, target, before, after, status) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING id",
            (run_id, change.owner_id, change.op, Jsonb(change.target), j(change.before),
             j(change.after), status)).fetchone()[0]

    def applied(self, change_id: int, target: dict) -> None:
        """The change happened. target now says where, such as the new album's id."""
        self.conn.execute("UPDATE almanac.change SET status='applied', target=%s WHERE id=%s", (Jsonb(target), change_id))

    def changes(self, run_id: UUID, status: str | None = None) -> list[Change]:
        rows = self.conn.execute(
            "SELECT op, owner_id, target, before, after FROM almanac.change "
            "WHERE run_id=%s AND (%s::text IS NULL OR status=%s) ORDER BY id", (run_id, status, status))
        return [Change(*r) for r in rows]

    def undo_plan(self, run_id: UUID) -> list[Change]:
        """Inverse of what was applied, newest first. Publishing it is the publisher's job."""
        return [Change(INVERSE[c.op], c.owner_id, c.target, before=c.after, after=c.before)
                for c in reversed(self.changes(run_id, "applied"))]

    # --- model spend ---------------------------------------------------------

    def spent(self) -> float:
        return float(self.conn.execute(
            "SELECT COALESCE(sum(cost_usd),0) FROM almanac.model_call").fetchone()[0])

    def reserve(self, budget: float, estimate: float, *, cache_key: str, tier: str, model: str,
                owner_ids: list[UUID], work: int | None = None, job: int | None = None) -> int:
        """Book the worst-case cost before calling, so parallel workers cannot overshoot. work: the run it belongs to, with a limit of its own;
        else job says who pays. Close to a limit it waits until the calls under way are back: they cost less than was booked for them."""
        with self.conn.transaction():
            self.conn.execute("SELECT pg_advisory_xact_lock(%s)", (_BUDGET_LOCK,))
            payer = left = None
            if work is not None:
                state, left, payer, itself = self.conn.execute("SELECT state, limit_usd - (SELECT COALESCE(sum(cost_usd),0) FROM almanac.model_call WHERE work_id = w.id), payer, asked_by IS NULL FROM almanac.work w WHERE id=%s", (work,)).fetchone()
                if state != "sending":
                    raise NotReady("this run is not being sent now")
                if itself:  # what people were given stays for them
                    budget -= credits.aside(self.conn)
            elif job is not None:
                payer = (self.conn.execute("SELECT payer FROM almanac.job WHERE id=%s", (job,)).fetchone() or (None,))[0]
            free = payer is not None and credits.manages(self.conn, payer)

            def over(why, mine, value):
                if self.conn.execute(f"SELECT 1 FROM almanac.model_call WHERE status='reserved' AND created_at > now() - interval '{UNDER_WAY}' AND {mine} LIMIT 1", value).fetchone():
                    raise NotReady("the calls under way come back first")
                raise BudgetExceeded(why)
            if self.spent() + estimate > budget:
                over(BUDGET, "true", ())
            if left is not None and estimate > left:
                over(LIMIT, "work_id=%s", (work,))
            if payer is not None and not free and estimate > credits.balance(self.conn, payer):
                over(CREDITS, "payer=%s", (payer,))
            return self.conn.execute(
                "INSERT INTO almanac.model_call (cache_key, tier, model, owner_ids, status, cost_usd, work_id, job_id, payer, uncounted) "
                "VALUES (%s,%s,%s,%s,'reserved',%s,%s,%s,%s,%s) RETURNING id",
                (cache_key, tier, model, owner_ids, estimate, work, job, payer, free)).fetchone()[0]

    def settle(self, call_id: int, status: str, cost: float | None = None, response: dict | None = None,
               input_tokens: int | None = None, output_tokens: int | None = None, cached: int = 0, problem: str | None = None) -> None:
        """cost=None keeps the reservation: use it when we cannot know whether we were billed."""
        self.conn.execute(
            "UPDATE almanac.model_call SET status=%s, cost_usd=COALESCE(%s, cost_usd), response=%s, "
            "input_tokens=%s, output_tokens=%s, cached_tokens=%s, problem=%s WHERE id=%s",
            (status, cost, None if response is None else Jsonb(response), input_tokens,
             output_tokens, cached, problem and problem[:500], call_id))

    def cached(self, cache_key: str) -> dict | None:
        row = self.conn.execute(
            "SELECT response FROM almanac.model_call WHERE cache_key=%s AND status='ok' "
            "ORDER BY id DESC LIMIT 1", (cache_key,)).fetchone()
        return row[0] if row else None
