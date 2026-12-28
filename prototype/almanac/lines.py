"""One database for many at once: a pool (psycopg_pool) that can be used like a single connection. Whoever answers a request takes a turn and has a
connection of their own for as long as it lasts, so nobody waits for a long question of somebody else.

While somebody only reads, the same question is asked once: a page about 200 trips would otherwise ask thousands of times who shares with whom."""
from __future__ import annotations

import threading
from contextlib import contextmanager

from psycopg_pool import ConnectionPool

MOST = 2000  # rows of an answer that is kept until the request is over


def _own(x):
    """A copy somebody may change. Lists, sets and JSON is all that a database answers with."""
    kind = type(x)
    if kind is dict:
        return {k: _own(v) for k, v in x.items()}
    return kind(map(_own, x)) if kind in (list, tuple) else set(x) if kind is set else x


class Kept:
    """An answer that was read already. What a caller changes in it stays with that caller."""

    def __init__(self, rows: list[tuple], description, plain: bool):
        self._rows, self._at, self._plain, self.description, self.rowcount = rows, 0, plain, description, len(rows)

    def fetchone(self):
        row = self._rows[self._at] if self._at < len(self._rows) else None
        self._at += 1
        return row if self._plain or row is None else _own(row)

    def fetchall(self) -> list:
        rows, self._at = self._rows[self._at:], len(self._rows)
        return rows if self._plain else _own(rows)

    def __iter__(self):
        while (row := self.fetchone()) is not None:
            yield row


def _key(x):
    """The parameters of a question as something to look up, or TypeError."""
    if isinstance(x, (list, tuple)):
        return type(x), tuple(x)
    if isinstance(x, dict):
        return tuple((k, _key(v)) for k, v in x.items())
    hash(x)
    return type(x), x


class Lines:
    def __init__(self, dsn: str, most: int = 10, configure=None):
        self._mine = threading.local()
        self._pool = ConnectionPool(dsn, min_size=1, max_size=most, kwargs={"autocommit": True}, configure=configure, check=ConnectionPool.check_connection, open=True)

    @contextmanager
    def turn(self, reading: bool = False):
        """A connection of one's own. reading: nothing is changed, so what was asked once need not be asked again."""
        if getattr(self._mine, "line", None) is not None:
            yield
            return
        with self._pool.connection() as line:
            self._mine.line, self._mine.memo = line, {} if reading else None
            try:
                yield
            finally:
                self._mine.line = self._mine.memo = None

    @property
    def memo(self) -> dict | None:
        """What this request may keep until it is over, or None if it changes something."""
        return getattr(self._mine, "memo", None)

    def execute(self, query, params=None, **more):
        line, memo = getattr(self._mine, "line", None), self.memo
        if line is None:  # a single question between requests
            with self._pool.connection() as line:
                return line.execute(query, params, **more)
        if memo is None:
            return line.execute(query, params, **more)
        if isinstance(query, str) and "pg_stat_" in query:  # how often something changed: always asked anew, and it changes nothing
            return line.execute(query, params, **more)
        if more or not isinstance(query, str) or not query.lstrip()[:6].upper() == "SELECT" or "FOR UPDATE" in query or "pg_" in query:
            memo.clear()  # it changes something after all
            return line.execute(query, params, **more)
        try:
            key = query, _key(params)
            if key in memo:
                return Kept(*memo[key])
        except TypeError:  # parameters that cannot be looked up
            return line.execute(query, params)
        cur = line.execute(query, params)
        rows = cur.fetchall()
        if len(rows) > MOST:
            return Kept(rows, cur.description, True)
        memo[key] = rows, cur.description, not any(isinstance(v, (dict, list, set)) for r in rows for v in r)
        return Kept(*memo[key])

    @contextmanager
    def transaction(self):
        with self.turn():
            if self.memo is not None:
                self.memo.clear()
            with self._mine.line.transaction() as t:
                yield t

    def cursor(self, *args, **more):
        if getattr(self._mine, "line", None) is None:
            raise RuntimeError("take a turn first")
        if self.memo is not None:
            self.memo.clear()  # it may be for a change
        return self._mine.line.cursor(*args, **more)

    @property
    def closed(self) -> bool:
        return self._pool.closed

    def close(self) -> None:
        self._pool.close()
