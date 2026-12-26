"""Defaults for everybody on this server, which an admin sets on the page. They stand over the settings file; what a person chose for
themselves stands over them, and a person's no to the cloud always holds."""
from __future__ import annotations

from dataclasses import replace
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from almanac.config import ConsentMode, Settings

HOURS, LEAST, LONGEST, KEYS = (6, 12, 24), (None, 1, 25, 50, 100, 250), (7, 14, 30), (0, 0.5, 1, 1.5, 2)


def said(conn: psycopg.Connection) -> dict:
    row = conn.execute("SELECT said FROM almanac.instance").fetchone()
    return row[0] if row else {}


def over(settings: Settings, conn: psycopg.Connection) -> Settings:
    """The settings as they are now. Looked up for every job and every round, so that a change on the page counts at once."""
    now = said(conn)
    if not now:
        return settings
    return replace(settings, consent_mode=ConsentMode.OPT_OUT if now["cloud"] else ConsentMode.OPT_IN, every_hours=now["every_hours"],
                   everybody=now["everybody"], score_all=now["score"],
                   least=now.get("least"), longest=now.get("longest", settings.longest), keys=now.get("keys", settings.keys))


def shown(settings: Settings) -> dict:
    return {"cloud": settings.consent_mode is ConsentMode.OPT_OUT, "every_hours": settings.every_hours, "everybody": settings.everybody, "score": settings.score_all,
            "least": settings.least, "longest": settings.longest, "keys": settings.keys, "choices": {"hours": HOURS, "least": LEAST, "longest": LONGEST, "keys": KEYS}}


def save(conn: psycopg.Connection, settings: Settings, by: UUID, body: dict, may_score) -> None:
    """may_score(to, what): whether that is what is really sent, and to whom. A yes counts for no more than it said."""
    score = body.get("score") or None
    if body.get("every_hours") not in HOURS or body.get("least") not in LEAST or type(body.get("least")) is bool or body.get("longest", 14) not in LONGEST or body.get("keys", 1) not in KEYS or not all(type(body.get(k)) is bool for k in ("cloud", "everybody")):
        raise ValueError("unknown choice")
    if score is not None and not (isinstance(score, dict) and set(score) == {"to", "what"} and may_score(score["to"], score["what"])):
        raise ValueError("who gets the pictures, or what is sent with them, has changed: please load the page again")
    data = {"cloud": body["cloud"], "every_hours": body["every_hours"], "everybody": body["everybody"], "score": score, "least": body.get("least"), "longest": body.get("longest", 14), "keys": body.get("keys", 1)}
    conn.execute("INSERT INTO almanac.instance (said, by) VALUES (%s,%s) ON CONFLICT (one) DO UPDATE SET said=excluded.said, by=excluded.by, at=now()", (Jsonb(data), by))
