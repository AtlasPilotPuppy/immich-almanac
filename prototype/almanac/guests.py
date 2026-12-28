"""People who were on a trip but have no account here. Their mail address is kept once, with the face it belongs to in somebody's Immich, and
each gets a link of their own to an album, by mail or to pass on. A link can be ended without the others. Whether a guest may add photos is a
setting. Addresses never go to a model, and no mail leaves without somebody having seen to whom it goes and what it says."""
from __future__ import annotations

import json
import os
import re
from collections import Counter, defaultdict
from uuid import UUID

import httpx

from almanac import late, lend, mail, people, readers, tagged, taxonomy, vault
from almanac.jobs import NotReady, Queue
from almanac.publish import albums
from almanac.source.api import ImmichAPI

ADDRESS = re.compile(r"[^@\s,;<>\"'()\[\]\\]{1,64}@[A-Za-z0-9](?:[A-Za-z0-9.-]{0,250}[A-Za-z0-9])?\.[A-Za-z]{2,24}")
HERE = "{link}"  # where the address of the album goes in the text of a mail
FEW = 2  # photos of one trip with somebody without a name, before they are asked about: one alone is mostly a passer-by
NO_LINKS = "the album owner's Immich key may not make links yet"


def contacts(pipe) -> list[dict]:
    """For everybody who may use this page, and for nobody else."""
    c, names = pipe.conn, pipe.db.user_names()
    who = {(o, p): w for o, p, w in c.execute("SELECT owner_id, person, who FROM almanac.face_name").fetchall()}
    return [{"id": str(i), "name": n, "email": e, "owner": o and str(o), "person": p and str(p), "same": str(who.get((o, p), p)) if p else None, "by": names.get(b, ""), "send": s}
            for i, n, e, o, p, b, s in c.execute("SELECT id, name, email, person_owner, person, said_by, send FROM almanac.contact ORDER BY lower(name), at")]


def keep(pipe, user: UUID, body: dict) -> str:
    """A new contact, or another name, address or face for one that is there. send alone: whether they are offered albums."""
    if "send" in body:
        if body["send"] not in ("yes", "ask", "no"):
            raise ValueError("unknown choice")
        pipe.conn.execute("UPDATE almanac.contact SET send=%s WHERE id=%s", (body["send"], UUID(str(body["id"]))))
        return str(body["id"])
    name, email = taxonomy.tidy(str(body.get("name") or ""))[:80], str(body.get("email") or "").strip()
    if not name or not ADDRESS.fullmatch(email):
        raise ValueError("a name and a mail address, please")
    face = (UUID(str(body["owner"])), UUID(str(body["person"]))) if body.get("person") else (None, None)
    # Also one whose name comes from another library, where the same person was named: the page shows them by it.
    if face[1] and not pipe.db.person_names([face[1]]).get(face) and not pipe.conn.execute("SELECT 1 FROM almanac.person_name WHERE (owner_id, person) = (%(o)s, %(p)s) UNION ALL "
                                                                                           "SELECT 1 FROM almanac.face_name WHERE (owner_id, person) = (%(o)s, %(p)s) AND name <> ''", {"o": face[0], "p": face[1]}).fetchone():
        raise ValueError("this face has no name yet")
    if body.get("id"):
        row = pipe.conn.execute("UPDATE almanac.contact SET name=%s, email=%s, person_owner=COALESCE(%s, person_owner), person=COALESCE(%s, person) WHERE id=%s RETURNING id", (name, email, *face, UUID(str(body["id"])))).fetchone()
    else:
        row = pipe.conn.execute("INSERT INTO almanac.contact (name, email, person_owner, person, said_by) VALUES (%s,%s,%s,%s,%s) ON CONFLICT (lower(email)) DO UPDATE SET name=excluded.name, "
                                "person_owner=COALESCE(excluded.person_owner, contact.person_owner), person=COALESCE(excluded.person, contact.person) RETURNING id", (name, email, *face, user)).fetchone()
    if not row:
        raise ValueError("this contact is gone")
    return str(row[0])


def forget(pipe, contact: UUID) -> None:
    """The address is deleted, and every link that was made for it ends."""
    for i, in pipe.conn.execute("SELECT id FROM almanac.guest_link WHERE contact=%s AND state <> 'ended'", (contact,)).fetchall():
        end(pipe, i)
    pipe.conn.execute("UPDATE almanac.guest_link SET email='' WHERE contact=%s", (contact,))
    pipe.conn.execute("DELETE FROM almanac.contact WHERE id=%s", (contact,))


def letter(pipe, user: UUID, trip: str, upload: bool) -> dict:
    """The mail as it will be sent; the person can change it before."""
    title, me = pipe.trip(trip, viewer=user)["title"], pipe.db.user_names().get(user, "").strip()
    first = me.split()[0] if me else ""
    more = "\n\nYou can also add your own photos there: open the link and use the upload button at the top." if upload else ""
    return {"subject": f"Photos: {title}", "body": f"Hello {{name}},\n\n{first or 'Somebody'} shares the album “{title}” with you:\n{HERE}{more}\n\nThis link is yours. Whoever has it can open the album, so please do not pass it on.\n",
            "inside": f"Hello {{name}},\n\nthe album “{title}” is ready in Immich:\n{HERE}\n"}


def inside(pipe, trip: str) -> set[UUID]:
    """Those with an account who have the album of this trip, or get it."""
    members, more = pipe.conn.execute("SELECT members, readers FROM almanac.trip WHERE id=%s", (trip,)).fetchone()
    return {*members, *more}


def invite(pipe, user: UUID, trip: str, contacts_: list[UUID], upload: bool, send: dict | None, tell: list[UUID] = ()) -> int:
    """A link for each of these. send: {"subject", "body", "inside"} exactly as it was shown; None: no mail, the links are passed on by hand.
    tell: those with an account who get a mail about the album they have; "inside" is their text."""
    if no := readers.against(pipe, trip):
        raise ValueError(f"{' and '.join(pipe.db.user_names().get(o, 'somebody') for o in no)} said no to sharing their photos of trips, and has photos in this one")
    if upload and not pipe.settings.guest_upload:
        raise ValueError("on this server guests may not add photos")
    if pipe.conn.execute("SELECT status FROM almanac.trip WHERE id=%s", (trip,)).fetchone()[0] not in ("approved", "published"):
        raise ValueError("make the album first")
    subject, body = (" ".join(str(send["subject"]).split())[:200], str(send["body"])[:5000]) if send else (None, None)
    if send and (not subject or HERE not in body):
        raise ValueError(f"the text needs {HERE} where the link goes")
    if tell and (not send or HERE not in (words := str(send.get("inside", ""))[:5000])):
        raise ValueError(f"the text for those with an account needs {HERE} where the address of the album goes")
    if not set(tell) <= inside(pipe, trip):
        raise ValueError("only those who have the album are told about it")
    n = 0
    for u in dict.fromkeys(tell):
        name = pipe.db.user_names().get(u, "").strip()
        pipe.conn.execute("INSERT INTO almanac.album_mail (trip_id, user_id, subject, body, said_by) VALUES (%s,%s,%s,%s,%s) ON CONFLICT (trip_id, user_id) DO UPDATE SET subject=excluded.subject, body=excluded.body, "
                          "said_by=excluded.said_by, sent_at=NULL, at=now()", (trip, u, subject, words.replace("{name}", name.split()[0] if name else ""), user))
        Queue(pipe.conn).enqueue("mail", f"{trip}:{u}", {"trip": trip, "member": str(u)}, again=True)
        n += 1
    for c in contacts_:
        row = pipe.conn.execute("INSERT INTO almanac.guest_link (trip_id, contact, name, email, upload, subject, body, said_by) SELECT %s, id, name, email, %s, %s, replace(%s, '{name}', split_part(name, ' ', 1)), %s FROM almanac.contact WHERE id=%s "
                                "ON CONFLICT (trip_id, contact) WHERE state <> 'ended' DO UPDATE SET subject=excluded.subject, body=excluded.body, email=excluded.email, name=excluded.name, sent_at=NULL, said_by=excluded.said_by "
                                "WHERE excluded.body IS NOT NULL RETURNING id", (trip, upload, subject, body, user, c)).fetchone()
        if row:
            Queue(pipe.conn).enqueue("mail", str(row[0]), {"link": str(row[0])}, again=True)
            n += 1
    return n


def end(pipe, i: UUID) -> None:
    pipe.conn.execute("UPDATE almanac.guest_link SET state='ended' WHERE id=%s", (i,))
    Queue(pipe.conn).enqueue("mail", str(i), {"link": str(i)}, again=True)


def test(pipe, user: UUID) -> None:
    Queue(pipe.conn).enqueue("mail", f"test:{user}", {"test": str(user), "owner": str(user)}, again=True)


def shown(pipe, user: UUID, trip: str) -> dict:
    """Everything the page tells about who gets this album."""
    c, names, s = pipe.conn, pipe.db.user_names(), pipe.settings
    there, strangers = readers.seen(pipe, trip)
    now, said = readers.work_out(pipe, trip, there), readers.words(c, trip)
    members, status = c.execute("SELECT members, status FROM almanac.trip WHERE id=%s", (trip,)).fetchone()
    does = c.execute("SELECT about FROM almanac.alive WHERE name='worker'").fetchone()
    kept, jobs = contacts(pipe), dict(c.execute("SELECT key, last_error FROM almanac.job WHERE kind='mail' AND state IN ('queued','dead') AND last_error IS NOT NULL").fetchall())
    who = {(str(o), str(p)): str(w) for o, p, w in c.execute("SELECT owner_id, person, who FROM almanac.face_name")}
    for x in strangers:
        same = who.get((x["owner"], x["person"]), x["person"])
        x["contact"] = next((k["id"] for k in kept if k["person"] == x["person"] or k["same"] == same), None) or next((k["id"] for k in kept if k["name"].casefold() == x["name"].casefold()), None)
    return {**late.shown(pipe, trip), "gets": s.gets, "status": status, "upload": s.guest_upload, "mail_to": s.mail_to, "told": {str(u): at and at.isoformat() for u, at in c.execute("SELECT user_id, sent_at FROM almanac.album_mail WHERE trip_id=%s", (trip,))}, "mail": bool(does and does[0].get("mail")), "no": [names.get(o, "") for o in readers.against(pipe, trip)],
            "people": [{"id": str(u), "name": n, "of": u in members, "gets": u in members or u in now, "photos": there.get(u, 0), "said": said.get(u)} for u, n in sorted(names.items(), key=lambda x: x[1].casefold())],
            "seen": strangers, "contacts": kept, "letter": letter(pipe, user, trip, s.guest_upload),
            "guests": [{"id": str(i), "contact": k and str(k), "name": n, "email": e, "upload": up, "made": st == "made", "mail": b, "sent": at and at.isoformat(), "url": vault.unseal(s, sealed) if sealed else None, "problem": jobs.get(str(i))}
                       for i, k, n, e, up, st, b, at, sealed in c.execute("SELECT id, contact, name, email, upload, state, body IS NOT NULL, sent_at, sealed FROM almanac.guest_link WHERE trip_id=%s AND state <> 'ended' ORDER BY at", (trip,))]}


def _seen(pipe, user: UUID, only: str | None = None) -> tuple[dict, list]:
    """({trip: (title, first day, photos)}, faces on them), of this person's trips and only from photos they can open. only: of this one, also if
    it is a part of another."""
    trips = {t: (title, day, set()) for t, title, day in pipe.conn.execute("SELECT id, title, first_day FROM almanac.trip WHERE %s = ANY(members) AND status <> 'refused' AND CASE WHEN %s::text IS NULL THEN parent IS NULL ELSE id = %s END", (user, only, only))}
    for t, a in pipe.conn.execute("SELECT x.trip_id, a.asset_id FROM almanac.trip_moment x JOIN almanac.moment_asset a ON a.moment_id = x.moment_id WHERE x.trip_id = ANY(%s) AND a.left_out IS NULL", (list(trips),)):
        trips[t][2].add(a)
    open_ = pipe.db.visible_to(user, list(set().union(*(p for *_, p in trips.values()))))
    return trips, [x for x in pipe.db.faces_on(list(open_))]


def open_on(pipe, user: UUID, trip: str) -> set[UUID]:
    """The photos of one trip this person can open."""
    return pipe.db.visible_to(user, [a for a, in pipe.conn.execute("SELECT a.asset_id FROM almanac.trip_moment x JOIN almanac.moment_asset a ON a.moment_id = x.moment_id JOIN almanac.trip t ON t.id = x.trip_id "
                                                                   "WHERE t.id=%s AND %s = ANY(t.members) AND a.left_out IS NULL", (trip, user))])


def faces_open(pipe, user: UUID) -> dict[UUID, UUID]:
    """{person: in whose library} of every face this person may see a picture of: from trips they were on."""
    return {p: o for _, o, p in _seen(pipe, user)[1]}


def faces_on(pipe, user: UUID, trip: str | None) -> set[tuple[UUID, UUID]]:
    """Whoever is on a trip of this person, also on one that is a part of another."""
    return {(o, p) for _, o, p in _seen(pipe, user, trip)[1]} if trip else set()


def link(pipe, user: UUID, body: dict) -> dict:
    """{"face", "with"}: one person; with "name", that is the face's name too, and with "other" it is somebody else of that name. "email": their address, with a name. {"face", "not": [...]}:
    somebody else. {"face"}: whom it might be. {"faces", "with"}: all of these are that person; with "undo", that is taken back, and with "none" they
    are not. {"maybe": true}: what to ask. A face is [library, person], and only one that this person can see: from their own library, or from a trip
    they were on. {"pairs": [[face, face]], "yes": bool}: the answer to a join that waits for this person."""
    face = lambda x: (UUID(str(x[0])), UUID(str(x[1])))
    seen = {(o, p) for _, o, p in _seen(pipe, user)[1]} | {(user, UUID(p)) for p, *_ in pipe.db.people(user, own=True)}
    if body.get("pairs"):
        people.answer(pipe, user, [(face(a), face(b)) for a, b in body["pairs"]], body.get("yes") is True)
        return company(pipe, user)
    asked: set[UUID] = set()
    if body.get("maybe"):
        users = pipe.db.user_names()
        return {"maybe": [{"owner": str(o), "person": str(p), "name": n, "faces": [{"owner": str(fo), "person": str(fp), "of": "" if fo == user else users.get(fo, ""), "name": "", "photos": k, "like": s} for fo, fp, k, s in some]}
                          for (o, p), n, some in people.maybe(pipe, seen)]}
    if body.get("faces"):
        to, some = face(body["with"]), [face(x) for x in body["faces"]]
        if not {to, *some} <= seen and not (body.get("undo") and people.joined_by(pipe, user, to, some)):
            raise ValueError("a face from your own photos, or from a trip you were on")
        if body.get("undo"):
            people.undo(pipe, user, to, some)
        elif body.get("none"):
            people.unlink(pipe, user, some, people.held(pipe, to))
        else:
            asked = people.link(pipe, user, to, *some)
        return company(pipe, user, asked)
    one, others = face(body["face"]), [face(x) for x in ([body["with"]] if body.get("with") else body.get("not") or [])]
    if not {one, *others} <= seen:
        raise ValueError("a face from your own photos, or from a trip you were on")
    if body.get("name"):
        email = str(body.get("email") or "").strip()
        if email and not ADDRESS.fullmatch(email):
            raise ValueError("this is not a mail address")
        asked = people.name(pipe, user, one[1], str(body["name"]), owner=one[0], **({"apart" if body.get("other") else "same": others[0]} if others else {}))
        if email:
            keep(pipe, user, {"name": body["name"], "email": email, "owner": one[0], "person": one[1]})
    elif body.get("with"):
        asked = people.link(pipe, user, one, others[0])
    elif others:
        people.unlink(pipe, user, one, others)
    else:
        names = {(o, p): n for o, p, n in pipe.conn.execute("SELECT owner_id, person, name FROM almanac.known_face")}
        shared = {(o, p): n for o, p, n in pipe.conn.execute("SELECT owner_id, person, name FROM almanac.face_name")}
        users = pipe.db.user_names()
        return {"alike": [{"owner": str(o), "person": str(p), "name": shared.get((o, p)) or names[o, p], "of": users.get(o, ""), "sure": s >= people.SAME} for o, p, s in people.alike(pipe, one, seen)]}
    return company(pipe, user, asked)


class Crowd:
    """Who these (owner, person) are: one person can be many faces, in several libraries."""

    def __init__(self, pipe, user: UUID, faces: set[tuple[UUID, UUID]]):
        self.user, self.users, self.accounts = user, pipe.db.user_names(), readers.accounts(pipe)
        self.given, self.own = people.own_names(pipe, all_=True), pipe.db.person_names(list({p for _, p in faces}))
        same, by, self.name = {(o, p): (w, n) for o, p, w, n in pipe.conn.execute("SELECT owner_id, person, who, name FROM almanac.face_name")}, {}, {}
        for f in sorted(faces):
            who, name = same.get(f, (f[1], self.own.get(f, "")))
            by[f] = who
            self.name[who] = self.name.get(who) or name.strip()
        # Whoever has the name of an account is that person, also where the faces were not joined.
        alias = {w: a for w, n in self.name.items() if w not in self.users and n and (a := self.accounts.get(people._first(n)))}
        for w, a in alias.items():
            self.name[a] = self.name.get(a) or self.name[w]
        self.who = {f: alias.get(w, w) for f, w in by.items()}

    def faces_of(self, key: UUID) -> list[tuple[UUID, UUID]]:
        """All faces of whoever this is, by their account or by one of the faces."""
        who = key if key in self.who.values() else next((w for (_, p), w in self.who.items() if p == key), None)
        return [f for f, w in self.who.items() if w == who]

    def row(self, who: UUID, faces: dict[tuple[UUID, UUID], int]) -> dict:
        """What a page tells of somebody. The face to show, and to keep an address with: one that has the name in its own library, before one that
        only looks like it."""
        o, p = max(faces, key=lambda k: (k in self.given or k in self.own, k[0] == self.user, faces[k]))
        also = [{"owner": str(fo), "person": str(fp), "of": self.users.get(fo, ""), "name": (self.given.get((fo, fp)) or self.own.get((fo, fp), "")).strip(), "photos": n} for (fo, fp), n in sorted(faces.items(), key=lambda f: -f[1])]
        return {"person": str(p), "owner": str(o), "also": also if len(also) > 1 else [], "name": self.name.get(who, "")}


def address_of(kept: list[dict], who: UUID, row: dict) -> dict | None:
    """The contact this is."""
    return next((k for k in kept if k["same"] in (str(who), row["person"])), None) or next((k for k in kept if k["name"].casefold() == row["name"].casefold()), None)


def company(pipe, user: UUID, asked: set[UUID] = frozenset(), trip: str | None = None, seen=frozenset) -> dict:
    """Everybody recognised on this person's trips: who has an account, who has an address here, and who is still without a name. asked: who has
    to agree to what was joined just now. trip: only of this one. seen(): the faces this person can see anywhere."""
    trips, faces = _seen(pipe, user, trip)
    c, crowd = pipe.conn, Crowd(pipe, user, {(o, p) for _, o, p in faces})
    users, where, them = crowd.users, defaultdict(set), {}
    for t, (_, _, photos) in trips.items():
        for a in photos:
            where[a].add(t)
    for a, o, p in faces:
        x = them.setdefault(crowd.who[o, p], {"faces": {}, "photos": set(), "trips": set()})
        x["faces"][o, p] = x["faces"].get((o, p), 0) + 1
        x["photos"].add(a)
        x["trips"] |= where[a]
    kept, out, named = contacts(pipe), {"people": [], "accounts": [], "unnamed": []}, {}
    links = Counter(k for k, in c.execute("SELECT contact FROM almanac.guest_link WHERE state <> 'ended' AND contact IS NOT NULL"))
    for who, x in them.items():
        row = {**crowd.row(who, x["faces"]), "photos": len(x["photos"]), "trips": [{"id": t, "title": trips[t][0], "day": trips[t][1].isoformat()} for t in sorted(x["trips"], key=lambda t: trips[t][1], reverse=True)]}
        o = UUID(row["owner"])
        if who in users:
            out["accounts"].append({**row, "user": str(who)})
        elif row["name"]:
            k = address_of(kept, who, row)
            out["people"].append({**row, "contact": k and k["id"], "albums": links[UUID(k["id"])] if k else 0})
        elif len(x["photos"]) >= (FEW if trip else readers.SEEN):
            may = named.setdefault(o, people.may_name(pipe, user, o))
            if may or trip:
                out["unnamed"].append({**row, "of": "" if o == user else users.get(o, ""), "may": may})
    for v in out.values():
        v.sort(key=lambda r: (-len(r["trips"]), -r["photos"]))
    if trip:
        out["loose"] = tagged.loose(pipe, user, open_on(pipe, user, trip), [o for o, in c.execute("SELECT unnest(members) FROM almanac.trip WHERE id=%s", (trip,))], lambda: {(o, p) for _, o, p in faces} | set(seen()))
    return {"loose": out.get("loose", []), "people": out["people"], "accounts": out["accounts"], "unnamed": out["unnamed"][:120], "contacts": kept, "names": people.kept(pipe, user, pipe.db.is_admin(user)), "same": pipe.settings.same_people, "asks": people.asks(pipe, user, {(o, p) for _, o, p in faces}), "open": pipe.settings.join_faces, "asked": sorted(users.get(o, "") for o in asked)}


# --- the worker's part -------------------------------------------------------------------------------------------

def post() -> dict | None:
    """The mail account, from ALMANAC_SMTP."""
    text = os.environ.get("ALMANAC_SMTP", "").strip()
    return json.loads(text) if text else None


def do(conn, settings, key_of, payload: dict) -> None:
    """key_of: a person's Immich key by their id."""
    if payload.get("test"):
        key, account = key_of(UUID(payload["test"])), post()
        if not key or not account:
            raise NotReady("there is no Immich key of this person yet" if account else "no mail account is set up yet")
        return mail.send(account, ImmichAPI(settings.immich_url, key).email(), "A test from Almanac", "Mail to guests works.\n")
    if payload.get("body"):  # about credits, to somebody who has an account
        key, account = key_of(UUID(payload["owner"])), post()
        if not key or not account:
            raise NotReady("there is no Immich key of this person yet" if account else "no mail account is set up yet")
        return mail.send(account, ImmichAPI(settings.immich_url, key).email(), payload["subject"], payload["body"])
    if payload.get("member"):
        return _tell(conn, settings, key_of, payload["trip"], UUID(payload["member"]))
    i = UUID(payload["link"])
    trip, name, email, upload, album, link, sealed, state, subject, body, sent = conn.execute(
        "SELECT trip_id, name, email, upload, album_id::text, link_id::text, sealed, state, subject, body, sent_at FROM almanac.guest_link WHERE id=%s", (i,)).fetchone()
    made = albums._made(conn, trip)
    if state == "ended":
        if link and made:
            try:
                ImmichAPI(settings.immich_url, key_of(made[1]) or _none()).delete_link(link)
            except httpx.HTTPStatusError as e:
                if e.response.status_code not in (400, 404):  # gone already, with its album or by hand
                    raise
        conn.execute("UPDATE almanac.guest_link SET link_id=NULL, sealed=NULL WHERE id=%s", (i,))
        return
    if not made:
        raise NotReady("the album is made first")
    if lend.refusing(conn, trip):
        raise NotReady("somebody with photos in this album said no to sharing them")
    api, album = ImmichAPI(settings.immich_url, key_of(made[1]) or _none()), made[2]["album_id"]
    if not link:
        mark = f"Almanac: {name} ({i})"
        try:  # cut off halfway, it may be there already
            there = next((x for x in api.links(album) if x.get("description") == mark), None) or api.create_link(album, mark, upload)
        except httpx.HTTPStatusError as e:
            if e.response.status_code == 403:
                raise NotReady(NO_LINKS) from None
            raise
        base = api.address()
        if not base:
            raise NotReady("Immich does not say under which address it is reached from outside (its settings, Server, External domain); that comes first")
        sealed = vault.seal(settings, f"{base}/share/{there['key']}")
        conn.execute("UPDATE almanac.guest_link SET album_id=%s, link_id=%s, sealed=%s, state='made' WHERE id=%s AND state <> 'ended'", (album, there["id"], sealed, i))
    if body and not sent:
        if not (account := post()):
            raise NotReady("no mail account is set up yet")
        # Written down first: a guest gets no mail rather than the same one twice.
        if conn.execute("UPDATE almanac.guest_link SET sent_at=now() WHERE id=%s AND sent_at IS NULL AND state='made'", (i,)).rowcount:
            try:
                mail.send(account, email, subject, body.replace(HERE, vault.unseal(settings, sealed)))
            except mail.NotSent:
                conn.execute("UPDATE almanac.guest_link SET sent_at=NULL WHERE id=%s", (i,))
                raise


def _tell(conn, settings, key_of, trip: str, user: UUID) -> None:
    """A mail to somebody with an account about an album they have. Immich says to which address."""
    subject, body, sent = conn.execute("SELECT subject, body, sent_at FROM almanac.album_mail WHERE trip_id=%s AND user_id=%s", (trip, user)).fetchone()
    if sent:
        return
    if not (made := albums._made(conn, trip)):
        raise NotReady("the album is made first")
    if not (account := post()):
        raise NotReady("no mail account is set up yet")
    api = ImmichAPI(settings.immich_url, key_of(made[1]) or _none())
    album = made[2]["album_id"]
    to = next((x["user"].get("email") for x in api.album(album)["albumUsers"] if x["user"]["id"] == str(user)), None)
    if not to:
        raise NotReady("this person is not in the album yet")
    if not (base := api.address()):
        raise NotReady("Immich does not say under which address it is reached from outside (its settings, Server, External domain); that comes first")
    if conn.execute("UPDATE almanac.album_mail SET sent_at=now() WHERE trip_id=%s AND user_id=%s AND sent_at IS NULL", (trip, user)).rowcount:
        try:
            mail.send(account, to, subject, body.replace(HERE, f"{base}/albums/{album}"))
        except mail.NotSent:
            conn.execute("UPDATE almanac.album_mail SET sent_at=NULL WHERE trip_id=%s AND user_id=%s", (trip, user))
            raise


def _none():
    raise NotReady("there is no Immich key of the album's owner yet")
