"""One person in several libraries. Immich recognises faces for each account alone, and everybody names people in their own way: "Mom" here is a
full name there. Here the average face of each recognised person is compared, on this server, and who is the same gets one name for titles,
captions and the question who was on a trip. Nothing changes in Immich by that; names somebody gives on the page are written there with their own key."""
from __future__ import annotations

from collections import Counter, defaultdict
from uuid import UUID

import httpx
import numpy as np

from almanac import taxonomy
from almanac.jobs import Queue
from almanac.source.api import ImmichAPI

SAME = 0.6    # of two average faces. Measured on names people gave: the same person mostly above 0.8, two different ones never above 0.47
FACES = 5     # fewer say too little
# How a family calls somebody. It is a name only for those who use it.
CALLED = {"mom", "mum", "momma", "mama", "mommy", "mother", "dad", "daddy", "papa", "father", "grandma", "grandpa", "granny", "nana", "nani", "dada", "dadi", "oma", "opa", "aunt", "auntie", "aunty", "uncle",
          "bua", "masi", "mausi", "chacha", "chachi", "mama", "mami", "baby", "me", "wife", "husband", "bro", "sis", "brother", "sister", "cousin"}


def _first(name: str) -> str:
    return (name.casefold().split() or [""])[0]


def own_names(pipe) -> dict[tuple[UUID, UUID], str]:
    """Names given here, unless that person was changed in Immich since."""
    later = pipe.db.persons_changed()
    return {(o, p): n for o, p, n, at in pipe.conn.execute("SELECT owner_id, person, name, at FROM almanac.person_name") if not (later.get((o, p)) and later[o, p] > at)}


def groups(rows: list[tuple], apart: set[frozenset]) -> list[list[int]]:
    """rows: (owner, person, name, faces, average face). The most alike first; never two people whom one library calls by different names."""
    if not rows:
        return []
    v = np.array([r[4] for r in rows], np.float32)
    v /= np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9)
    like, owner = v @ v.T, np.array([str(r[0]) for r in rows])
    np.fill_diagonal(like, -1)
    pairs = set()
    for o in sorted(set(owner)):  # of each other library only the one most alike, and only if that is mutual
        mine = np.flatnonzero(owner == o)
        best = mine[like[:, mine].argmax(1)]
        for i, j in enumerate(best):
            back = np.flatnonzero(owner == owner[i])
            if like[i, j] >= SAME and i != j and back[like[j, back].argmax()] == i:
                pairs.add((min(i, int(j)), max(i, int(j))))
    of, inside = list(range(len(rows))), {i: [i] for i in range(len(rows))}
    for i, j in sorted(pairs, key=lambda p: (-like[p], p)):
        a, b = of[i], of[j]
        if a == b or any(frozenset((rows[x][1], rows[y][1])) in apart for x in inside[a] for y in inside[b]):
            continue
        names = defaultdict(set)
        for x in inside[a] + inside[b]:
            if rows[x][2].strip():
                names[rows[x][0]].add(_first(rows[x][2]))
        if any(len(n) > 1 for n in names.values()):
            continue
        for x in inside[b]:
            of[x] = a
        inside[a] += inside.pop(b)
    return [sorted(v) for _, v in sorted(inside.items())]


def called(rows: list[tuple], accounts: dict[str, tuple[UUID, str]]) -> tuple[UUID | None, str]:
    """(their account here or None, the one name for all): the account's, else the name most libraries use, before what a family calls somebody."""
    names = [(r[2].strip(), r[3]) for r in rows if r[2].strip()]
    here = {accounts[_first(n)] for n, _ in names if _first(n) in accounts}
    if len(here) == 1:
        return next(iter(here))
    if not names:
        return None, ""
    used, faces = Counter(n for n, _ in names), Counter()
    for n, k in names:
        faces[n] += k
    return None, min(used, key=lambda n: (any(w in CALLED for w in n.casefold().split()), -used[n], len(n.split()) < 2, -faces[n], n))


def refresh(pipe) -> int:
    """Work out again who is who. Free; a few seconds for a large server."""
    given, users = own_names(pipe), pipe.db.user_names()
    rows = [(o, p, given.get((o, p), n), k, v) for o, p, n, k, v in pipe.db.average_faces(FACES)]
    seen = Counter(_first(n) for n in users.values())
    accounts = {_first(n): (u, n.strip()) for u, n in users.items() if n.strip() and seen[_first(n)] == 1}
    apart = {frozenset(x) for x in pipe.conn.execute("SELECT a, b FROM almanac.not_same")}
    out = {k: (k[1], n) for k, n in given.items()}
    for some in groups(rows, apart) if pipe.settings.same_people else ():
        them = [rows[i] for i in some]
        who, name = called(them, accounts)
        if name:
            for o, p, *_ in them:
                out[o, p] = (who or min(r[1] for r in them), name)
    with pipe.conn.transaction(), pipe.conn.cursor() as cur:
        cur.execute("DELETE FROM almanac.face_name")
        cur.executemany("INSERT INTO almanac.face_name (owner_id, person, who, name) VALUES (%s,%s,%s,%s)", [(o, p, w, n) for (o, p), (w, n) in out.items()])
    return len(out)


def names(conn, owner: UUID | None = None) -> dict[UUID, str]:
    """{person: the name that counts}: for ImmichDB, which cannot read our tables."""
    return dict(conn.execute("SELECT person, name FROM almanac.face_name WHERE %s::uuid IS NULL OR owner_id=%s", (owner, owner)).fetchall())


def shown(pipe, user: UUID, most: int = 60) -> dict:
    """The people in this person's own photos, as they call them, and what others call the same person."""
    given, users = own_names(pipe), pipe.db.user_names()
    who = {(o, p): (w, n) for o, p, w, n in pipe.conn.execute("SELECT owner_id, person, who, name FROM almanac.face_name")}
    same = defaultdict(list)
    if pipe.settings.same_people:
        theirs = pipe.db.person_names([p for (o, p) in who if o != user])
        for (o, p), (w, _) in who.items():
            if o != user and (n := given.get((o, p), theirs.get((o, p), ""))).strip():
                same[w].append({"user": str(o), "person": str(p), "name": n})
    out = []
    first, state = pipe.db.first_seen(user), dict(pipe.conn.execute("SELECT person::text, state FROM almanac.person_name WHERE owner_id=%s", (user,)).fetchall())
    for p, name, n, _ in pipe.db.people(user, own=True):
        w, all_ = who.get((user, UUID(p)), (None, ""))
        out.append({"person": p, "name": given.get((user, UUID(p)), name).strip(), "called": all_, "account": str(w) if w in users else None, "photos": n, "state": state.get(p), "first": first.get(p), "others": sorted(same.get(w, []), key=lambda x: x["user"])})
    return {"named": [x for x in out if x["name"]], "unnamed": [x for x in out if not x["name"] and x["photos"] >= FACES][:most], "same": pipe.settings.same_people}


def name(pipe, user: UUID, person: UUID, text: str) -> None:
    text = taxonomy.tidy(text)[:60]
    if not text or not pipe.db.face_picture(user, person):
        raise ValueError("a name for somebody in your own photos")
    with pipe.conn.transaction():
        pipe.conn.execute("INSERT INTO almanac.person_name (owner_id, person, name, state) VALUES (%s,%s,%s,'asked') ON CONFLICT (owner_id, person) DO UPDATE SET name=excluded.name, state='asked', at=now()", (user, person, text))
        Queue(pipe.conn).enqueue("name", f"{user}:{person}", {"owner": str(user), "person": str(person)}, again=True)
    refresh(pipe)


def not_same(pipe, user: UUID, person: UUID, other: UUID) -> None:
    if person == other or not pipe.db.face_picture(user, person):
        raise ValueError("somebody in your own photos")
    pipe.conn.execute("INSERT INTO almanac.not_same (a, b, said_by) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING", (*sorted((person, other)), user))
    refresh(pipe)


# --- the worker's part -------------------------------------------------------------------------------------------

def do(conn, settings, key: str | None, owner: UUID, person: UUID) -> None:
    """Write the name into Immich. Without a key that may, it goes on counting here."""
    row = conn.execute("SELECT name, at FROM almanac.person_name WHERE owner_id=%s AND person=%s AND state='asked'", (owner, person)).fetchone()
    if not row:
        return
    state = "here"
    if key is not None:
        api = ImmichAPI(settings.immich_url, key)
        if UUID(api.me()) != owner:
            raise PermissionError("this key belongs to somebody else")
        try:
            api.name_person(str(person), row[0])
            state = "made"
        except httpx.HTTPStatusError as e:
            if e.response.status_code not in (400, 403, 404):  # may not, or Immich does not know this person any more
                raise
    conn.execute("UPDATE almanac.person_name SET state=%s WHERE owner_id=%s AND person=%s AND at=%s", (state, owner, person, row[1]))
