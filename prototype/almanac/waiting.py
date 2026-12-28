"""The queue as people see it: what is being worked on, what waits and for whom or what, and what failed, with a way to try it again. All of
it is in the database, so it is still there after a restart. A lease tells when a program died with a job in its hands: then it is taken again."""
from __future__ import annotations

from collections import defaultdict
from uuid import UUID

WHAT = {"score": "Score photos", "detect": "Label occasions", "caption": "Write captions", "weigh": "Weigh the occasions of a trip", "publish": "Make or change albums", "lend": "Make shared albums",
        "stack": "Stack similar photos", "note": "Write scores into Immich", "name": "Write names into Immich", "face": "Tell Immich who somebody is", "mail": "Send mails"}
FREE = {"publish", "lend", "stack", "note", "name", "face", "mail"}  # costs nothing, so anybody here may try it again
ENDED = ("stopped on the page", "set aside: runs lay these out again")  # a person's choice, no failure


def _why(state: str, error: str | None, run: str | None) -> tuple[str, str]:
    """(what it needs, in words). needs: nothing, time, key, money, person, look (it failed)."""
    e = error or ""
    if state == "running":
        return "nothing", "Being worked on now."
    if state == "dead":
        return "look", "Tried several times without success."
    if run == "paused":
        return "person", "Its run is paused."
    if "key" in e:
        return "key", e[:1].upper() + e[1:] + "."
    if "credits" in e:
        return "money", "The credits of whoever asked for it are used up. A manager can give more."
    if "budget" in e or "limit" in e:
        return "money", "The budget is used up."
    if run in ("line", "look", "asked"):
        return "time", "Its run waits for its turn."
    if "checked once more" in e:
        return "time", "Who may see these photos is looked at once more first. That happens by itself within a minute or two."
    if "first" in e:
        return "time", e[:1].upper() + e[1:] + "."
    return ("time", "It did not work and is tried again by itself.") if e else ("nothing", "Next in line.")


def shown(pipe, admin: bool) -> dict:
    """Counts only, never a photo or a title. The words of an error are for admins: they can name a file."""
    c, names, groups = pipe.conn, pipe.db.user_names(), defaultdict(lambda: {"n": 0, "since": None, "who": set(), "error": None, "again": False})
    for kind, state, error, run, n, since, who, open_ in c.execute(
            "SELECT j.kind, j.state, j.last_error, w.state, count(*), min(j.created_at), array_agg(DISTINCT j.payload->>'owner') FILTER (WHERE j.payload ? 'owner'), COALESCE(w.state IN ('sending','paused'), false) "
            "FROM almanac.job j LEFT JOIN almanac.work w ON w.id = j.work_id WHERE j.state <> 'done' AND NOT (j.state = 'dead' AND j.last_error = ANY(%s)) GROUP BY 1, 2, 3, 4, 8", (list(ENDED),)):
        needs, say = _why(state, error, run)
        g = groups[kind, "failed" if state == "dead" else "running" if state == "running" else "waiting", needs, say]
        g["n"] += n
        g["since"] = min(filter(None, (g["since"], since)))
        g["who"] |= {names[UUID(u)] for u in who or () if u and UUID(u) in names}
        g["error"] = error if admin and state == "dead" else g["error"]
        g["again"] |= state != "running" and (kind in FREE or open_)
    order = {"failed": 0, "waiting": 1, "running": 2}
    backup = c.execute("SELECT about, extract(epoch FROM now() - at)::float FROM almanac.alive WHERE name='backup'").fetchone()
    return {"groups": [{"kind": k, "what": WHAT.get(k, k), "state": s, "needs": needs, "say": say, **g, "who": sorted(g["who"]), "since": g["since"].isoformat()}
                       for (k, s, needs, say), g in sorted(groups.items(), key=lambda x: (order[x[0][1]], x[0]))],
            "backup": backup and {**backup[0], "hours": round(backup[1] / 3600, 1)}}


STEPS = {"detect": "label", "score": "score", "caption": "caption"}  # what is missing on a photo until this is done


def on_trip(pipe, user: UUID, trip: str) -> dict:
    """What the photos of one trip wait for. new: how many Immich has from its days that were not sorted yet: nobody checked them, so they are only counted.
    photos: {photo: [(step, why it cannot go on by itself, or None)]}, of those this person can open."""
    c = pipe.conn
    members, source, first, last = c.execute("SELECT members, source, first_day, GREATEST(last_day, open_until) FROM almanac.trip WHERE id=%s", (trip,)).fetchone()
    there = pipe.db.on_days(list(members), max(first, pipe.settings.date_floor), last) if source != "album" else []
    new = set(there) - {a for a, in c.execute("SELECT asset_id FROM almanac.moment_asset WHERE asset_id = ANY(%s)", (there,))} if there else set()
    out = defaultdict(dict)
    for a, kind, state, error, run in c.execute(
            """SELECT x.asset_id, j.kind, j.state, j.last_error, w.state FROM almanac.job j LEFT JOIN almanac.work w ON w.id = j.work_id JOIN LATERAL (
                 SELECT (j.payload->>'photo')::uuid AS asset_id WHERE j.kind='score'
                 UNION ALL SELECT m.asset_id FROM almanac.moment_asset m WHERE j.kind='detect' AND m.moment_id = j.payload->>'moment' AND m.left_out IS NULL
                 UNION ALL SELECT p.photos[1] FROM almanac.caption p WHERE j.kind='caption' AND p.id = j.payload->>'caption' AND p.kind='photo'
                 -- The words about an occasion go with its best picture, as in publish.scores.
                 UNION ALL (SELECT b.asset_id FROM almanac.caption p JOIN almanac.moment_asset m ON m.moment_id = ANY(p.moments) AND m.left_out IS NULL
                   JOIN almanac.trip_asset b ON b.asset_id = m.asset_id AND b.trip_id=%(t)s AND b.short AND b.chosen IS NOT NULL
                   WHERE j.kind='caption' AND p.id = j.payload->>'caption' AND p.kind='occasion' ORDER BY b.value DESC NULLS LAST, b.asset_id LIMIT 1)) q ON true
               JOIN almanac.trip_asset x ON x.trip_id=%(t)s AND x.asset_id = q.asset_id
               WHERE j.kind = ANY(%(k)s) AND j.state IN ('queued','running')""", {"t": trip, "k": list(STEPS)}):
        needs, say = _why(state, error, run)
        out[a][STEPS[kind]] = say if needs in ("person", "money", "key") else None
    seen = pipe.db.visible_to(user, [*new, *out])
    return {"new": len(new & seen), "every": pipe.settings.look_every, "photos": {str(a): sorted(((k, why) for k, why in steps.items()), key=lambda x: list(STEPS.values()).index(x[0])) for a, steps in out.items() if a in seen}}


def again(pipe, kind: str, state: str) -> int:
    """Try these now. What costs money only as a part of a run that is open: its limit holds. Others are laid out by the next run."""
    if kind not in WHAT or state not in ("failed", "waiting"):
        raise ValueError("unknown kind of work")
    return pipe.conn.execute("UPDATE almanac.job j SET state='queued', run_after=now(), attempts=CASE WHEN state='dead' THEN 0 ELSE attempts END WHERE kind=%s AND state=%s AND (last_error = ANY(%s)) IS NOT TRUE "
                             "AND (kind = ANY(%s) OR EXISTS (SELECT 1 FROM almanac.work w WHERE w.id = j.work_id AND w.state IN ('sending','paused')))",
                             (kind, "dead" if state == "failed" else "queued", list(ENDED), list(FREE))).rowcount
