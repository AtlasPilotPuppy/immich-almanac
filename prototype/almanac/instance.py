"""Defaults for everybody on this server, which an admin sets on the page. They stand over the settings file; what a person chose for
themselves stands over them, and a person's no to the cloud always holds."""
from __future__ import annotations

import re
from dataclasses import replace
from datetime import date
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from almanac.config import ConsentMode, Settings

GETS = ("there", "ask", "members")  # who gets the album of a trip, see almanac.readers
MAIL_TO = ("guests", "all")  # who is told by mail when an album is shared
RULES = ("most", "taken", "asked")  # whose an album of several people is
# What lets people see more of each other's photos and words, or send more of them. Only an admin of Immich changes these.
OPENS = ("send_shared", "admins_lend", "open_words", "same_people", "join_faces", "write_back", "write_words", "link_albums", "take_changes", "db_write", "gets", "guest_upload", "mail_to", "cloud", "score", "private_filter")
PAIRS = (15, 60, 300, 900, 0)  # seconds
LOOKS = (15, 60, 360, 720, 1440)  # minutes
FILTERS = ("careful", "balanced")  # see tagger.closer
WRITES = ("run", "day", "week", "over", "asked")  # see config.write_every
HOURS, LEAST, LONGEST, KEYS = (6, 12, 24), (None, 1, 25, 50, 100, 250), (7, 14, 30), (0, 0.5, 1, 1.5, 2)


def said(conn: psycopg.Connection) -> dict:
    row = conn.execute("SELECT said FROM almanac.instance").fetchone()
    return row[0] if row else {}


def over(settings: Settings, conn: psycopg.Connection) -> Settings:
    """The settings as they are now. Looked up for every job and every round, so that a change on the page counts at once."""
    now = said(conn)
    if not now:
        return settings
    since = date.fromisoformat(now["since"]) if now.get("since") else settings.date_floor
    floor = since if now.get("start") else min(settings.date_floor, since)
    if "cloud" in now:
        settings = replace(settings, consent_mode=ConsentMode.OPT_OUT if now["cloud"] else ConsentMode.OPT_IN, every_hours=now["every_hours"], everybody=now["everybody"], score_all=now["score"])
    return replace(settings, date_floor=floor, budget_usd=now.get("budget", settings.budget_usd) + grown(now), budget_monthly=now.get("budget_monthly", 0.0), auto=now.get("auto"),
                   least=now.get("least"), longest=now.get("longest", settings.longest), keys=now.get("keys", settings.keys), album_owner=now.get("album_owner", settings.album_owner), send_shared=now.get("send_shared", settings.send_shared), write_back=now.get("write_back", settings.write_back),
                   admins_lend=now.get("admins_lend", settings.admins_lend), open_words=now.get("open_words", settings.open_words),
                   **{k: now.get(k, getattr(settings, k)) for k in ("write_words", "link_albums", "take_changes", "same_people", "join_faces", "album_else", "db_write", "gets", "guest_upload", "mail_to", "near", "pairs_every", "look_every", "write_every", "private_filter")}, auto_add=tuple(now.get("auto_add", settings.auto_add)))


def grown(now: dict, today: date | None = None) -> float:
    """What the months since somebody set the budget have added to it."""
    if not now.get("budget_monthly"):
        return 0.0
    today, then = today or date.today(), date.fromisoformat(now["budget_from"])
    return max(0, (today.year - then.year) * 12 + today.month - then.month) * now["budget_monthly"]


def recent(settings: Settings, conn: psycopg.Connection) -> date:
    """Where the new photos begin and the older ones end: as somebody said on the page, else as in the settings file."""
    now = said(conn)
    return date.fromisoformat(now["start"]) if now.get("start") else settings.date_floor


def begin(conn: psycopg.Connection, settings: Settings, by: UUID, start) -> None:
    """Start with photos from this day on. What is sorted already stays sorted, also if it is older: otherwise its trips would be gone."""
    day = date.fromisoformat(str(start))
    if not date(1900, 1, 1) <= day <= date.today():
        raise ValueError("a day between 1900 and today")
    done = conn.execute("SELECT min(since) FROM almanac.watched").fetchone()[0]
    auto = said(conn).get("auto")
    put(conn, by, start=day.isoformat(), since=min(day, done or day).isoformat(), **({"auto": {**auto, "since": day.isoformat()}} if auto else {}))


def shown(settings: Settings) -> dict:
    return {"near": settings.near, "pairs_every": settings.pairs_every, "look_every": settings.look_every, "write_every": settings.write_every, "private_filter": settings.private_filter, "join_faces": settings.join_faces, "mail_to": settings.mail_to, "cloud": settings.consent_mode is ConsentMode.OPT_OUT, "every_hours": settings.every_hours, "everybody": settings.everybody, "score": settings.score_all,
            "least": settings.least, "longest": settings.longest, "keys": settings.keys, "album_owner": settings.album_owner, "send_shared": settings.send_shared, "write_back": settings.write_back, "write_words": settings.write_words, "link_albums": settings.link_albums, "take_changes": settings.take_changes, "db_write": settings.db_write, "gets": settings.gets, "guest_upload": settings.guest_upload, "admins_lend": settings.admins_lend, "open_words": settings.open_words, "auto_add": list(settings.auto_add), "same_people": settings.same_people, "album_else": settings.album_else, "choices": {"hours": HOURS, "pairs": PAIRS, "looks": LOOKS, "writes": WRITES, "least": LEAST, "longest": LONGEST, "keys": KEYS}}


def save(conn: psycopg.Connection, settings: Settings, by: UUID, body: dict, may_score) -> None:
    """may_score(to, what): whether that is what is really sent, and to whom. A yes counts for no more than it said."""
    score = body.get("score") or None
    if body.get("every_hours") not in HOURS or body.get("least") not in LEAST or type(body.get("least")) is bool or body.get("longest", 14) not in LONGEST or body.get("keys", 1) not in KEYS or not all(type(body.get(k)) is bool for k in ("cloud", "everybody")):
        raise ValueError("unknown choice")
    if score is not None and not (isinstance(score, dict) and set(score) == {"to", "what"} and may_score(score["to"], score["what"])):
        raise ValueError("who gets the pictures, or what is sent with them, has changed: please load the page again")
    whose = body.get("album_owner", settings.album_owner)
    if whose not in RULES:
        whose = str(UUID(str(whose)))
    more = {k: body.get(k, getattr(settings, k)) for k in ("send_shared", "write_back", "write_words", "link_albums", "take_changes", "db_write", "guest_upload", "admins_lend", "open_words", "same_people", "join_faces")}
    if (other := body.get("album_else", settings.album_else)) not in RULES:
        raise ValueError("unknown choice")
    if (gets := body.get("gets", settings.gets)) not in GETS:
        raise ValueError("unknown choice")
    if (mail_to := body.get("mail_to", settings.mail_to)) not in MAIL_TO:
        raise ValueError("unknown choice")
    if type(near := body.get("near", settings.near)) is not int or not 0 <= near <= 3:
        raise ValueError("unknown choice")
    if type(pairs := body.get("pairs_every", settings.pairs_every)) is not int or pairs not in PAIRS:
        raise ValueError("unknown choice")
    if type(looks := body.get("look_every", settings.look_every)) is not int or looks not in LOOKS or (writes := body.get("write_every", settings.write_every)) not in WRITES:
        raise ValueError("unknown choice")
    if (careful := body.get("private_filter", settings.private_filter)) not in FILTERS:
        raise ValueError("unknown choice")
    if not all(type(v) is bool for v in more.values()):
        raise ValueError("unknown choice")
    data = {**more, "near": near, "pairs_every": pairs, "look_every": looks, "write_every": writes, "private_filter": careful, "gets": gets, "mail_to": mail_to, "album_owner": whose, "album_else": other, "cloud": body["cloud"], "every_hours": body["every_hours"], "everybody": body["everybody"], "score": score, "least": body.get("least"), "longest": body.get("longest", 14), "keys": body.get("keys", 1)}
    if more["link_albums"] and (here := body.get("address")) is not None:
        if not isinstance(here, str) or len(here) > 200 or not re.fullmatch(r"https?://[A-Za-z0-9.\-]+(:\d+)?", here):
            raise ValueError("the address of this page looks wrong")
        data["address"] = here
    put(conn, by, **data)


def put(conn: psycopg.Connection, by: UUID | None, **some) -> None:
    """Change only these."""
    conn.execute("INSERT INTO almanac.instance AS i (said, by) VALUES (%s,%s) ON CONFLICT (one) DO UPDATE SET said = i.said || excluded.said, by=excluded.by, at=now()", (Jsonb(some), by))


def spending(conn: psycopg.Connection, settings: Settings, by: UUID, body: dict, to: list[str]) -> None:
    """The budget for everything together, and whether new photos are worked on without asking: {"budget", "monthly": added to it every month, "auto": None or {"usd", "to", "unseen", "since"}}."""
    fine = lambda x: type(x) in (int, float) and 0 <= x < 100000
    auto = body.get("auto")
    if not fine(body.get("budget")):
        raise ValueError("the budget is an amount in USD")
    if not fine(monthly := body.get("monthly", settings.budget_monthly)):
        raise ValueError("what a month adds is an amount in USD")
    if auto is not None:
        if set(auto) != {"usd", "to", "unseen", "since"} or not fine(auto["usd"]) or type(auto["unseen"]) is not bool or sorted(auto["to"]) != sorted(to):
            raise ValueError("who gets the pictures, or a choice, has changed: please load the page again")
        date.fromisoformat(auto["since"])
    put(conn, by, budget=float(body["budget"]), budget_monthly=float(monthly), budget_from=date.today().isoformat(), auto=auto)
