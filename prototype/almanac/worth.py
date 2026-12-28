"""What a photo is worth to one person, apart from how good it is: who is on it, what day it was, what was going on.

A layer over the quality score, which it never changes. Made from what is known here already; free, and nothing leaves the server.
Reasons and points: contracts/worth.toml."""
from __future__ import annotations

import tomllib
from collections import defaultdict
from pathlib import Path
from uuid import UUID

from almanac import detect, profile
from almanac.moments.chapters import MATTERS

RULES = tomllib.loads((Path(__file__).resolve().parents[2] / "contracts/worth.toml").read_text())
SEVERAL = 3
CELEBRATIONS = ("celebration/", "holiday/")


def reasons(pipe, user: UUID, ids: list[UUID]) -> dict[UUID, list[str]]:
    """{photo: the reasons that hold}. Who somebody is, names and labels count only in this person's own photos: about those of others
    they would tell more than Immich shows them."""
    conn, me = pipe.conn, profile.load(pipe.conn, user)
    out = defaultdict(set)
    rows = conn.execute("SELECT a.asset_id, m.id, m.owner_id, m.starts_at, m.context FROM almanac.moment_asset a JOIN almanac.moment m ON m.id = a.moment_id "
                        "WHERE a.asset_id = ANY(%s) AND a.left_out IS NULL AND NOT a.print", (ids,)).fetchall()
    on, born, celebrated = defaultdict(dict), defaultdict(set), {}
    if any(r[2] == user for r in rows):
        for a, who, name in pipe.db.named_faces(user, pipe.settings.date_floor):
            on[a][who] = name.strip()
        for name, day in pipe.db.birthdays({user}):
            born[name.strip()].add((day.month, day.day))
    answers = detect.current_all(conn, {r[1] for r in rows if r[2] == user})
    kin, closest = _kin(pipe, me, {w: n for v in on.values() for w, n in v.items()})
    for a, moment, owner, at, context in rows:
        if any(d["likely"] for d in context.get("days", [])):
            out[a].add("day")
        if owner != user:
            continue
        people, home = on[str(a)], profile.lived_with(me, f"{at:%Y-%m}")
        away = set(people) - home
        if set(people) & closest:
            out[a].add("closest")
        if away & kin:
            out[a].add("family")
        if away - kin - {str(user)}:
            out[a].add("friends")
        if len(people) >= SEVERAL:
            out[a].add("together")
        if any((at.month, at.day) in born[n] for n in people.values()):
            out[a].add("birthday")
        if moment not in celebrated:
            seen = detect.labels(answers.get(moment, {})).get("activity", {}).get("yes", [])
            celebrated[moment] = any(k.startswith(CELEBRATIONS) for k in seen)
        if celebrated[moment]:
            out[a].add("celebration")
    left = [r[0] for r in rows]
    for a, in conn.execute("SELECT DISTINCT a.asset_id FROM almanac.trip_asset a JOIN almanac.trip t ON t.id = a.trip_id WHERE a.asset_id = ANY(%s) AND %s = ANY(t.members) "
                           "AND t.kind IN ('journey','chapter','trip') AND t.status <> 'refused'", (left, user)):
        out[a].add("trip")
    for a, in conn.execute("SELECT DISTINCT a.asset_id FROM almanac.moment_asset a JOIN almanac.caption c ON a.moment_id = ANY(c.moments) JOIN almanac.trip t ON t.id = c.trip_id "
                           "WHERE a.asset_id = ANY(%s) AND %s = ANY(t.members) AND c.weight >= %s", (left, user, MATTERS)):
        out[a].add("highlight")
    return {a: [k for k in RULES["reasons"] if k in v] for a, v in out.items()}


def _kin(pipe, me, named: dict[str, str]) -> tuple[set[str], set[str]]:
    """The recognised people who are this person's relatives, and those closest to them. A relative with an account here is marked by that account, not by a face:
    then it is whoever this person named with the same first name."""
    first = lambda n: (n.casefold().split() or [""])[0]
    accounts = {first(n): profile.close(me, str(i)) for i, n in pipe.db.user_names().items() if str(i) in me.relations and first(n)}
    near = {w: profile.close(me, w) for w in me.relations} | {w: accounts[first(n)] for w, n in named.items() if first(n) in accounts}
    return {w for w, n in near.items() if n}, {w for w, n in near.items() if n == 2}


def adjusted(why, said: dict | None) -> list[str]:
    """The reasons that hold when a person has taken some away or added some: {reason: whether it holds}."""
    said = said or {}
    return [k for k in RULES["reasons"] if said.get(k, k in why)]


def points(why=(), feeling: float | None = None) -> int:
    """feeling: what the photo expresses, 0 to 10, if somebody said."""
    felt = next((n for least, n in RULES["feeling"] if feeling is not None and feeling >= least), 0)
    return min(len(RULES["lift"]) - 1, felt + sum(RULES["reasons"][k]["points"] for k in why))


def crowd(kind: str, faces: int = 0) -> bool:
    """Whether everybody posed for it, or is on it: such a picture is taken for the people."""
    return kind == "group" or faces >= SEVERAL and kind != "record"


def priceless(quality: float, why=(), feeling: float | None = None) -> bool:
    x = RULES["priceless"]
    return quality >= x["from"] and ((feeling or 0) >= x["feeling"] or sum(RULES["reasons"][k]["points"] for k in why) >= x["points"])


def album_score(quality: float, why=(), feeling: float | None = None) -> float:
    """The two steps together: how good it is, and what it means."""
    if priceless(quality, why, feeling):
        return max(RULES["album"], min(10, quality + RULES["lift"][-1]))
    return quality if quality < RULES["from"] else min(10, quality + RULES["lift"][points(why, feeling)])


def good_for(score: float, why=(), feeling: float | None = None) -> str:
    """"best", "album", "keep" or "out", as in contracts/quality.toml."""
    if score >= 8:
        return "best"
    if album_score(score, why, feeling) >= RULES["album"]:
        return "album"
    return "keep" if score >= 3 else "out"
