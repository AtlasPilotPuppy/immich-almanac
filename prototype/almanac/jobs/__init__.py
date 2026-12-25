"""A small resumable queue on Postgres. A worker holds a lease; a dead worker's job is reclaimed."""
from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb


@dataclass(frozen=True)
class Job:
    id: int
    kind: str
    key: str
    payload: dict
    attempts: int
    lease_token: UUID


class Queue:
    """Expects an autocommit connection: every method is one short transaction."""

    def __init__(self, conn: psycopg.Connection):
        self.conn = conn

    def enqueue(self, kind: str, key: str, payload: dict | None = None, priority: int = 0) -> bool:
        cur = self.conn.execute(
            "INSERT INTO almanac.job (kind, key, payload, priority) VALUES (%s,%s,%s,%s) "
            "ON CONFLICT (kind, key) DO NOTHING", (kind, key, Jsonb(payload or {}), priority))
        return cur.rowcount == 1

    def claim(self, kind: str, lease_seconds: float = 300) -> Job | None:
        # A job that keeps killing its worker must not be retried for ever.
        self.conn.execute(
            "UPDATE almanac.job SET state='dead', last_error='lease expired on final attempt' "
            "WHERE kind=%s AND state='running' AND lease_until < now() AND attempts >= max_attempts",
            (kind,))
        row = self.conn.execute(
            """
            UPDATE almanac.job SET state='running', attempts=attempts+1,
                   lease_token=gen_random_uuid(), lease_until=now() + make_interval(secs => %s)
            WHERE id = (
              SELECT id FROM almanac.job
              WHERE kind=%s AND ((state='queued' AND run_after <= now())
                              OR (state='running' AND lease_until < now()))
              ORDER BY priority DESC, id
              FOR UPDATE SKIP LOCKED LIMIT 1)
            RETURNING id, kind, key, payload, attempts, lease_token
            """, (lease_seconds, kind)).fetchone()
        return Job(*row) if row else None

    def _finish(self, job: Job, sql: str, params: tuple = ()) -> bool:
        # The lease token stops a worker that lost its job from changing it.
        cur = self.conn.execute(
            f"UPDATE almanac.job SET {sql}, lease_token=NULL, lease_until=NULL "
            "WHERE id=%s AND lease_token=%s AND state='running'", (*params, job.id, job.lease_token))
        return cur.rowcount == 1

    def complete(self, job: Job) -> bool:
        return self._finish(job, "state='done'")

    def fail(self, job: Job, error: str, retry_in: float = 60) -> bool:
        return self._finish(
            job, "state=CASE WHEN attempts >= max_attempts THEN 'dead' ELSE 'queued' END, "
                 "last_error=%s, run_after=now() + make_interval(secs => %s)", (error[:2000], retry_in))
