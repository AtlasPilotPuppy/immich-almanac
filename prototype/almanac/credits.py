"""Who pays for what the models do.

Everybody has a pool of credits in USD, and whoever starts something pays for it out of theirs. Managers (the admins of Immich, whoever set the
page up, and those one of them named) have no pool: only the budget of the whole server ends what they start. Work the server begins by itself
uses nobody's credits, and leaves alone what was given to people and not spent yet. Who does not have enough asks, and a manager says yes or no.

Credits are a limit, not money put aside: the ledger holds every call to the budget, the limit of its run and the pool of who pays."""
from __future__ import annotations

import math
from uuid import UUID

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from almanac.jobs import Queue

SHORT = "you do not have enough credits for this: ask for approval"
DAYS, HOUR = 30, 3600  # a request waits so long for an answer; managers get at most one mail in so many seconds
NEARLY = 0.8  # of the budget: managers hear of it


def sync(conn: psycopg.Connection, db, first: UUID | None = None) -> None:
    """Who is an admin of Immich now. The worker cannot look there itself."""
    admins = db.admins()
    for u in db.user_names():
        conn.execute("INSERT INTO almanac.money AS m (user_id, keeper, immich) VALUES (%s,%s,%s) ON CONFLICT (user_id) DO UPDATE SET keeper=excluded.keeper, immich=excluded.immich "
                     "WHERE (m.keeper, m.immich) IS DISTINCT FROM (excluded.keeper, excluded.immich)", (u, u == first, u in admins or u == first))


def manages(conn, user: UUID | None) -> bool:
    return bool(conn.execute("SELECT 1 FROM almanac.money WHERE user_id=%s AND (immich OR manages)", (user,)).fetchone())


def names_managers(conn, user: UUID) -> bool:
    return bool(conn.execute("SELECT 1 FROM almanac.money WHERE user_id=%s AND immich", (user,)).fetchone())


def balance(conn, user: UUID) -> float:
    return float(conn.execute("SELECT (SELECT COALESCE(sum(usd),0) FROM almanac.credit WHERE user_id=%s) - (SELECT COALESCE(sum(cost_usd),0) FROM almanac.model_call WHERE payer=%s AND NOT uncounted)", (user, user)).fetchone()[0])


def left(conn, user: UUID) -> float | None:
    """What this person can still spend; None: no pool, they are a manager."""
    return None if manages(conn, user) else max(0.0, balance(conn, user))


def aside(conn) -> float:
    """Given to people and not spent yet: work by itself does not touch it."""
    return float(conn.execute("SELECT COALESCE(sum(GREATEST(x.left, 0)),0) FROM (SELECT c.user_id, sum(c.usd) - (SELECT COALESCE(sum(cost_usd),0) FROM almanac.model_call m WHERE m.payer = c.user_id AND NOT m.uncounted) AS left "
                              "FROM almanac.credit c WHERE NOT EXISTS (SELECT 1 FROM almanac.money y WHERE y.user_id = c.user_id AND (y.immich OR y.manages)) GROUP BY 1) x").fetchone()[0])


def need(usd: float) -> float:
    """What has to be there to begin: prices are averages, and the ledger books the worst case before each call."""
    return math.ceil(round(max(usd * 1.1, usd + 0.05) * 100, 6)) / 100 if usd > 0 else 0.0


def afford(conn, user: UUID, usd: float) -> None:
    if usd > 0 and (mine := left(conn, user)) is not None and mine < usd:
        raise ValueError(SHORT)


def per_trip(conn) -> float | None:
    """What a trip has cost so far, all steps together."""
    usd, n = conn.execute("SELECT (SELECT sum(cost_usd) FROM almanac.model_call), (SELECT count(DISTINCT c.trip_id) FROM almanac.caption c JOIN almanac.caption_text t ON t.caption_id = c.id)").fetchone()
    return float(usd) / n if usd and n else None


# --- what managers do -------------------------------------------------------------------------------------------

def _amount(usd, low: float = 0) -> float:
    if type(usd) not in (int, float) or not low <= usd <= 1000:
        raise ValueError("an amount in USD")
    return round(float(usd), 2)


def _note(text) -> str | None:
    return " ".join(str(text or "").split())[:300] or None


def give(conn, by: UUID, users: list[UUID], usd, note=None, monthly=None) -> None:
    """To each of these people. Below zero takes back, but never more than is left. monthly: from the next month on so much more every month."""
    usd = _amount(usd, -1000)
    monthly = None if monthly is None else _amount(monthly)
    if not users or not usd and monthly is None:
        raise ValueError("choose somebody, and an amount")
    with conn.transaction():
        for u in users:
            if usd < 0 and -usd > balance(conn, u) + 0.005:
                raise ValueError("they have less than that left")
            if usd:
                conn.execute("INSERT INTO almanac.credit (user_id, usd, why, by, note) VALUES (%s,%s,'given',%s,%s)", (u, usd, by, _note(note)))
            if monthly is not None:
                conn.execute("INSERT INTO almanac.money AS m (user_id, monthly) VALUES (%s,%s) ON CONFLICT (user_id) DO UPDATE SET monthly_at=CASE WHEN m.monthly = 0 THEN now() ELSE m.monthly_at END, monthly=excluded.monthly", (u, monthly))


def name_manager(conn, by: UUID, user: UUID, on: bool) -> None:
    if not names_managers(conn, by):
        raise ValueError("only an admin of Immich says who manages")
    if type(on) is not bool or names_managers(conn, user):
        raise ValueError("an admin of Immich always manages")
    conn.execute("INSERT INTO almanac.money (user_id, manages) VALUES (%s,%s) ON CONFLICT (user_id) DO UPDATE SET manages=excluded.manages", (user, on))


def mails(conn, by: UUID, user: UUID, on: bool) -> None:
    if type(on) is not bool or by != user and not names_managers(conn, by):
        raise ValueError("only they themselves or an admin of Immich can change this")
    conn.execute("INSERT INTO almanac.money (user_id, mails) VALUES (%s,%s) ON CONFLICT (user_id) DO UPDATE SET mails=excluded.mails", (user, on))


# --- asking and answering ---------------------------------------------------------------------------------------

def ask(conn, user: UUID, key: str, usd, body: dict | None = None, note=None) -> int:
    """Once more about the same thing changes what was asked."""
    if (usd := _amount(usd)) < 0.01:
        raise ValueError("an amount in USD")
    if manages(conn, user):
        raise ValueError("a manager needs no approval")
    return conn.execute("INSERT INTO almanac.request (user_id, key, usd, body, note) VALUES (%s,%s,%s,%s,%s) ON CONFLICT (user_id, key) WHERE state='open' DO UPDATE SET usd=excluded.usd, body=excluded.body, "
                        "note=excluded.note, asked_at=now() RETURNING id", (user, key, usd, Jsonb(body or {}), _note(note))).fetchone()[0]


def answer(conn, by: UUID, i: int, yes: bool, usd=None, note=None) -> dict:
    """A manager's word. usd: how much is given; None: what is missing. Only the first answer counts. What was asked for is begun by the caller."""
    if type(yes) is not bool or not manages(conn, by):
        raise ValueError("only a manager answers requests")
    with conn.transaction():
        r = conn.cursor(row_factory=dict_row).execute("SELECT * FROM almanac.request WHERE id=%s AND state='open' FOR UPDATE", (i,)).fetchone()
        if not r:
            raise ValueError("this request is answered or taken back already")
        if yes:
            usd = missing(conn, r) if usd is None else _amount(usd)
            if usd:
                conn.execute("INSERT INTO almanac.credit (user_id, usd, why, by, note, request) VALUES (%s,%s,'approved',%s,%s,%s)", (r["user_id"], usd, by, _note(note), i))
        conn.execute("UPDATE almanac.request SET state=%s, answered_by=%s, answer=%s, answered_at=now() WHERE id=%s", ("approved" if yes else "declined", by, _note(note), i))
    return r


def missing(conn, r: dict) -> float:
    """For credits as such: all of it. For something with a price: what their pool lacks."""
    if r["key"] == "credits":
        return float(r["usd"])
    return max(0.0, math.ceil(round((float(r["usd"]) - max(0.0, balance(conn, r["user_id"]))) * 100, 6)) / 100)


def withdraw(conn, user: UUID, i: int) -> str:
    row = conn.execute("UPDATE almanac.request SET state='withdrawn', answered_at=now() WHERE id=%s AND user_id=%s AND state='open' RETURNING key", (i, user)).fetchone()
    if not row:
        raise ValueError("this request is answered or taken back already")
    return row[0]


def requests(conn, user: UUID | None = None, state: str | None = None, limit: int = 60) -> list[dict]:
    return conn.cursor(row_factory=dict_row).execute("SELECT * FROM almanac.request WHERE (%s::uuid IS NULL OR user_id=%s) AND (%s::text IS NULL OR state=%s) ORDER BY state <> 'open', COALESCE(answered_at, asked_at) DESC LIMIT %s",
                                                     (user, user, state, state, limit)).fetchall()


# --- the runner's part ------------------------------------------------------------------------------------------

def monthly(conn) -> int:
    """What a new month brings, once for each person. A month in which the server was off brings nothing afterwards."""
    return conn.execute("INSERT INTO almanac.credit (user_id, usd, why, month) SELECT user_id, monthly, 'monthly', date_trunc('month', now())::date FROM almanac.money m WHERE monthly > 0 AND NOT immich AND NOT manages "
                        "AND monthly_at < date_trunc('month', now()) AND EXISTS (SELECT 1 FROM almanac.access a WHERE a.user_id = m.user_id) ON CONFLICT DO NOTHING").rowcount


def expire(conn) -> list[str]:
    return [k for k, in conn.execute("UPDATE almanac.request SET state='expired', answered_at=now() WHERE state='open' AND asked_at < now() - make_interval(days => %s) RETURNING key", (DAYS,))]


def _to(conn) -> list[UUID]:
    """Managers who may come in and want mails."""
    return [u for u, in conn.execute("SELECT user_id FROM almanac.money m WHERE mails AND (immich OR manages) AND (keeper OR EXISTS (SELECT 1 FROM almanac.access a WHERE a.user_id = m.user_id)) ORDER BY user_id")]


def wants(conn, also: UUID | None) -> list[UUID]:
    """Those managers, and somebody whom it is about, unless they want no mails."""
    if also is None or also in (them := _to(conn)):
        return _to(conn)
    return them + [u for u, in conn.execute("SELECT user_id FROM almanac.money WHERE user_id=%s AND mails", (also,))]


def mail(conn, user: UUID, key: str, subject: str, body: str) -> None:
    Queue(conn).enqueue("mail", f"{key}:{user}", {"owner": str(user), "subject": subject, "body": body}, again=True)


ABOUT = {"run": "a run", "write": "the captions of a trip", "score": "scores for the photos of a trip", "credits": "credits"}


def tell(conn, names: dict[UUID, str], budget: float, spent: float) -> None:
    """Mails: new requests in one mail to managers, an hour apart; an answer to who asked; and once when the budget is nearly, and quite, spent."""
    fresh = [r for r in requests(conn, state="open") if r["mailed_at"] is None]
    if fresh and not conn.execute("SELECT 1 FROM almanac.request WHERE mailed_at > now() - make_interval(secs => %s)", (HOUR,)).fetchone():
        lines = [f"- {names.get(r['user_id'], 'Somebody')}: ${r['usd']} for {ABOUT[r['key'].partition(':')[0]]}" + (f". “{r['note']}”" if r["note"] else "") for r in requests(conn, state="open")]
        for u in _to(conn):
            mail(conn, u, f"asked:{fresh[0]['id']}", f"Almanac: {len(lines)} request{'s' * (len(lines) > 1)} for credits", "\n".join([*lines, "", "Approve or decline under Requests in Almanac. You can switch these mails off under People."]))
        conn.execute("UPDATE almanac.request SET mailed_at=now() WHERE id = ANY(%s)", ([r["id"] for r in fresh],))
    for r in conn.cursor(row_factory=dict_row).execute("SELECT r.* FROM almanac.request r JOIN almanac.money m USING (user_id) WHERE state IN ('approved','declined') AND answered_at > now() - interval '1 day' AND m.mails "
                                                       "AND NOT EXISTS (SELECT 1 FROM almanac.notice WHERE key = 'answer:' || r.id)").fetchall():
        if conn.execute("INSERT INTO almanac.notice (key) VALUES (%s) ON CONFLICT DO NOTHING", (f"answer:{r['id']}",)).rowcount:
            yes, what = r["state"] == "approved", ABOUT[r["key"].partition(":")[0]]
            mail(conn, r["user_id"], f"answer:{r['id']}", f"Almanac: your request was {r['state']}", "\n".join(filter(None, [f"{names.get(r['answered_by'], 'A manager')} {'approved' if yes else 'declined'} your request for {what}.",
                  r["answer"] and f"“{r['answer']}”", yes and r["problem"] and f"It could not begin: {r['problem']}. The credits are yours, so you can start it again."])))
    if budget > 0:
        for part, say in ((1.0, "is used up. Nothing more is sent to a model until a manager raises it"), (NEARLY, f"is used up to {round(100 * spent / budget)}%")):
            if spent >= part * budget - 0.01 * (part == 1):
                if conn.execute("INSERT INTO almanac.notice (key) VALUES (%s) ON CONFLICT DO NOTHING", (f"budget:{part}:{budget:.2f}",)).rowcount:
                    for u in _to(conn):
                        mail(conn, u, f"budget:{part}:{budget:.2f}", "Almanac: the budget", f"The budget of ${budget:.2f} {say}.\n")
                break
