"""Whom somebody named by hand becomes a person in Immich too. Immich makes one by itself only of a face it saw in several photos, but once a
single face belongs to a person, it gives them every new photo with a face like it, and tries again the older ones it knew nobody for.

Each library has its own people, so it is done with the key of whose photo it is, and in another library only where its owner lets others join
faces. A face that Immich or its owner gave to somebody is never touched, only those given here. The page and the runner plan it, as they can
read Immich's tables; the worker writes."""
from __future__ import annotations

from uuid import UUID

import httpx

from almanac import people, vault
from almanac.jobs import NotReady, Queue
from almanac.source.api import ImmichAPI

NO_KEY, MAY_NOT = "there is no Immich key of whoever owns these photos yet", "the Immich key may not make people and give them faces yet"


def _there(pipe, one: tuple[UUID, UUID], library: UUID) -> UUID | None:
    """Who this is among the people of that library, if they are there."""
    c = pipe.conn
    made = [p for p, in c.execute("SELECT immich FROM almanac.known_there WHERE (owner_id, person, library) = (%s,%s,%s)", (*one, library))]
    same = [one[1]] * (one[0] == library) + [p for p, in c.execute("SELECT b.person FROM almanac.face_name a JOIN almanac.face_name b USING (who) WHERE (a.owner_id, a.person) = (%s,%s) AND b.owner_id=%s ORDER BY 1", (*one, library))]
    faces = pipe.db.in_library(library, made + same)
    return next((p for p in made if p in faces), None) or max(faces, key=faces.get, default=None)


def plan(pipe) -> int:
    """Which faces are to be given to whom. Safe to repeat."""
    c, q, ask = pipe.conn, Queue(pipe.conn), set()
    tags = {f: (a, o, p, by) for a, o, p, f, by in c.execute("SELECT asset_id, owner_id, person, face, said_by FROM almanac.photo_person WHERE face IS NOT NULL")}
    given = {f: r for f, *r in c.execute("SELECT face, owner_id, person, immich, state FROM almanac.face_given")}
    new = [f for f, t in tags.items() if f not in given or (given[f][0], given[f][1]) != t[1:3] or given[f][3] == "asked"]
    faces = {r[0]: r for r in pipe.db.single_faces(list({*new, *given}))}
    # Given here, and somebody else by now: said in Immich, and that counts.
    said_there = [f for f, (_, _, immich, state) in given.items() if state == "made" and f in faces and faces[f][3] not in (None, immich) and f not in new]
    called, free = {(o, p): n for o, p, n in c.execute("SELECT owner_id, person, name FROM almanac.face_name")}, {}
    theirs = {k: n for k, n in pipe.db.person_names([tags[f][2] for f in new]).items() if k not in called}  # named in Immich, and not worked out here yet
    called |= theirs
    with c.transaction():
        for (o, p), n in theirs.items():
            c.execute("INSERT INTO almanac.face_name (owner_id, person, who, name) VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING", (o, p, p, n))
        c.execute("DELETE FROM almanac.photo_person WHERE face = ANY(%s)", (said_there,))
        c.execute("DELETE FROM almanac.face_given WHERE face = ANY(%s)", (said_there,))
        c.execute("DELETE FROM almanac.face_given g WHERE state='asked' AND immich IS NULL AND NOT EXISTS (SELECT 1 FROM almanac.photo_person t WHERE t.face = g.face)")
        for f in new:
            asset, *one, by = tags[f]
            one, face, last = tuple(one), faces.get(f), given[f][2] if f in given else None
            library = face and face[2]
            if library and library not in free:
                free[library] = people.joins_freely(pipe, library)
            name = called.get(one, "")
            may = library and (by == library or free[library]) and name
            there = _there(pipe, one, library) if may else None
            may = may and (there or one[0] == library or people._first(name) not in people.CALLED)  # what one calls their mother is no name for others
            if not may or face[3] not in (None, last):  # Immich or its owner knows them by now
                if f in given and given[f][3] == "asked":
                    c.execute("DELETE FROM almanac.face_given WHERE face=%s", (f,))
                continue
            if there:
                c.execute("INSERT INTO almanac.known_there (owner_id, person, library, immich) VALUES (%s,%s,%s,%s) ON CONFLICT (owner_id, person, library) DO UPDATE SET immich=excluded.immich, name=NULL, at=now() "
                          "WHERE known_there.immich <> excluded.immich", (*one, library, there))
            else:  # never there, or no longer
                c.execute("DELETE FROM almanac.known_there WHERE (owner_id, person, library) = (%s,%s,%s)", (*one, library))
            c.execute("INSERT INTO almanac.face_given (face, asset_id, library, owner_id, person) VALUES (%s,%s,%s,%s,%s) ON CONFLICT (face) DO UPDATE SET owner_id=excluded.owner_id, person=excluded.person, state='asked', at=now()",
                      (f, asset, library, *one))
            ask.add(library)
        c.execute("UPDATE almanac.known_there k SET own=true WHERE NOT own AND EXISTS (SELECT 1 FROM almanac.photo_person t JOIN almanac.face_given g USING (face) WHERE g.library = k.library "
                  "AND (t.owner_id, t.person, t.said_by) = (k.owner_id, k.person, k.library))")
        # Another name for somebody who was made there: only while they still have the one they got.
        # The rule is the one for giving a face, asked again each time: whoever allowed it then may not any more.
        c.execute("UPDATE almanac.known_there k SET rename_to=NULL FROM almanac.somebody s WHERE (s.owner_id, s.person) = (k.owner_id, k.person) AND k.rename_to IS NOT NULL AND k.name = s.name")
        for *one, library, immich, name, new_name in c.execute("SELECT k.owner_id, k.person, k.library, k.immich, k.name, s.name FROM almanac.known_there k JOIN almanac.somebody s USING (owner_id, person) WHERE k.name <> s.name").fetchall():
            may = one[0] == library or people.joins_freely(pipe, library) and people._first(new_name) not in people.CALLED
            may = may and pipe.db.person_names([immich]).get((library, immich)) == name
            c.execute("UPDATE almanac.known_there SET rename_to=%s WHERE (owner_id, person, library) = (%s,%s,%s)", (new_name if may else None, *one, library))
            if may:
                ask.add(library)
        for library in ask:
            q.enqueue("face", str(library), {"owner": str(library)}, again=True)
        # What somebody else called a face that Immich tells apart and its owner has not named.
        for o, p in c.execute("SELECT owner_id, person FROM almanac.person_name WHERE said_by IS NOT NULL AND state='here'").fetchall():
            name = called.get((o, p), "")
            if name and people._first(name) not in people.CALLED and people.joins_freely(pipe, o) and pipe.db.face_picture(o, p) is not None and not pipe.db.person_names([p]).get((o, p)):
                if q.enqueue("name", f"{o}:{p}", {"owner": str(o), "person": str(p)}):  # tried once
                    c.execute("UPDATE almanac.person_name SET state='asked' WHERE owner_id=%s AND person=%s", (o, p))
    return len(ask)


def do(conn, settings, key: str | None, library: UUID) -> None:
    """The worker's part, for one library."""
    if key is None:
        raise NotReady(NO_KEY)
    api = ImmichAPI(settings.immich_url, key)
    try:
        if UUID(api.me()) != library:
            raise PermissionError("this key belongs to somebody else")
        for *one, immich, name in conn.execute("SELECT k.owner_id, k.person, k.immich, s.name FROM almanac.known_there k JOIN almanac.somebody s USING (owner_id, person) WHERE k.library=%s AND k.rename_to = s.name", (library,)).fetchall():
            api.name_person(str(immich), name)
            conn.execute("UPDATE almanac.known_there SET name=%s, rename_to=NULL, at=now() WHERE (owner_id, person, library) = (%s,%s,%s)", (name, *one, library))
        for face, asset, *one, last in conn.execute("SELECT face, asset_id, owner_id, person, immich FROM almanac.face_given WHERE library=%s AND state='asked' ORDER BY at, face", (library,)).fetchall():
            _give(conn, api, library, face, asset, tuple(one), last)
    except httpx.HTTPStatusError as e:
        if e.response.status_code == 403:
            raise NotReady(MAY_NOT) from None
        raise


def _give(conn, api, library: UUID, face: UUID, asset: UUID, one: tuple[UUID, UUID], last: UUID | None) -> None:
    has = api.faces(str(asset)).get(str(face), "gone")
    if has not in (None, last and str(last)):  # the face is gone, or somebody said in Immich who it is
        conn.execute("DELETE FROM almanac.face_given WHERE face=%s", (face,))
        return
    for again in (True, False):
        row = conn.execute("SELECT immich FROM almanac.known_there WHERE (owner_id, person, library) = (%s,%s,%s)", (*one, library)).fetchone()
        there = row[0] if row else _make(conn, api, library, one)
        if there is None:
            return
        try:
            api.give_face(str(face), str(there))
            break
        except httpx.HTTPStatusError as e:
            if e.response.status_code not in (400, 404) or not row or not again:
                raise
            conn.execute("DELETE FROM almanac.known_there WHERE (owner_id, person, library) = (%s,%s,%s)", (*one, library))  # that person is gone from Immich: a new one
    conn.execute("UPDATE almanac.face_given SET state='made', immich=%s, at=now() WHERE face=%s AND (owner_id, person) = (%s,%s)", (there, face, *one))


def _make(conn, api, library: UUID, one: tuple[UUID, UUID]) -> UUID | None:
    known = conn.execute("SELECT who, name FROM almanac.face_name WHERE (owner_id, person) = (%s,%s)", one).fetchone()
    if not known:
        return None
    there = UUID(api.make_person(known[1]))
    with conn.transaction():
        conn.execute("INSERT INTO almanac.known_there (owner_id, person, library, immich, name, own) SELECT %s,%s,%s,%s,%s, EXISTS (SELECT 1 FROM almanac.photo_person t JOIN almanac.face_given g USING (face) "
                     "WHERE g.library=%s AND (t.owner_id, t.person, t.said_by) = (%s,%s,%s))", (*one, library, there, known[1], library, *one, library))
        conn.execute("INSERT INTO almanac.face_name (owner_id, person, who, name) VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING", (library, there, *known))  # one and the same from the start
    return there


def unsaid(conn) -> tuple[list[UUID], list[UUID], list[str]]:
    """What is in somebody's Immich on the word of others only: (faces, and people with their names, as long as the owner has not renamed them)."""
    who = conn.execute("SELECT immich, name FROM almanac.known_there WHERE name IS NOT NULL AND NOT own UNION SELECT person, name FROM almanac.person_name WHERE said_by IS NOT NULL AND state='made'").fetchall()
    return [f for f, in conn.execute("SELECT g.face FROM almanac.face_given g JOIN almanac.photo_person t USING (face) WHERE g.state='made' AND t.said_by <> g.library")], [p for p, _ in who], [n for _, n in who]


def states(conn, photo: UUID) -> dict[UUID, tuple[str, UUID | None, str | None]]:
    """{face on this photo: (asked or made, whom it was given to, what it waits for)}."""
    return {f: (s, i, e) for f, s, i, e in conn.execute("SELECT g.face, g.state, g.immich, CASE WHEN j.last_error = ANY(%s) THEN j.last_error END FROM almanac.face_given g LEFT JOIN almanac.job j ON j.kind='face' AND j.key = g.library::text "
                                                        "AND j.state='queued' WHERE g.asset_id=%s", ([NO_KEY, MAY_NOT, vault.REFUSED], photo))}
