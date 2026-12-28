"""One person in several libraries. Immich recognises faces for each account alone, and everybody names people in their own way: "Mom" here is a
full name there. Here the average face of each recognised person is compared, on this server, and who is the same gets one name for titles,
captions and the question who was on a trip. Nothing changes in Immich by that; names somebody gives on the page are written there with their own key."""
from __future__ import annotations

import time
from collections import Counter, defaultdict
from pathlib import Path
from uuid import UUID

import httpx
import numpy as np

from almanac import profile, tagged, taxonomy
from almanac.jobs import Queue
from almanac.source.api import ImmichAPI
from almanac.source.paths import map_path

SAME = 0.7    # of two average faces. Measured on names people gave: the same person mostly above 0.8, two different ones never above 0.47
MIDDLE = 0.65  # and of the middles of two groups that become one
FAR = 0.45    # nobody in a group may be less alike than this to anybody joining it
NAMED_ALIKE = 0.5  # enough for two faces to which one person gave the same name
MAYBE = 0.45  # worth asking a person
ASK = 0.5     # and worth asking without being asked. Two people named differently in one library stayed below 0.47
FACES = 5     # fewer say too little
AGAIN = 0.8   # as much alike somebody must be to get back the name they had, and clearly more than the next one
CLEAR = 0.1
RECENT = 600  # seconds the page may work with the same average faces
# How a family calls somebody. It is a name only for those who use it.
CALLED = {"mom", "mum", "momma", "mama", "mommy", "mother", "dad", "daddy", "papa", "father", "grandma", "grandpa", "granny", "nana", "nani", "dada", "dadi", "oma", "opa", "aunt", "auntie", "aunty", "uncle",
          "bua", "masi", "mausi", "chacha", "chachi", "mama", "mami", "baby", "me", "wife", "husband", "bro", "sis", "brother", "sister", "cousin"}


def _first(name: str) -> str:
    return (name.casefold().split() or [""])[0]


def own_names(pipe, all_: bool = False) -> dict[tuple[UUID, UUID], str]:
    """Names given here, unless that person was changed in Immich since. Only what the owner of the library said; all_: also what others call a
    face there. Those are for showing, never for who was on a trip or who gets an album."""
    return pipe.db.kept(("given", all_), lambda: _own_names(pipe, all_))


def own_faces(pipe, owner: UUID, since) -> list[tuple[str, str, str]]:
    """(photo, person, name) in this library, by the names its owner gave."""
    return pipe.db.kept(("own faces", owner, since), lambda: pipe.db.named_faces(owner, since, {p: n for (x, p), n in own_names(pipe).items() if x == owner}))


def _own_names(pipe, all_: bool) -> dict[tuple[UUID, UUID], str]:
    later = pipe.db.persons_changed()
    return {(o, p): n for o, p, n, at in pipe.conn.execute("SELECT owner_id, person, name, at FROM almanac.person_name WHERE said_by IS NULL OR %s", (all_,)) if not (later.get((o, p)) and later[o, p] > at)}


def groups(rows: list[tuple], apart: set[frozenset], linked: list[tuple] = ()) -> list[list[int]]:
    """rows: (owner, person, name, faces, average face). Which of them are one person, over all libraries and within each, as Immich often holds
    somebody for several people. The most alike first, and each time the middle of both groups has to be alike and nobody in them far off, so that
    no chain of small likenesses ends at somebody else. Never two people whom one library calls by different names. linked: pairs of (owner, person)
    that somebody said are one; they need no likeness."""
    if not rows:
        return []
    v = np.array([r[4] for r in rows], np.float32)
    v /= np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9)
    like, at = v @ v.T, {(r[0], r[1]): i for i, r in enumerate(rows)}
    of, inside, middle = list(range(len(rows))), {i: [i] for i in range(len(rows))}, {i: v[i] * min(rows[i][3], 100) for i in range(len(rows))}
    unit = lambda m: m / max(float(np.linalg.norm(m)), 1e-9)

    def join(a, b):
        for x in inside[b]:
            of[x] = a
        inside[a] += inside.pop(b)
        middle[a] = middle[a] + middle.pop(b)

    def may(a, b):
        if any(frozenset((rows[x][1], rows[y][1])) in apart for x in inside[a] for y in inside[b]):
            return False
        names = defaultdict(set)
        for x in inside[a] + inside[b]:
            if rows[x][2].strip():
                names[rows[x][0]].add(_first(rows[x][2]))
        return all(len(n) < 2 for n in names.values())

    called_ = defaultdict(list)
    for i, r in enumerate(rows):
        if r[2].strip():
            called_[r[0], r[2].strip().casefold()].append(i)
    for some in called_.values():  # named alike by the same person
        for n, i in enumerate(some):
            for j in some[n + 1:]:
                if of[i] != of[j] and like[i, j] >= NAMED_ALIKE and may(of[i], of[j]):
                    join(of[i], of[j])
    pairs = np.argwhere(np.triu(like, 1) >= SAME)
    for i, j in sorted(map(tuple, pairs), key=lambda p: (-like[p], p)):
        a, b = of[i], of[j]
        if a != b and unit(middle[a]) @ unit(middle[b]) >= MIDDLE and like[np.ix_(inside[a], inside[b])].min() >= FAR and may(a, b):
            join(a, b)
    for one, two in linked:  # last, as it says nothing about how they look, and it stands above names and an earlier "not the same"
        if one in at and two in at and of[at[one]] != of[at[two]]:
            join(of[at[one]], of[at[two]])
    return sorted(sorted(v) for v in inside.values())


def joined(rows: list[tuple]) -> list[list[int]]:
    """Whom Immich itself holds for one person: accounts that share faces there have the same person in each library."""
    by = defaultdict(list)
    for i, r in enumerate(rows):
        by[r[1]].append(i)
    return [v for v in by.values() if len(v) > 1]


def called(rows: list[tuple], accounts: dict[str, tuple[UUID, str]], twice: set[tuple] = frozenset()) -> tuple[UUID | None, str]:
    """(their account here or None, the one name for all): the account's, else the name most libraries use, before what a family calls somebody.
    twice: (owner, name) given to two people who are not one. If somebody else has another name for this one, that is it."""
    names = [(r[2].strip(), r[3]) for r in rows if r[2].strip()]
    sure = [(r[2].strip(), r[3]) for r in rows if r[2].strip() and (r[0], r[2].strip().casefold()) not in twice]
    if sure and {_first(n) for n, _ in sure}.isdisjoint(_first(n) for n, _ in set(names) - set(sure)):
        names = sure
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
    c, given = pipe.conn, own_names(pipe, all_=True)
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
        by = c.execute("DELETE FROM almanac.person_name WHERE owner_id=%s AND person=%s RETURNING said_by", (owner, old)).fetchone()
        if not named:  # counts here at once; into Immich only when somebody asks for it
            c.execute("INSERT INTO almanac.person_name (owner_id, person, name, state, said_by) VALUES (%s,%s,%s,'here',%s) ON CONFLICT DO NOTHING", (owner, new, name, by and by[0]))
        c.execute("UPDATE almanac.contact SET person=%s WHERE person_owner=%s AND person=%s", (new, owner, old))
        for ao, a, bo, b, by, wait in c.execute("DELETE FROM almanac.same_face WHERE (a_owner, a) = (%(o)s, %(p)s) OR (b_owner, b) = (%(o)s, %(p)s) RETURNING a_owner, a, b_owner, b, said_by, waiting", {"o": owner, "p": old}).fetchall():
            _say_same(c, (owner, new), (bo, b) if (ao, a) == (owner, old) else (ao, a), by, wait)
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
    rows = pipe.conn.execute("SELECT n.owner_id, n.person FROM almanac.person_name n JOIN almanac.known_face k ON k.owner_id=n.owner_id AND k.person=n.person WHERE n.state='here' AND n.said_by IS NULL AND (%s::uuid IS NULL OR n.owner_id=%s)", (who, who)).fetchall()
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


def averages(pipe) -> list[tuple]:
    """How everybody looks on average. On the page a few minutes old at most, as somebody there joins one face after the other; the names are those of now."""
    at, rows = getattr(pipe, "looks", (0.0, None))
    if rows is None or not pipe.look_again or time.monotonic() - at > RECENT:
        rows = pipe.db.average_faces(FACES)
        pipe.looks = time.monotonic(), rows
        return rows
    names = pipe.db.persons([r[1] for r in rows])
    return [(o, p, names[o, p], k, v) for o, p, _, k, v in rows if (o, p) in names]


def refresh(pipe) -> int:
    """Work out again who is who. Free; a few seconds for a large server, and less on the page, which leaves the copy to the runner."""
    if not pipe.look_again:
        keep(pipe)
    if free := [o for o, in pipe.conn.execute("SELECT DISTINCT unnest(waiting) FROM almanac.same_face").fetchall() if joins_freely(pipe, o)]:  # who need not be asked any more
        pipe.conn.execute("UPDATE almanac.same_face SET waiting = ARRAY(SELECT unnest(waiting) EXCEPT SELECT unnest(%(f)s::uuid[])) WHERE waiting && %(f)s::uuid[]", {"f": free})
    given, users = own_names(pipe, all_=True), pipe.db.user_names()
    linked = [((ao, a), (bo, b)) for ao, a, bo, b in pipe.conn.execute("SELECT a_owner, a, b_owner, b FROM almanac.same_face WHERE waiting = '{}'")]
    rows = [(o, p, given.get((o, p), n), k, v) for o, p, n, k, v in averages(pipe)]
    alone, since = tagged.looks(pipe)
    linked += since
    there, said = {(r[0], r[1]) for r in rows}, {*given, *(x for two in linked for x in two)}  # what somebody said counts for a face in few photos too
    rows += [(o, p, given.get((o, p), n), k, v) for o, p, n, k, v, _ in pipe.db.named_looks([p for _, p in said - there], others=False) if (o, p) in said - there]
    rows += alone
    seen = Counter(_first(n) for n in users.values())
    accounts = {_first(n): (u, n.strip()) for u, n in users.items() if n.strip() and seen[_first(n)] == 1}
    apart = {frozenset(x) for x in pipe.conn.execute("SELECT a, b FROM almanac.not_same")}
    out = {k: (k[1], n) for k, n in given.items()} | {(o, p): (p, n) for o, p, n, *_ in alone}
    if pipe.settings.same_people:
        found = groups(rows, apart, linked + [((rows[g[0]][0], rows[g[0]][1]), (rows[i][0], rows[i][1])) for g in joined(rows) for i in g[1:]])
    else:
        found = joined(rows)
        at = {(r[0], r[1]): i for i, r in enumerate(rows)}
        for pair in ([at[x], at[y]] for x, y in linked if x in at and y in at):  # somebody known in three libraries is one person, not two pairs
            some = [g for g in found if set(g) & set(pair)]
            found = [g for g in found if g not in some] + [sorted({*pair, *(i for g in some for i in g)})]
    given_to = Counter((o, n) for g in found for o, n in {(rows[i][0], rows[i][2].strip().casefold()) for i in g if rows[i][2].strip()})
    twice = {k for k, n in given_to.items() if n > 1}
    for some in found:
        them = [rows[i] for i in some]
        who, name = called(them, accounts, twice)
        if name:
            for o, p, *_ in them:
                out[o, p] = (who or min(r[1] for r in them), name)
    with pipe.conn.transaction(), pipe.conn.cursor() as cur:
        # Only what differs is written: every change here has the pages read everything again.
        cur.execute("SELECT owner_id, person, who, name FROM almanac.face_name FOR UPDATE")
        was = {(o, p): (w, n) for o, p, w, n in cur}
        cur.executemany("DELETE FROM almanac.face_name WHERE owner_id=%s AND person=%s", [k for k in was if k not in out])
        cur.executemany("INSERT INTO almanac.face_name (owner_id, person, who, name) VALUES (%s,%s,%s,%s) ON CONFLICT (owner_id, person) DO UPDATE SET who=excluded.who, name=excluded.name",
                        [(*k, *v) for k, v in out.items() if was.get(k) != v])
    return len(out)


def names(conn, owner: UUID | None = None) -> dict[UUID, str]:
    """{person: the name that counts}: for ImmichDB, which cannot read our tables."""
    return dict(conn.execute("SELECT person, name FROM almanac.face_name WHERE %s::uuid IS NULL OR owner_id=%s", (owner, owner)).fetchall())


def shown(pipe, user: UUID, most: int = 60) -> dict:
    """The people in this person's own photos, as they call them, and what others call the same person."""
    given, users = own_names(pipe), pipe.db.user_names()
    who = {(o, p): (w, n) for o, p, w, n in pipe.conn.execute("SELECT owner_id, person, who, name FROM almanac.face_name")}
    same = defaultdict(list)
    theirs = pipe.db.person_names([p for (o, p) in who])
    for (o, p), (w, _) in who.items():
        if (n := given.get((o, p), theirs.get((o, p), ""))).strip():
            same[w].append({"user": str(o), "person": str(p), "name": n})
    out = []
    first, state = pipe.db.first_seen(user), dict(pipe.conn.execute("SELECT person::text, state FROM almanac.person_name WHERE owner_id=%s AND said_by IS NULL", (user,)).fetchall())
    for p, name, n, _ in pipe.db.people(user, own=True):
        w, all_ = who.get((user, UUID(p)), (None, ""))
        out.append({"person": p, "name": given.get((user, UUID(p)), name).strip(), "called": all_, "account": str(w) if w in users else None, "photos": n, "state": state.get(p), "first": first.get(p), "others": sorted((x for x in same.get(w, []) if x["user"] != str(user) or x["person"] != p), key=lambda x: x["user"])})
    return {"named": [x for x in out if x["name"]], "unnamed": [x for x in out if not x["name"] and x["photos"] >= FACES][:most], "same": pipe.settings.same_people}


def may_name(pipe, user: UUID, owner: UUID) -> bool:
    """Whether this person may name faces without a name in that library: their own, or one whose owner lets others join faces."""
    return owner == user or joins_freely(pipe, owner)


def name(pipe, user: UUID, person: UUID, text: str, same: tuple[UUID, UUID] | None = None, apart: tuple[UUID, UUID] | None = None, owner: UUID | None = None) -> set[UUID]:
    """same: the face somebody already has under this name, and it is that person. apart: it is somebody else with that name. owner: whose library
    it is, if not their own. There only a face its owner has not named gets a name; if they let others join faces, it goes into their Immich, see almanac.known. Returns who has to agree first."""
    text, one = taxonomy.tidy(text)[:60], (owner or user, person)
    if not text or pipe.db.face_picture(*one) is None:
        raise ValueError("a name for somebody in your own photos")
    if one[0] != user and (not may_name(pipe, user, one[0]) or pipe.db.person_names([person]).get(one) or one in own_names(pipe)):
        raise ValueError("only the person whose photos these are can name this face")
    asked: set[UUID] = set()
    with pipe.conn.transaction():
        pipe.conn.execute("INSERT INTO almanac.person_name (owner_id, person, name, state, said_by) VALUES (%s,%s,%s,%s,%s) ON CONFLICT (owner_id, person) DO UPDATE SET name=excluded.name, state=excluded.state, said_by=excluded.said_by, at=now()",
                          (*one, text, "asked" if one[0] == user else "here", None if one[0] == user else user))
        if one[0] == user:
            Queue(pipe.conn).enqueue("name", f"{user}:{person}", {"owner": str(user), "person": str(person)}, again=True)
        if same and same != one:
            asked = _join(pipe, user, one, same)
        if apart:
            _apart(pipe, user, [one], [x for x in held(pipe, apart) if x != one])
    refresh(pipe)
    return asked


def joins_freely(pipe, owner: UUID) -> bool:
    """Whether what others join with faces from this person's library counts at once. Their own choice stands above the server's."""
    own = profile.load(pipe.conn, owner).join_faces
    return pipe.settings.join_faces if own is None else own


def _say_same(c, one: tuple[UUID, UUID], two: tuple[UUID, UUID], by: UUID, waiting=()) -> set[UUID]:
    """Returns whose yes it still needs. Whoever says it too has agreed by that."""
    if one != two:
        (ao, a), (bo, b) = sorted((one, two))
        return set(c.execute("INSERT INTO almanac.same_face AS f (a_owner, a, b_owner, b, said_by, waiting) VALUES (%s,%s,%s,%s,%s,%s) "
                             "ON CONFLICT (a_owner, a, b_owner, b) DO UPDATE SET waiting = array_remove(f.waiting, excluded.said_by) RETURNING waiting", (ao, a, bo, b, by, sorted(waiting))).fetchone()[0])
    return set()


def _join(pipe, user: UUID, one: tuple[UUID, UUID], two: tuple[UUID, UUID]) -> set[UUID]:
    pair, ask = sorted((one[1], two[1])), {o for o in (one[0], two[0]) if o != user and not joins_freely(pipe, o)}
    pipe.conn.execute("DELETE FROM almanac.not_same WHERE (a, b) = (%s,%s) AND said_by=%s", (*pair, user))  # they think otherwise now
    if pipe.conn.execute("SELECT 1 FROM almanac.not_same WHERE (a, b) = (%s,%s) AND said_by = ANY(%s)", (*pair, sorted(ask))).fetchone():
        raise ValueError("whose photos these are has said that these are two people")
    if not (waiting := _say_same(pipe.conn, one, two, user, ask)):
        pipe.conn.execute("DELETE FROM almanac.not_same WHERE (a, b) = (%s,%s)", pair)
    return waiting


def link(pipe, user: UUID, one: tuple[UUID, UUID], *others: tuple[UUID, UUID]) -> set[UUID]:
    """Somebody says these faces are one person. That stands above every likeness, and above an earlier "not the same". Faces from the library of
    somebody who wants to be asked are joined once they agree: returns who has to."""
    if not others or one in others:
        raise ValueError("these are one already")
    with pipe.conn.transaction():
        asked = set().union(*(_join(pipe, user, one, two) for two in others))
    refresh(pipe)
    return asked


def answer(pipe, user: UUID, pairs: list[tuple[tuple[UUID, UUID], tuple[UUID, UUID]]], yes: bool) -> None:
    """The owner of a face says whether what somebody else joined it with is right."""
    with pipe.conn.transaction():
        for one, two in pairs:
            row = pipe.conn.execute("UPDATE almanac.same_face SET waiting = array_remove(waiting, %s) WHERE (a_owner, a, b_owner, b) = (%s,%s,%s,%s) AND %s = ANY(waiting) RETURNING waiting",
                                    (user, *(x for k in sorted((one, two)) for x in k), user)).fetchone()
            if not row:
                raise ValueError("nobody asks you that any more: please load the page again")
            if not yes:
                _apart(pipe, user, [one], [two])
            elif not row[0]:
                pipe.conn.execute("DELETE FROM almanac.not_same WHERE (a, b) = (%s,%s)", tuple(sorted((one[1], two[1]))))
    refresh(pipe)


def asks(pipe, user: UUID, seen: set[tuple[UUID, UUID]] = frozenset()) -> list[dict]:
    """Joins that wait for a yes: this person's, or somebody else's to one they made. seen: the faces of others they can see. Of any other face
    they learn neither name nor library, unless its owner shows it to them by asking, or the server lets everybody join faces: names are open there."""
    rows = pipe.conn.execute("SELECT a_owner, a, b_owner, b, said_by, waiting FROM almanac.same_face WHERE waiting <> '{}' AND (%(u)s = ANY(waiting) OR said_by = %(u)s) ORDER BY at", {"u": user}).fetchall()
    if not rows:
        return []
    users, shown_ = pipe.db.user_names(), {(o, p): n for o, p, n in pipe.conn.execute("SELECT owner_id, person, name FROM almanac.face_name")}
    out = []
    for ao, a, bo, b, by, waiting in rows:
        mine = user in waiting
        faces = sorted(((ao, a), (bo, b)), key=lambda f: f[0] != user)  # one's own first
        open_ = [pipe.settings.join_faces or f[0] == user or f in seen or mine and f[0] == by for f in faces]
        out.append({"mine": mine, "by": users.get(by, ""), "for": [users.get(o, "") for o in waiting if o == user or any(ok and f[0] == o for f, ok in zip(faces, open_))],
                    "faces": [{"owner": str(o), "person": str(p), "name": shown_.get((o, p), "") if ok else "", "of": users.get(o, "") if ok and o != user else "", "hidden": not ok} for (o, p), ok in zip(faces, open_)]})
    return out


def asked_face(conn, user: UUID, person: UUID, open_: bool = False) -> UUID | None:
    """In whose library a face is that somebody shows this person with a question. Only a face of whoever asks, who shows it by that; open_: any."""
    if open_:
        row = conn.execute("SELECT CASE WHEN a=%(p)s THEN a_owner ELSE b_owner END FROM almanac.same_face WHERE %(u)s = ANY(waiting) AND %(p)s IN (a, b) LIMIT 1", {"u": user, "p": person}).fetchone()
        return row and row[0]
    row = conn.execute("SELECT said_by FROM almanac.same_face WHERE %(u)s = ANY(waiting) AND ((a_owner, a) = (said_by, %(p)s) OR (b_owner, b) = (said_by, %(p)s)) LIMIT 1", {"u": user, "p": person}).fetchone()
    return row and row[0]


def _may_part(pipe, user: UUID, one: tuple[UUID, UUID], two: tuple[UUID, UUID]) -> bool:
    """Whether this person may part these: a face of theirs from any other, and others' where their owners let everybody join them."""
    return user in (one[0], two[0]) or all(joins_freely(pipe, o) for o in {one[0], two[0]})


def joined_by(pipe, user: UUID, one: tuple[UUID, UUID], others: list[tuple[UUID, UUID]]) -> bool:
    """Whether this person made all of these joins. They can take them back also when they cannot see the other face any more."""
    return all(pipe.conn.execute("SELECT 1 FROM almanac.same_face WHERE (a_owner, a, b_owner, b) = (%s,%s,%s,%s) AND said_by=%s", (*(x for k in sorted((one, two)) for x in k), user)).fetchone() for two in others)


def undo(pipe, user: UUID, one: tuple[UUID, UUID], others: list[tuple[UUID, UUID]]) -> None:
    """Take back what `link` said, without saying that they are two."""
    with pipe.conn.transaction():
        gone = [pipe.conn.execute("DELETE FROM almanac.same_face WHERE (a_owner, a, b_owner, b) = (%s,%s,%s,%s) AND (said_by=%s OR %s)", (*(x for k in sorted((one, two)) for x in k), user, _may_part(pipe, user, one, two))).rowcount for two in others]
    if not any(gone):
        raise ValueError("only whoever joined these, or whose photos they are, can take it back")
    refresh(pipe)


def _apart(pipe, user: UUID, ones, others) -> None:
    c, some = pipe.conn, [(one, two) for one in ones for two in others]
    if some and not (may := [x for x in some if _may_part(pipe, user, *x)]):
        raise ValueError("only the person whose photos these are can say that")
    if some:
        for one, two in may:
            if two[1] == one[1]:
                raise ValueError("Immich itself holds these for one person")
            c.execute("DELETE FROM almanac.same_face WHERE (a_owner, a, b_owner, b) = (%s,%s,%s,%s)", [x for k in sorted((one, two)) for x in k])
            c.execute("INSERT INTO almanac.not_same (a, b, said_by) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING", (*sorted((one[1], two[1])), user))


def unlink(pipe, user: UUID, one: tuple[UUID, UUID] | list[tuple[UUID, UUID]], others: list[tuple[UUID, UUID]]) -> None:
    """This face, or each of these, is none of these others."""
    with pipe.conn.transaction():
        _apart(pipe, user, one if isinstance(one, list) else [one], others)
    refresh(pipe)


def held(pipe, one: tuple[UUID, UUID]) -> list[tuple[UUID, UUID]]:
    """All faces held for the same person as this one, with it."""
    return pipe.conn.execute("SELECT owner_id, person FROM almanac.face_name WHERE who = (SELECT who FROM almanac.face_name WHERE owner_id=%s AND person=%s)", one).fetchall() or [one]


def maybe(pipe, among: set[tuple[UUID, UUID]]) -> list[tuple[tuple[UUID, UUID], str, list[tuple[UUID, UUID, int, float]]]]:
    """[(face, name, [(owner, person, photos, how alike)])]: faces without a name that look like somebody named, but not enough to join them unasked.
    Each is offered for the one person it looks most like."""
    who = {(o, p): (w, n) for o, p, w, n in pipe.conn.execute("SELECT owner_id, person, who, name FROM almanac.face_name")}
    rows = [r for r in pipe.db.named_looks([p for _, p in among]) if (r[0], r[1]) in among]
    if not rows:
        return []
    v = np.array([r[4] for r in rows], np.float32)
    v /= np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9)
    known, loose = defaultdict(list), []
    asked = {k for ao, a, bo, b in pipe.conn.execute("SELECT a_owner, a, b_owner, b FROM almanac.same_face WHERE waiting <> '{}'") for k in ((ao, a), (bo, b))}
    for i, r in enumerate(rows):
        w, n = who.get((r[0], r[1]), (r[1], r[2].strip()))
        if n:
            known[w].append(i)
        elif (r[0], r[1]) not in asked:
            loose.append(i)
    if not known or not loose:
        return []
    name = {w: next(n for i in some if (n := who.get(rows[i][:2], (0, rows[i][2].strip()))[1])) for w, some in known.items()}
    keys = list(known)
    m = np.array([(v[known[w]] * np.array([[min(rows[i][3], 100)] for i in known[w]])).sum(0) for w in keys], np.float32)
    like = v[loose] @ (m / np.maximum(np.linalg.norm(m, axis=1, keepdims=True), 1e-9)).T
    apart, out = {frozenset(x) for x in pipe.conn.execute("SELECT a, b FROM almanac.not_same")}, defaultdict(list)
    for k, i in enumerate(loose):
        for t in np.argsort(-like[k]):
            if like[k, t] < ASK:
                break
            if not any(frozenset((rows[i][1], rows[x][1])) in apart for x in known[keys[t]]):
                out[keys[t]].append((*rows[i][:2], rows[i][3], round(float(like[k, t]), 2)))
                break
    return sorted(((rows[max(known[w], key=lambda i: rows[i][3])][:2], name[w], sorted(some, key=lambda x: -x[3])) for w, some in out.items()), key=lambda x: -len(x[2]))


def alike(pipe, one: tuple[UUID, UUID], among: set[tuple[UUID, UUID]], most: int = 6) -> list[tuple[UUID, UUID, float]]:
    """The named faces among these that look most like this one and are not held for the same person yet. For a person to say."""
    look = next((v for o, p, _, _, v, _ in pipe.db.named_looks([one[1]]) if (o, p) == one), None)
    if look is None:
        return []
    who = {(o, p): w for o, p, w in pipe.conn.execute("SELECT owner_id, person, who FROM almanac.face_name")}
    rows = [r for r in pipe.conn.execute("SELECT owner_id, person, look FROM almanac.known_face WHERE NOT gone") if (r[0], r[1]) in among and (r[0], r[1]) != one and (one not in who or who.get((r[0], r[1])) != who[one])]
    if not rows:
        return []
    v, x = np.array([r[2] for r in rows], np.float32), np.array(look, np.float32)
    s = (v @ x) / np.maximum(np.linalg.norm(v, axis=1) * np.linalg.norm(x), 1e-9)
    out, had = [], set()
    for i in np.argsort(-s):
        k = (rows[i][0], rows[i][1])
        if s[i] >= MAYBE and who.get(k, k) not in had:
            had.add(who.get(k, k))
            out.append((*k, round(float(s[i]), 2)))
    return out[:most]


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
