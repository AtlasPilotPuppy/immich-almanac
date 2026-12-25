"""Schema migrations for the `almanac` schema."""
from __future__ import annotations

from pathlib import Path

import psycopg

MIGRATIONS = Path(__file__).resolve().parents[3] / "contracts" / "migrations"
_LOCK = 0x616C6D61  # advisory lock id: one migrator at a time


def _applied(conn: psycopg.Connection) -> set[str]:
    if conn.execute("SELECT to_regclass('almanac.schema_migration')").fetchone()[0] is None:
        return set()
    return {r[0] for r in conn.execute("SELECT name FROM almanac.schema_migration")}


def migrate(conn: psycopg.Connection, directory: Path = MIGRATIONS) -> list[str]:
    done = []
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(%s)", (_LOCK,))
        # Checked first: CREATE SCHEMA IF NOT EXISTS needs CREATE on the database even when it exists.
        if conn.execute("SELECT to_regnamespace('almanac')").fetchone()[0] is None:
            conn.execute("CREATE SCHEMA almanac")
        applied = _applied(conn)
        for path in sorted(directory.glob("*.up.sql")):
            name = path.name.removesuffix(".up.sql")
            if name in applied:
                continue
            conn.execute(path.read_text())
            conn.execute("CREATE TABLE IF NOT EXISTS almanac.schema_migration "
                         "(name text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())")
            conn.execute("INSERT INTO almanac.schema_migration (name) VALUES (%s)", (name,))
            done.append(name)
    return done


def rollback(conn: psycopg.Connection, directory: Path = MIGRATIONS) -> str | None:
    """Undo the newest applied migration."""
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(%s)", (_LOCK,))
        applied = sorted(_applied(conn))
        if not applied:
            return None
        name = applied[-1]
        conn.execute((directory / f"{name}.down.sql").read_text())
        conn.execute("DELETE FROM almanac.schema_migration WHERE name = %s", (name,))
    return name
