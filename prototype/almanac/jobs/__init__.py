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
    work: int | None = None  # the run it belongs to


class NotReady(RuntimeError):
    """Something outside the job is missing, such as a key. It waits, without using up its attempts."""


class Queue:
    """Expects an autocommit connection: every method is one short transaction."""

    def __init__(self, conn: psycopg.Connection, work: int | None = None, payer: UUID | None = None):
        """work: the run that new jobs belong to. They are handed out only while it is being sent. payer: whose credits they use outside a run."""
        self.conn, self.work, self.payer = conn, work, payer

    def enqueue(self, kind: str, key: str, payload: dict | None = None, priority: int = 0, again: bool = False, rerun: bool = False) -> bool:
        """again: a person asked once more, so a finished or dead job runs again. One that waits outside this run joins it, and whoever asks last pays.
        rerun: also one that is being done right now, once more after that: it may have read what counts before it was changed. Only for jobs that may be done twice."""
        cur = self.conn.execute(
            "INSERT INTO almanac.job AS j (kind, key, payload, priority, work_id, payer) VALUES (%s,%s,%s,%s,%s,%s) "
            "ON CONFLICT (kind, key) DO UPDATE SET state=CASE WHEN j.state='running' THEN 'running' ELSE 'queued' END, rerun=j.state='running', attempts=CASE WHEN j.state='running' THEN j.attempts ELSE 0 END, run_after=now(), last_error=NULL, payload=excluded.payload, work_id=excluded.work_id, payer=excluded.payer "
            "WHERE %s AND (j.state IN ('done','dead') OR j.state='queued' AND j.work_id IS DISTINCT FROM excluded.work_id AND excluded.work_id IS NOT NULL "
            "OR j.state='queued' AND j.work_id IS NULL AND excluded.payer IS NOT NULL AND j.payer IS DISTINCT FROM excluded.payer OR j.state='running' AND %s)", (kind, key, Jsonb(payload or {}), priority, self.work, self.payer, again, rerun))
        return cur.rowcount == 1

    def bury(self) -> int:
        """A job that keeps killing its worker must not be retried for ever. One that somebody asked for again meanwhile starts afresh."""
        self.conn.execute("UPDATE almanac.job SET state='queued', attempts=0, rerun=false, run_after=now(), lease_token=NULL, lease_until=NULL "
                          "WHERE state='running' AND lease_until < now() AND attempts >= max_attempts AND rerun")
        return self.conn.execute("UPDATE almanac.job SET state='dead', last_error='lease expired on final attempt' "
                                 "WHERE state='running' AND lease_until < now() AND attempts >= max_attempts").rowcount

    def waiting(self, kinds) -> list[str]:
        """Those of these kinds of which one may be ready, in this order. Only a look: whoever wants one has to claim it."""
        found = {k for k, in self.conn.execute(
            "SELECT k FROM unnest(%s::text[]) k WHERE EXISTS (SELECT 1 FROM almanac.job j WHERE j.kind = k AND (j.state='queued' AND j.run_after <= now() OR j.state='running' AND j.lease_until < now() AND j.attempts < j.max_attempts) "
            "AND (j.work_id IS NULL OR EXISTS (SELECT 1 FROM almanac.work w WHERE w.id = j.work_id AND w.state='sending')))", (list(kinds),))}
        return [k for k in kinds if k in found]

    def claim(self, kind: str, lease_seconds: float = 300, stuck: tuple[str, ...] = ()) -> Job | None:
        """stuck: instead one that waits for one of these reasons, whenever it was to be tried again."""
        row = self.conn.execute(
            """
            UPDATE almanac.job SET state='running', attempts=attempts+1,
                   lease_token=gen_random_uuid(), lease_until=now() + make_interval(secs => %s)
            WHERE id = (
              SELECT id FROM almanac.job
              WHERE kind=%s AND CASE WHEN %s::text[] = '{}' THEN state='queued' AND run_after <= now() OR state='running' AND lease_until < now()
                                     ELSE state='queued' AND last_error = ANY(%s) END
                AND NOT (state='running' AND attempts >= max_attempts)
                AND (work_id IS NULL OR EXISTS (SELECT 1 FROM almanac.work w WHERE w.id = work_id AND w.state='sending'))
              ORDER BY priority DESC, id
              FOR UPDATE SKIP LOCKED LIMIT 1)
            RETURNING id, kind, key, payload, attempts, lease_token, work_id
            """, (lease_seconds, kind, list(stuck), list(stuck))).fetchone()
        return Job(*row) if row else None

    def _finish(self, job: Job, sql: str, params: tuple = ()) -> bool:
        # The lease token stops a worker that lost its job from changing it.
        cur = self.conn.execute(
            f"UPDATE almanac.job SET {sql}, rerun=false, lease_token=NULL, lease_until=NULL "
            "WHERE id=%s AND lease_token=%s AND state='running'", (*params, job.id, job.lease_token))
        return cur.rowcount == 1

    def renew(self, job: Job, lease_seconds: float) -> bool:
        """Still working on it. False: the job was lost to another worker, so stop."""
        return self.conn.execute("UPDATE almanac.job SET lease_until=now() + make_interval(secs => %s) "
                                 "WHERE id=%s AND lease_token=%s AND state='running'",
                                 (lease_seconds, job.id, job.lease_token)).rowcount == 1

    def complete(self, job: Job) -> bool:
        return self._finish(job, "state=CASE WHEN rerun THEN 'queued' ELSE 'done' END, attempts=CASE WHEN rerun THEN 0 ELSE attempts END")

    def fail(self, job: Job, error: str, retry_in: float = 60) -> bool:
        return self._finish(
            job, "state=CASE WHEN attempts >= max_attempts AND NOT rerun THEN 'dead' ELSE 'queued' END, attempts=CASE WHEN rerun THEN 0 ELSE attempts END, "
                 "last_error=%s, run_after=now() + make_interval(secs => %s)", (error[:2000], retry_in))

    def release(self, job: Job, reason: str, retry_in: float) -> bool:
        """Put a job back untried: something outside it is missing, such as budget or a key."""
        return self._finish(job, "state='queued', attempts=attempts-1, last_error=%s, "
                                 "run_after=now() + make_interval(secs => %s)", (reason[:2000], retry_in))

    def counts(self, kind: str) -> dict[str, int]:
        return dict(self.conn.execute("SELECT state, count(*) FROM almanac.job WHERE kind=%s GROUP BY 1", (kind,)).fetchall())
