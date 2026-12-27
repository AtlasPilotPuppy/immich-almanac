"""People who were on a trip but have no account here. Their mail address is kept once, with the face it belongs to in somebody's Immich, and
each gets a link of their own to an album, by mail or to pass on. A link can be ended without the others. Whether a guest may add photos is a
setting. Addresses never go to a model, and no mail leaves without somebody having seen to whom it goes and what it says."""
from __future__ import annotations

import json
import os
import re
from uuid import UUID

import httpx

from almanac import late, lend, mail, readers, taxonomy, vault
from almanac.jobs import NotReady, Queue
from almanac.publish import albums
from almanac.source.api import ImmichAPI

ADDRESS = re.compile(r"[^@\s,;<>\"'()\[\]\\]{1,64}@[A-Za-z0-9](?:[A-Za-z0-9.-]{0,250}[A-Za-z0-9])?\.[A-Za-z]{2,24}")
HERE = "{link}"  # where the address of the album goes in the text of a mail
NO_LINKS = "the album owner's Immich key may not make links yet"


def contacts(pipe) -> list[dict]:
    """For everybody who may use this page, and for nobody else."""
    c, names = pipe.conn, pipe.db.user_names()
    who = {(o, p): w for o, p, w in c.execute("SELECT owner_id, person, who FROM almanac.face_name").fetchall()}
    return [{"id": str(i), "name": n, "email": e, "owner": o and str(o), "person": p and str(p), "same": str(who.get((o, p), p)) if p else None, "by": names.get(b, "")}
            for i, n, e, o, p, b in c.execute("SELECT id, name, email, person_owner, person, said_by FROM almanac.contact ORDER BY lower(name), at")]


def keep(pipe, user: UUID, body: dict) -> str:
    """A new contact, or another name, address or face for one that is there."""
    name, email = taxonomy.tidy(str(body.get("name") or ""))[:80], str(body.get("email") or "").strip()
    if not name or not ADDRESS.fullmatch(email):
        raise ValueError("a name and a mail address, please")
    face = (UUID(str(body["owner"])), UUID(str(body["person"]))) if body.get("person") else (None, None)
    if face[1] and not pipe.db.person_names([face[1]]).get(face) and face not in {(o, p) for o, p in pipe.conn.execute("SELECT owner_id, person FROM almanac.person_name")}:
        raise ValueError("this face has no name in that library")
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
    return {"subject": f"Photos: {title}", "body": f"Hello {{name}},\n\n{first or 'Somebody'} shares the album “{title}” with you:\n{HERE}{more}\n\nThis link is yours. Whoever has it can open the album, so please do not pass it on.\n"}


def invite(pipe, user: UUID, trip: str, contacts_: list[UUID], upload: bool, send: dict | None) -> int:
    """A link for each of these. send: {"subject", "body"} exactly as it was shown; None: no mail, the links are passed on by hand."""
    if no := readers.against(pipe, trip):
        raise ValueError(f"{' and '.join(pipe.db.user_names().get(o, 'somebody') for o in no)} said no to sharing their photos of trips, and has photos in this one")
    if upload and not pipe.settings.guest_upload:
        raise ValueError("on this server guests may not add photos")
    if pipe.conn.execute("SELECT status FROM almanac.trip WHERE id=%s", (trip,)).fetchone()[0] not in ("approved", "published"):
        raise ValueError("make the album first")
    subject, body = (" ".join(str(send["subject"]).split())[:200], str(send["body"])[:5000]) if send else (None, None)
    if send and (not subject or HERE not in body):
        raise ValueError(f"the text needs {HERE} where the link goes")
    n = 0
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
    return {**late.shown(pipe, trip), "gets": s.gets, "status": status, "upload": s.guest_upload, "mail": bool(does and does[0].get("mail")), "no": [names.get(o, "") for o in readers.against(pipe, trip)],
            "people": [{"id": str(u), "name": n, "of": u in members, "gets": u in members or u in now, "photos": there.get(u, 0), "said": said.get(u)} for u, n in sorted(names.items(), key=lambda x: x[1].casefold())],
            "seen": strangers, "contacts": kept, "letter": letter(pipe, user, trip, s.guest_upload),
            "guests": [{"id": str(i), "contact": k and str(k), "name": n, "email": e, "upload": up, "made": st == "made", "mail": b, "sent": at and at.isoformat(), "url": vault.unseal(s, sealed) if sealed else None, "problem": jobs.get(str(i))}
                       for i, k, n, e, up, st, b, at, sealed in c.execute("SELECT id, contact, name, email, upload, state, body IS NOT NULL, sent_at, sealed FROM almanac.guest_link WHERE trip_id=%s AND state <> 'ended' ORDER BY at", (trip,))]}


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


def _none():
    raise NotReady("there is no Immich key of the album's owner yet")
