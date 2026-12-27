"""One person in several libraries. Immich recognises faces for each account alone, and everybody names people in their own way: "Mom" here is a
full name there. Here the average face of each recognised person is compared, on this server, and who is the same gets one name for titles,
captions and the question who was on a trip. Nothing changes in Immich by that; names somebody gives on the page are written there with their own key."""
from __future__ import annotations

from collections import Counter, defaultdict
from pathlib import Path
from uuid import UUID

import httpx
import numpy as np

from almanac import taxonomy
from almanac.jobs import Queue
from almanac.source.api import ImmichAPI
from almanac.source.paths import map_path

SAME = 0.6    # of two average faces. Measured on names people gave: the same person mostly above 0.8, two different ones never above 0.47
FACES = 5     # fewer say too little
AGAIN = 0.8   # as much alike somebody must be to get back the name they had, and clearly more than the next one
CLEAR = 0.1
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


def joined(rows: list[tuple]) -> list[list[int]]:
    """Whom Immich itself holds for one person: accounts that share faces there have the same person in each library."""
    by = defaultdict(list)
    for i, r in enumerate(rows):
        by[r[1]].append(i)
    return [v for v in by.values() if len(v) > 1]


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


def keep(pipe) -> int:
    """A copy of every named face, so that no name is lost when Immich makes its people anew. Whoever has another id since is found again by their
    face, and all that is known here moves to it. Returns how many were found again."""
    c, given = pipe.conn, own_names(pipe)
    held = {(o, p): (n, k, pic) for o, p, n, k, pic in c.execute("SELECT owner_id, person, name, photos, picture IS NOT NULL FROM almanac.known_face WHERE NOT gone")}
    now = {(o, p): (given.get((o, p), n).strip(), k, v, path) for o, p, n, k, v, path in pipe.db.named_looks([p for _, p in given])}
    for (o, p), (n, k, v, path) in now.items():
        if n and (held.get((o, p), ("", 0, False))[0] != n or abs(k - held[o, p][1]) > held[o, p][1] / 10 or not held[o, p][2]):
            file = path and map_path(path, pipe.settings.path_map)
            try:
                picture = Path(file).read_bytes() if file and Path(file).stat().st_size < 200_000 else None
            except OSError:
                picture = None
            c.execute("INSERT INTO almanac.known_face (owner_id, person, name, look, photos, picture) VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT (owner_id, person) DO UPDATE SET name=excluded.name, "
                      "look=excluded.look, photos=excluded.photos, picture=COALESCE(excluded.picture, known_face.picture), gone=false, at=now()", (o, p, n, v, k, picture))
    rows = c.execute("SELECT owner_id, person, name, look FROM almanac.known_face").fetchall()
    there = pipe.db.persons([p for _, p, *_ in rows])
    # Whose name somebody took away in Immich is forgotten here too, unless an address hangs on it. Having no faces is no reason: while Immich
    # makes its people anew, nobody has any.
    bare = [k for k, n in there.items() if not n.strip() and k not in given]
    c.execute("DELETE FROM almanac.known_face k USING unnest(%s::uuid[], %s::uuid[]) AS x(o, p) WHERE k.owner_id=x.o AND k.person=x.p AND NOT EXISTS (SELECT 1 FROM almanac.contact t WHERE t.person=k.person AND t.person_owner=k.owner_id)",
              ([o for o, _ in bare], [p for _, p in bare]))
    lost = [r for r in rows if (r[0], r[1]) not in there]
    if not lost:
        return 0
    found, by = 0, defaultdict(list)
    for o, p, n, k, v in pipe.db.average_faces(FACES):
        by[o].append((p, given.get((o, p), n).strip(), np.array(v, np.float32)))
    for o, some in by.items():
        mine = [r for r in lost if r[0] == o]
        if not mine:
            continue
        unit = lambda m: m / np.maximum(np.linalg.norm(m, axis=1, keepdims=True), 1e-9)
        like = unit(np.array([r[3] for r in mine], np.float32)) @ unit(np.array([x[2] for x in some])).T
        for i, (_, old, name, _) in enumerate(mine):
            best = int(like[i].argmax())
            new, called_, _ = some[best]
            # The pieces of one person are alike too: only somebody else who wants the same face is a doubt.
            rival = max((like[j, best] for j in range(len(mine)) if j != i and mine[j][2] != name), default=0)
            if like[i, best] < AGAIN or like[i, best] - rival < CLEAR or called_ and _first(called_) != _first(name):
                continue
            _move(c, o, old, new, name, bool(called_))
            some[best] = (new, name, some[best][2])
            found += 1
    c.execute("UPDATE almanac.known_face SET gone=true WHERE person = ANY(%s) AND NOT gone", ([p for o, p, *_ in lost],))
    return found


def _move(c, owner: UUID, old: UUID, new: UUID, name: str, named: bool) -> None:
    """Everything known here about a face goes with it to the id it has now."""
    with c.transaction():
        c.execute("DELETE FROM almanac.known_face WHERE owner_id=%s AND person=%s", (owner, new))
        c.execute("UPDATE almanac.known_face SET person=%s, gone=false, at=now() WHERE owner_id=%s AND person=%s", (new, owner, old))
        c.execute("DELETE FROM almanac.person_name WHERE owner_id=%s AND person=%s", (owner, old))
        if not named:  # counts here at once; into Immich only when somebody asks for it
            c.execute("INSERT INTO almanac.person_name (owner_id, person, name, state) VALUES (%s,%s,%s,'here') ON CONFLICT DO NOTHING", (owner, new, name))
        c.execute("UPDATE almanac.contact SET person=%s WHERE person_owner=%s AND person=%s", (new, owner, old))
        for a, b, by in c.execute("DELETE FROM almanac.not_same WHERE a=%s OR b=%s RETURNING a, b, said_by", (old, old)).fetchall():
            if (other := b if a == old else a) != new:
                c.execute("INSERT INTO almanac.not_same (a, b, said_by) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING", (*sorted((new, other)), by))


def kept(pipe, user: UUID, all_: bool) -> dict:
    """How many names are kept, are gone from Immich, and could be written back: in one library, or in all for an admin."""
    who = None if all_ else user
    n, gone = pipe.conn.execute("SELECT count(*), count(*) FILTER (WHERE gone) FROM almanac.known_face WHERE %s::uuid IS NULL OR owner_id=%s", (who, who)).fetchone()
    return {"kept": n, "gone": gone, "back": len(_unwritten(pipe, who))}


def _unwritten(pipe, who: UUID | None) -> list[tuple[UUID, UUID]]:
    """Names that came back by the face and are not in Immich yet."""
    rows = pipe.conn.execute("SELECT n.owner_id, n.person FROM almanac.person_name n JOIN almanac.known_face k ON k.owner_id=n.owner_id AND k.person=n.person WHERE n.state='here' AND (%s::uuid IS NULL OR n.owner_id=%s)", (who, who)).fetchall()
    named = pipe.db.person_names([p for _, p in rows])
    return [r for r in rows if r not in named]


def write_back(pipe, user: UUID, all_: bool) -> int:
    """Ask the worker to write these names into Immich, each with the key of whose library it is."""
    todo = _unwritten(pipe, None if all_ else user)
    for o, p in todo:
        with pipe.conn.transaction():
            pipe.conn.execute("UPDATE almanac.person_name SET state='asked', at=now() WHERE owner_id=%s AND person=%s", (o, p))
            Queue(pipe.conn).enqueue("name", f"{o}:{p}", {"owner": str(o), "person": str(p)}, again=True)
    return len(todo)


def refresh(pipe) -> int:
    """Work out again who is who. Free; a few seconds for a large server."""
    keep(pipe)
    given, users = own_names(pipe), pipe.db.user_names()
    rows = [(o, p, given.get((o, p), n), k, v) for o, p, n, k, v in pipe.db.average_faces(FACES)]
    seen = Counter(_first(n) for n in users.values())
    accounts = {_first(n): (u, n.strip()) for u, n in users.items() if n.strip() and seen[_first(n)] == 1}
    apart = {frozenset(x) for x in pipe.conn.execute("SELECT a, b FROM almanac.not_same")}
    out = {k: (k[1], n) for k, n in given.items()}
    for some in joined(rows) + (groups(rows, apart) if pipe.settings.same_people else []):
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
