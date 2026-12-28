"""A person's own knowledge graph: occasions linked to towns, people, dishes, customs, festivals and activities. Built only if they
ask for it on the setup page, kept, and brought up to date with every run: only new and changed occasions are written.

It stays on this server. Homes are left out, as are photos held back and everybody on an old print."""
from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from uuid import UUID

from almanac import detect, profile, taxonomy

RULES = 1          # raise it when links are made in another way: everything is then made again
VISIT = 3          # days: photos of one town further apart than this are two visits


def _facts(pipe, owner: UUID) -> dict[str, list]:
    """{occasion: [[kind, key, name, what it is, country, sure, photos], ...]}"""
    conn, places = pipe.conn, pipe.region
    shown = defaultdict(list)
    for m, a, printed in conn.execute("SELECT a.moment_id, a.asset_id::text, a.print FROM almanac.moment_asset a JOIN almanac.moment m ON m.id = a.moment_id "
                                      "WHERE m.owner_id=%s AND a.left_out IS NULL", (owner,)):
        shown[m].append((a, printed))
    named = defaultdict(set)
    for a, who, name in pipe.db.named_faces(owner, pipe.settings.date_floor):
        named[a].add((who, name.strip()))
    own, _, _ = pipe.own([owner])
    told, out, said = taxonomy.names(own), {}, detect.current_all(conn, shown)
    for m, at, context, labelled in conn.execute("SELECT m.id, m.starts_at, m.context, m.upload='allowed' AND EXISTS (SELECT 1 FROM almanac.answer a WHERE a.moment_id = m.id) "
                                                 "FROM almanac.moment m WHERE m.owner_id=%s", (owner,)).fetchall():
        if not shown[m]:
            continue
        links = []
        people = Counter(p for a, printed in shown[m] if not printed for p in named[a])
        links += [["person", who, name, None, None, True, n] for (who, name), n in people.items()]
        towns = [t for t in context.get("towns", []) if ", " in t] if context.get("spot") else []  # no spot: at home, or unknown
        links += [["town", t, t.rsplit(", ", 1)[0], None, t.rsplit(", ", 1)[1], True, None] for t in towns]
        country = towns[0].rsplit(", ", 1)[1] if towns else None
        if country and places:
            links += [["festival", f, f, None, country, True, None] for f in places.festivals(country, at.date()) if not f.endswith((" before", " later"))]
        if labelled:
            answers = said.get(m, {})
            for k in detect.labels(answers).get("activity", {}).get("yes", []):
                if k != "other/other" and k in told:
                    links.append(["activity", k, told[k].split(":")[0], None, None, True, None])
            if country and places:
                votes = Counter((kind, n, what) for t in detect.seen(answers) for kind, n, what in places.named(country, [t]))
                links += [[kind, n, n, what, country, votes[kind, n, what] > 1, None] for kind, n, what in votes]
        out[m] = sorted(links, key=lambda x: (x[0], x[1]))
    return out


def update(pipe, owner: UUID) -> dict | None:
    """Bring one person's graph up to date. None: they did not ask for one."""
    conn = pipe.conn
    if not profile.load(conn, owner).graph:
        return None
    facts = _facts(pipe, owner)
    stamp = {m: hashlib.md5(json.dumps([RULES, x], ensure_ascii=False).encode()).hexdigest() for m, x in facts.items()}
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"almanac graph {owner}",))
        old = dict(conn.execute("SELECT g.moment_id, g.stamp FROM almanac.graph_moment g JOIN almanac.moment m ON m.id = g.moment_id WHERE m.owner_id=%s", (owner,)).fetchall())
        todo = [m for m in facts if old.get(m) != stamp[m]]
        conn.execute("DELETE FROM almanac.graph_moment WHERE moment_id = ANY(%s)", ([*todo, *(old.keys() - facts.keys())],))
        nodes = {}
        for m in todo:
            for kind, key, name, what, country, *_ in facts[m]:
                if country:
                    nodes["country", country] = (country, None, None)
                nodes[kind, key] = (name, what, country)
        ids: dict = {}
        for (kind, key), (name, what, country) in sorted(nodes.items(), key=lambda x: x[0][0] != "country"):  # countries first
            ids[kind, key] = conn.execute("INSERT INTO almanac.node (owner_id, kind, key, name, about, part_of) VALUES (%s,%s,%s,%s,%s,%s) "
                                          "ON CONFLICT (owner_id, kind, key) DO UPDATE SET name=excluded.name, about=excluded.about, part_of=excluded.part_of RETURNING id",
                                          (owner, kind, key, name, what, ids.get(("country", country)))).fetchone()[0]
        with conn.cursor() as cur:
            cur.executemany("INSERT INTO almanac.graph_moment (moment_id, stamp) VALUES (%s,%s)", [(m, stamp[m]) for m in todo])
            cur.executemany("INSERT INTO almanac.edge (moment_id, node_id, sure, photos) VALUES (%s,%s,%s,%s)",
                            [(m, ids[x[0], x[1]], x[5], x[6]) for m in todo for x in facts[m]])
        # What nothing speaks of any more, such as a person whose name was taken away, is forgotten.
        conn.execute("DELETE FROM almanac.node n WHERE owner_id=%s AND NOT EXISTS (SELECT 1 FROM almanac.edge e WHERE e.node_id = n.id) "
                     "AND NOT EXISTS (SELECT 1 FROM almanac.node x WHERE x.part_of = n.id)", (owner,))
    return {"occasions": len(facts), "written": len(todo), "gone": len(old.keys() - facts.keys())}


def forget(conn, owner: UUID) -> None:
    conn.execute("DELETE FROM almanac.graph_moment g USING almanac.moment m WHERE m.id = g.moment_id AND m.owner_id=%s", (owner,))
    conn.execute("DELETE FROM almanac.node WHERE owner_id=%s", (owner,))


def summary(conn, owner: UUID) -> dict:
    counts = dict(conn.execute("SELECT kind, count(*) FROM almanac.node WHERE owner_id=%s GROUP BY 1", (owner,)).fetchall())
    n, at = conn.execute("SELECT count(*), max(g.made_at) FROM almanac.graph_moment g JOIN almanac.moment m ON m.id = g.moment_id WHERE m.owner_id=%s", (owner,)).fetchone()
    return {"on": profile.load(conn, owner).graph, "occasions": n, "changed": at.date().isoformat() if at else None, "nodes": counts}


def visits(pipe, owners, members, before, towns) -> dict[str, tuple[int, str, dict[str, str], set[UUID]]]:
    """{town: (earlier visits, month of the last one, {occasion: sheet} this was counted from, whose photos those are)}. Writers
    are told this, so the rules are those for the occasions of the trip itself: allowed to be sent, nothing medical, every photo open to
    all members, and its owner agrees. The text then stands and falls with them."""
    conn, owners = pipe.conn, [o for o in owners if profile.load(pipe.conn, o).graph]
    rows = conn.execute("SELECT n.key, m.id, m.starts_at::date, m.sheet_sha, m.owner_id FROM almanac.node n JOIN almanac.edge e ON e.node_id = n.id JOIN almanac.moment m ON m.id = e.moment_id "
                        "WHERE n.owner_id = ANY(%s) AND m.owner_id = n.owner_id AND n.kind='town' AND n.key = ANY(%s) AND m.starts_at < %s AND m.upload='allowed' AND m.allowed_sha = m.sheet_sha "
                        "ORDER BY 3, 2", (owners, list(towns), before)).fetchall() if owners else []
    untold, photos = detect.untold(conn, {r[1] for r in rows}), defaultdict(set)
    for m, a in conn.execute("SELECT moment_id, asset_id FROM almanac.moment_asset WHERE left_out IS NULL AND moment_id = ANY(%s)", ([r[1] for r in rows],)):
        photos[m].add(a)
    every = sorted({a for v in photos.values() for a in v})
    open_to = [pipe.db.visible_to(u, every) for u in members] if every else []
    days, rests_on, whose = defaultdict(list), defaultdict(dict), defaultdict(set)
    for town, m, day, sha, owner in rows:
        if m not in untold and photos[m] and all(photos[m] <= x for x in open_to) and (before.date() - day).days > VISIT:
            days[town].append(day)
            rests_on[town][m] = sha
            whose[town].add(owner)
    return {t: (1 + sum((b - a).days > VISIT for a, b in zip(d, d[1:])), f"{d[-1]:%B %Y}", rests_on[t], whose[t]) for t, d in days.items()}
