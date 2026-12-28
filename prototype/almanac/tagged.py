"""Who is on a photo, said by hand. Immich makes a person out of a face only once it has seen it in several photos (five, as it is set up), and a
face with a helmet or from the side it often does not find at all. Whoever was there just once could so not be named, and got no album. What
somebody says here counts everywhere a recognised face counts: on the trip, on the page about them, and for the texts. If there is a face, Immich is
told too, see almanac.known."""
from __future__ import annotations

from collections import defaultdict
from uuid import UUID

import numpy as np

from almanac import guests, known, people, taxonomy

ALIKE = 0.5   # of two single faces. Finds under half of the pairs that are one person and is wrong now and then: enough to ask, never to decide
BIG = 0.12    # of the height of the photo: somebody the photo is of, also if it is the only one with them
MOST = 60


def rows(conn) -> list[tuple]:
    """(photo, owner, person, face or None, name, whether only Almanac knows them)."""
    return conn.execute("SELECT t.asset_id, t.owner_id, t.person, t.face, COALESCE(s.name, f.name, ''), s.person IS NOT NULL FROM almanac.photo_person t LEFT JOIN almanac.somebody s USING (owner_id, person) "
                        "LEFT JOIN almanac.face_name f USING (owner_id, person)").fetchall()


def _unit(v) -> np.ndarray:
    v = np.asarray(v, np.float32)
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-9)


def looks(pipe) -> tuple[list[tuple], list[tuple]]:
    """For almanac.people.refresh: ([(owner, person, name, photos, average face)] of those only Almanac knows, [(them, whom Immich made of the same
    faces since)])."""
    held, by = {(o, p): n for o, p, n in pipe.conn.execute("SELECT owner_id, person, name FROM almanac.somebody")}, defaultdict(list)
    for _, o, p, f, _, new in rows(pipe.conn):
        if new:
            by[o, p].append(f)
    faces = {r[0]: r for r in pipe.db.single_faces([f for l in by.values() for f in l if f])}
    by_whom = {(o, p, f): by for o, p, f, by in pipe.conn.execute("SELECT owner_id, person, face, said_by FROM almanac.photo_person WHERE face IS NOT NULL")}
    # That Immich's person is the same one is a join: it counts if whose library that is said so, or lets others say so.
    fine = {o: people.joins_freely(pipe, o) for o in {r[2] for r in faces.values()}}
    out, since = [], []
    for k, name in held.items():
        some = [faces[f] for f in by[k] if f in faces]
        seen = [r[8] for r in some if r[8] is not None]
        out.append((*k, name, len(by[k]), np.mean(_unit(seen), axis=0).tolist() if seen else [0.0] * 512))
        now = defaultdict(set)
        for r in some:
            if r[3] and (fine[r[2]] or by_whom[(*k, r[0])] == r[2]):
                now[r[2]].add((r[2], r[3]))
        since += [(k, next(iter(there))) for there in now.values() if len(there) == 1]  # one in each library
    return out, since


def loose(pipe, user: UUID, photos: set[UUID], owners: list[UUID], seen=frozenset) -> list[dict]:
    """Faces on these photos of which Immich made no person, those alike together: in two photos or more, or large on one. seen(): the faces
    this person can see; only of those one is told that it may be them. Asked only if there is a face to compare."""
    had = {r[3] for r in rows(pipe.conn)}
    some = [r for r in pipe.db.loose_faces(list(photos)) if r[0] not in had]
    if not some:
        return []
    v, sets = _unit([r[8] for r in some]), []
    like = v @ v.T
    for i in range(len(some)):  # to the set they are most like on average
        best = max(sets, key=lambda s: like[i, s].mean(), default=None)
        if best is not None and like[i, best].mean() >= ALIKE:
            best.append(i)
        else:
            sets.append([i])
    known = [(o, p, n, x) for o, p, n, x in pipe.conn.execute("SELECT owner_id, person, name, look FROM almanac.known_face WHERE owner_id = ANY(%s) AND NOT gone", (list({user, *owners}),))]
    may = seen()
    known = [k for k in known + [(o, p, n, x) for o, p, n, _, x in looks(pipe)[0] if any(x)] if k[0] == user or k[:2] in may]
    faces, users, out = _unit([k[3] for k in known]) if known else None, pipe.db.user_names(), []
    for s in sets:
        size = lambda i: some[i][7] - some[i][5]
        s.sort(key=size, reverse=True)
        n = len({some[i][1] for i in s})
        if n < guests.FEW and size(s[0]) < BIG:
            continue
        at = faces @ _unit(v[s].mean(axis=0)) if known else None
        k = int(at.argmax()) if known else 0
        out.append({"face": str(some[s[0]][0]), "faces": [str(some[i][0]) for i in s], "on": [str(some[i][1]) for i in s], "photos": n, "of": "" if some[s[0]][2] == user else users.get(some[s[0]][2], ""),
                    "may": all(people.may_name(pipe, user, o) for o in {some[i][2] for i in s}), "like": {"owner": str(known[k][0]), "person": str(known[k][1]), "name": known[k][2]} if known and at[k] >= ALIKE else None, "size": size(s[0])})
    out.sort(key=lambda x: (-x["photos"], -x["size"]))
    return [{k: x for k, x in r.items() if k != "size"} for r in out[:MOST]]


def on(pipe, user: UUID, photo: UUID, seen: set | None = frozenset()) -> dict:
    """Everybody on one photo: the faces Immich found, and whom somebody added. seen: the faces this person can see, None for all
    on this photo. Others stay without a name."""
    by_hand = {r[3]: r for r in rows(pipe.conn) if r[0] == photo and r[3]}
    bare = [r for r in rows(pipe.conn) if r[0] == photo and not r[3]]
    found = [r for r in pipe.db.faces_in(photo)]
    key = lambda r: (by_hand[r[0]][1], by_hand[r[0]][2]) if r[0] in by_hand else (r[2], r[3]) if r[3] else None
    crowd = guests.Crowd(pipe, user, {k for r in found if (k := key(r))} | {(r[1], r[2]) for r in bare})
    said = {(o, p): by for o, p, by in pipe.conn.execute("SELECT owner_id, person, said_by FROM almanac.photo_person WHERE asset_id=%s", (photo,))}
    whose = pipe.db.owners_of([photo])
    mine, there, users = user in whose, known.states(pipe.conn, photo), pipe.db.user_names()
    of = next((users.get(o, "") for o in whose if o != user), "")

    def one(k, face, box, hand):
        if seen is not None and k and k[0] != user and k not in seen and said.get(k) != user and crowd.name.get(crowd.who[k]):
            return {"face": face and str(face), "box": box, "owner": None, "person": None, "id": None, "name": "", "you": False, "hand": False, "undo": False, "there": None, "may": False}
        who = crowd.who[k] if k else None
        return {"face": face and str(face), "box": box, "owner": k and str(k[0]), "person": k and str(k[1]), "id": who and str(who), "name": crowd.name.get(who, "") if who else "", "you": who == user,
                "hand": hand, "undo": hand and there.get(face, " ")[0] != "made" and (mine or said.get(k) == user), "there": {"state": there[face][0], "why": there[face][2], "of": of} if hand and face in there else None, "may": all(people.may_name(pipe, user, o) for o in ({k[0]} if k else whose))}
    out = [one(key(r), r[0], [round(x, 4) for x in r[4:8]], r[0] in by_hand) for r in found] + [one((r[1], r[2]), None, None, True) for r in bare]
    return {"faces": sorted(out, key=lambda x: (not x["name"], x["box"] is None, x["box"] or []))}


def _whom(pipe, user: UUID, seen: set, name: str, near: UUID) -> tuple[UUID, UUID] | None:
    """Somebody this person can see who has this very name already, so that nobody is there twice."""
    crowd = guests.Crowd(pipe, user, seen)
    same = [f for f, w in crowd.who.items() if crowd.name.get(w, "").casefold() == name.casefold()]
    return min(same, key=lambda f: (f[0] != near, f[0] != user, f)) if len({crowd.who[f] for f in same}) == 1 else None


def add(pipe, user: UUID, body: dict, seen: set[tuple[UUID, UUID]]) -> list[UUID]:
    """{"faces": [...]} or {"photo"}, and who that is: "with": [library, person], or "name", then "other" makes it somebody else than whoever has that
    name already. "email": their address. seen: the faces this person can see. Returns the photos."""
    faces, photo = [UUID(str(x)) for x in list(body.get("faces") or ())[:500]], body.get("photo") and UUID(str(body["photo"]))
    name, email = taxonomy.tidy(str(body.get("name") or ""))[:60], str(body.get("email") or "").strip()
    if email and not guests.ADDRESS.fullmatch(email):
        raise ValueError("this is not a mail address")
    found = pipe.db.single_faces(faces)
    photos = list({r[1] for r in found} | ({photo} if photo else set()))
    if len(found) != len(set(faces)) or not photos or set(photos) - pipe.db.visible_to(user, photos):
        raise ValueError("only on photos you can open")
    if not all(people.may_name(pipe, user, o) for o in pipe.db.owners_of(photos)):
        raise ValueError("only the person whose photos these are can say who is on them")
    if pipe.conn.execute("SELECT 1 FROM almanac.photo_person WHERE face = ANY(%s) AND said_by <> %s AND NOT asset_id = ANY(%s)", (faces, user, [a for a, o in pipe.db.owner_of(photos).items() if o == user])).fetchone():
        raise ValueError("somebody else said who this is: only they, or whose photo it is, can change that")
    whose = next(iter(pipe.db.owners_of(photos[:1])))
    one = (UUID(str(body["with"][0])), UUID(str(body["with"][1]))) if body.get("with") else None if body.get("other") or not name else _whom(pipe, user, seen, name, whose)
    if one and one not in seen:
        raise ValueError("somebody from your own photos, or from a trip you were on")
    if not one and not name:
        raise ValueError("a name, please")
    given = dict(pipe.conn.execute("SELECT face, immich FROM almanac.face_given WHERE face = ANY(%s) AND immich IS NOT NULL", (faces,)).fetchall())  # as somebody said here: that can be said better
    groups = {(r[2], r[3]) for r in found if r[3] and given.get(r[0]) != r[3]}  # Immich tells this one apart: then the face gets the name, on all photos
    if groups & set(pipe.db.person_names([p for _, p in groups])):
        raise ValueError("this face has a name already")
    for k in groups:
        guests.link(pipe, user, {"face": k, **({"with": one, **({"name": name} if name else {})} if one else {"name": name, **({"other": True} if body.get("other") else {})})})
        one = one or k
    with pipe.conn.transaction():
        if one is None:
            one = (user, pipe.conn.execute("INSERT INTO almanac.somebody (owner_id, name) VALUES (%s,%s) RETURNING person", (user, name)).fetchone()[0])
            pipe.conn.execute("INSERT INTO almanac.face_name (owner_id, person, who, name) VALUES (%s,%s,%s,%s)", (*one, one[1], name))
        put = [(r[1], r[0]) for r in found if not r[3] or given.get(r[0]) == r[3]] or ([(photo, None)] if photo and not groups else [])
        for a, f in put:
            pipe.conn.execute("DELETE FROM almanac.photo_person WHERE face=%s", (f,))  # said differently now
            pipe.conn.execute("INSERT INTO almanac.photo_person (asset_id, owner_id, person, face, said_by) VALUES (%s,%s,%s,%s,%s) ON CONFLICT (asset_id, owner_id, person) DO UPDATE SET "
                              "face=COALESCE(photo_person.face, excluded.face)", (a, *one, f, user))
        _tidy(pipe)
    if email:
        guests.keep(pipe, user, {"name": name or guests.Crowd(pipe, user, {one}).name.get(one[1]) or "", "email": email, "owner": one[0], "person": one[1]})
    return photos


def remove(pipe, user: UUID, photo: UUID, one: tuple[UUID, UUID]) -> None:
    """By whoever said it, or whose photo it is."""
    if pipe.conn.execute("SELECT 1 FROM almanac.photo_person t JOIN almanac.face_given g USING (face) WHERE t.asset_id=%s AND (t.owner_id, t.person) = (%s,%s) AND g.state='made'", (photo, *one)).fetchone():
        raise ValueError("Immich has them on this photo now: say here who it is instead, or change it in Immich")
    if not pipe.conn.execute("DELETE FROM almanac.photo_person WHERE asset_id=%s AND owner_id=%s AND person=%s AND (said_by=%s OR %s) RETURNING 1", (photo, *one, user, user in pipe.db.owners_of([photo]))).fetchone():
        raise ValueError("only whoever added them, or whose photo it is, can take this back")
    _tidy(pipe)


def rename(pipe, user: UUID, one: tuple[UUID, UUID], name: str) -> None:
    if not (name := taxonomy.tidy(name)[:60]) or not pipe.conn.execute("UPDATE almanac.somebody SET name=%s, at=now() WHERE owner_id=%s AND person=%s AND owner_id=%s RETURNING 1", (name, *one, user)).fetchone():
        raise ValueError("a name for somebody you named first")
    pipe.conn.execute("UPDATE almanac.face_name SET name=%s WHERE (owner_id, person) = (%s,%s) OR (owner_id, person) IN (SELECT library, immich FROM almanac.known_there WHERE (owner_id, person) = (%s,%s))", (name, *one, *one))


def _tidy(pipe) -> None:
    """Who is on no photo any more is forgotten, unless an address hangs on them."""
    pipe.conn.execute("WITH gone AS (DELETE FROM almanac.somebody s WHERE NOT EXISTS (SELECT 1 FROM almanac.photo_person t WHERE (t.owner_id, t.person) = (s.owner_id, s.person)) AND NOT EXISTS "
                      "(SELECT 1 FROM almanac.contact k WHERE (k.person_owner, k.person) = (s.owner_id, s.person)) RETURNING owner_id, person) DELETE FROM almanac.face_name f USING gone g WHERE (f.owner_id, f.person) = (g.owner_id, g.person)")


def alike(pipe, faces: list[UUID], photos: set[UUID]) -> list[str]:
    """Other faces without a name on these photos that may be the same person. To be asked about."""
    mine, had = [r[8] for r in pipe.db.single_faces(faces) if r[8] is not None], {r[3] for r in rows(pipe.conn)} | set(faces)
    rest = [r for r in pipe.db.loose_faces(list(photos)) if r[0] not in had]
    if not mine or not rest:
        return []
    like = (_unit([r[8] for r in rest]) @ _unit(mine).T).max(axis=1)
    return [str(rest[i][0]) for i in np.argsort(-like) if like[i] >= ALIKE][:24]
