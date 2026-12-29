"""Who gets the album of a trip: everybody who was there, and guests by a link and a mail."""
import json
import re
import smtplib
import socketserver
import threading
from dataclasses import replace
from uuid import UUID, uuid4

import httpx
import pytest
from psycopg.types.json import Jsonb

from almanac import guests, lend, mail, readers, vault, watch
from almanac.jobs import NotReady, Queue
from almanac.publish import albums
from almanac.web import Site

from test_lend import Immich, there  # noqa: F401
from test_pipeline import world  # noqa: F401


def published(world, owner, ids, **more):  # noqa: F811
    """As if the worker had made the album of this trip."""
    api = Immich(owner, ids)
    album = api.create_album("T", "", [str(world.b)])
    run = world.conn.execute("INSERT INTO almanac.run (stage, dry_run) VALUES ('albums',false) RETURNING id").fetchone()[0]
    world.conn.execute("INSERT INTO almanac.change (run_id, owner_id, op, target, after, status) VALUES (%s,%s,'create_album',%s,%s,'applied')", (run, owner, Jsonb(
        {"trip": world.trip, "asset_ids": [], "album_id": album, "made": albums._look(api, album)} | more), Jsonb({"title": "T", "description": "", "members": []})))
    world.conn.execute("UPDATE almanac.trip SET status='published', approved_by=%s WHERE id=%s", (owner, world.trip))
    return api, album


@pytest.fixture(autouse=True)
def immich(monkeypatch):
    monkeypatch.setattr(Immich, "album", lambda self, a: {"albumName": self.everything[a]["title"], "albumUsers": [{"user": {"id": u}, "role": "owner" if n == 0 else "editor"} for n, u in enumerate(self.everything[a]["users"])]})
    monkeypatch.setattr(Immich, "reactions", lambda self, a: [0, 0], raising=False)
    monkeypatch.setattr(Immich, "remove_user", lambda self, a, u: self.everything[a]["users"].remove(u), raising=False)
    monkeypatch.setattr(Immich, "links", lambda self, a: self.everything[a].setdefault("links", []), raising=False)
    monkeypatch.setattr(Immich, "address", lambda self: "https://photos.example.org", raising=False)
    monkeypatch.setattr(Immich, "email", lambda self: "me@example.org", raising=False)
    monkeypatch.setattr(Immich, "delete_link", lambda self, i: [a["links"].remove(x) for a in self.everything.values() for x in list(a.get("links", [])) if x["id"] == i], raising=False)

    def create_link(self, album, about, upload):
        self.links(album).append(x := {"id": str(uuid4()), "key": "k" * 40, "description": about, "upload": upload, "allowUpload": upload})
        return x
    monkeypatch.setattr(Immich, "create_link", create_link, raising=False)


def test_everybody_who_was_there_gets_the_album_once(there):  # noqa: F811
    world, guest, near, away = there
    pipe = world.pipe
    assert readers.work_out(pipe, world.trip) == [], "only where the server wants it"
    pipe.settings = replace(pipe.settings, gets="there")
    assert readers.seen(pipe, world.trip)[0] == {guest: 6} and readers.work_out(pipe, world.trip) == [guest]
    api, album = published(world, world.a, near)
    assert readers.all_follow(pipe) == 1 and world.conn.execute("SELECT payload FROM almanac.job WHERE kind='publish'").fetchall() == [({"trip": world.trip, "readers": True},)]
    assert albums.invite(world.conn, api, world.trip) and str(guest) in api.everything[album]["users"]
    assert readers.all_follow(pipe) == 0
    api.everything[album]["users"].remove(str(guest))  # taken out in Immich, or left it
    assert readers.all_follow(pipe) == 0 and not albums.invite(world.conn, api, world.trip)


def test_a_word_on_the_page_stands_above_it_and_a_no_above_that(there):  # noqa: F811
    world, guest, near, _ = there
    pipe, site = world.pipe, Site(world.pipe, world.a)
    api, album = published(world, world.a, near)
    see = lambda **b: {p["id"]: p["gets"] for p in site.post("readers", {"trip": world.trip, **b})["people"]}
    assert not see()[str(guest)] and see(user=str(guest), yes=True)[str(guest)]
    albums.invite(world.conn, api, world.trip)
    assert str(guest) in api.everything[album]["users"]
    pipe.settings = replace(pipe.settings, gets="there")
    assert not see(user=str(guest), yes=False)[str(guest)]
    albums.invite(world.conn, api, world.trip)
    assert str(guest) not in api.everything[album]["users"] and str(world.b) in api.everything[album]["users"]
    with pytest.raises(ValueError):
        Site(pipe, world.stranger).post("readers", {"trip": world.trip, "user": str(world.stranger), "yes": True})
    Site(pipe, world.b).post("profile", {"share_trips": False})
    with pytest.raises(ValueError, match="said no"):
        site.post("readers", {"trip": world.trip, "user": str(guest), "yes": True})
    world.conn.execute("DELETE FROM almanac.trip_reader")
    assert readers.work_out(pipe, world.trip) == []


def test_a_name_from_another_library_opens_no_album(there, monkeypatch):  # noqa: F811
    world, guest, near, _ = there
    pipe = world.pipe
    monkeypatch.setattr(lend, "near", lambda *_: {})
    name = pipe.db.user_names()[guest].split()[0]
    world.conn.execute('UPDATE public."user" SET name=%s WHERE id=%s', ("Quentin Q", guest))
    ids = [str(a) for a, in world.conn.execute("SELECT a.asset_id FROM almanac.trip_moment x JOIN almanac.moment m ON m.id = x.moment_id JOIN almanac.moment_asset a ON a.moment_id = m.id WHERE x.trip_id=%s AND m.owner_id=%s AND a.left_out IS NULL", (world.trip, world.a))][:4]
    assert len(ids) == 4
    own = []
    pipe.db.named_faces = lambda owner, since, said=None: [(a, str(world.a), "Quentin") for a in ids] if (said is None or own) and owner == world.a else []
    assert readers.seen(pipe, world.trip)[0] == {}, name
    own.append(1)
    assert set(readers.seen(pipe, world.trip)[0]) == {guest}


def test_a_guest_gets_a_link_of_their_own_and_one_mail(there, monkeypatch):  # noqa: F811
    world, guest, near, _ = there
    conn, pipe, site, sent = world.conn, world.pipe, Site(world.pipe, world.a), []
    api, album = published(world, world.a, near)
    monkeypatch.setattr(guests, "ImmichAPI", lambda *_: api)
    monkeypatch.setattr(guests.mail, "send", lambda *a: sent.append(a[1:]))
    monkeypatch.setenv("ALMANAC_SMTP", json.dumps({"host": "h", "port": 1, "from": "a@example.org"}))
    kept = site.post("contact", {"name": "Vera Q", "email": "vera@example.org"})["contacts"]
    assert site.post("contact", {"name": "Vera Quist", "email": "Vera@Example.org"})["contacts"][0] | {"by": ""} == kept[0] | {"name": "Vera Quist", "email": kept[0]["email"], "by": ""}
    for bad in ("x", "a@b", "a@example.org, b@example.org", "a@example.org\nBcc: b@example.org"):
        with pytest.raises(ValueError):
            site.post("contact", {"name": "X", "email": bad})
    letter, who = site.post("guests", {"trip": world.trip})["letter"], [kept[0]["id"]]
    with pytest.raises(ValueError, match="may not add"):
        site.post("guests", {"trip": world.trip, "contacts": who, "upload": True, "letter": letter})
    pipe.settings = replace(pipe.settings, guest_upload=True)
    site.post("guests", {"trip": world.trip, "adds": "straight"})
    with pytest.raises(ValueError, match="link"):
        site.post("guests", {"trip": world.trip, "contacts": who, "letter": {"subject": "a", "body": "b"}})
    row, = site.post("guests", {"trip": world.trip, "contacts": who, "upload": True, "letter": letter})["guests"]
    work = lambda: guests.do(conn, pipe.settings, lambda u: "key", {"link": row["id"]})
    work(), work()
    assert len(sent) == 1 and sent[0][0] == "vera@example.org" and "https://photos.example.org/share/" + "k" * 40 in sent[0][2] and "Hello Vera," in sent[0][2]
    assert len(api.links(album)) == 1 and api.links(album)[0]["upload"]
    now, = site.post("guests", {"trip": world.trip})["guests"]
    assert now["made"] and now["sent"] and now["url"].endswith("k" * 40)
    assert b"example" not in bytes(conn.execute("SELECT sealed FROM almanac.guest_link").fetchone()[0])
    with pytest.raises(ValueError):
        Site(pipe, world.stranger).post("guests", {"trip": world.trip})
    assert not site.post("guests", {"trip": world.trip, "end": row["id"]})["guests"]
    work()
    assert not api.links(album)
    site.post("contact", {"forget": who[0]})
    assert "vera" not in str(conn.execute("SELECT c.*, g.email FROM almanac.guest_link g LEFT JOIN almanac.contact c ON true").fetchall()).lower().replace("vera q", "")


def test_guests_add_to_an_album_of_their_own_and_that_can_be_changed_any_time(there, monkeypatch):  # noqa: F811
    world, guest, near, _ = there
    conn, pipe, site, sent = world.conn, world.pipe, Site(world.pipe, world.a), []
    api, album = published(world, world.a, near)
    old = []  # a key from before, without the right to change a link

    def open_link(self, link, upload):
        if old:
            raise httpx.HTTPStatusError("no", request=httpx.Request("PATCH", "http://x"), response=httpx.Response(403))
        next(x for a in self.everything.values() for x in a.get("links", []) if x["id"] == link).update(allowUpload=upload)
    monkeypatch.setattr(Immich, "open_link", open_link, raising=False)
    monkeypatch.setattr(guests, "ImmichAPI", lambda *_: api)
    monkeypatch.setattr(guests.mail, "send", lambda *a: sent.append(a[1:]))
    monkeypatch.setenv("ALMANAC_SMTP", json.dumps({"host": "h", "port": 1, "from": "a@example.org"}))
    pipe.settings = replace(pipe.settings, guest_upload=True)
    ask = lambda **b: site.post("guests", {"trip": world.trip, **b})
    c = guests.keep(pipe, world.a, {"name": "Vera Q", "email": "v@example.org"})
    letter = ask()["letter"]
    assert ask()["adds"] == "look" and guests.ADD in letter["body"] and guests.ADD not in letter["plain"]
    for upload, text in ((True, "plain"), (False, "body")):
        with pytest.raises(ValueError, match="add"):
            ask(contacts=[c], upload=upload, letter={**letter, "body": letter[text]})
    row, = ask(contacts=[c], upload=True, letter=letter)["guests"]

    def work():
        (payload,), = conn.execute("SELECT payload FROM almanac.job WHERE kind='mail' AND key=%s", (row["id"],)).fetchall()
        guests.do(conn, pipe.settings, lambda u: "key", payload)
        return payload
    before = set(api.everything)
    first = work()
    work()
    inbox, = set(api.everything) - before
    can = lambda a: [x["allowUpload"] for x in api.links(a)]
    assert can(album) == [False] and can(inbox) == [True] and len(sent) == 1 and guests.ADD not in sent[0][2] and sent[0][2].count("/share/") == 2
    assert str(world.a) not in first["with"]
    now, = ask()["guests"]
    assert now["add"] and now["waits"] == 0
    # Off for this one guest, on again, and straight into the album for all: always the links that are out already.
    assert ask(link=row["id"], upload=False)["guests"][0]["add"] is None and (work(), can(inbox)) [1] == [False]
    ask(link=row["id"], upload=True), work()
    assert can(inbox) == [True] and can(album) == [False]
    ask(adds="straight"), work()
    assert can(inbox) == [False] and can(album) == [True]
    ask(adds="no"), work()
    assert can(inbox) == [False] == can(album) and len(sent) == 1
    ask(adds="look"), work()
    old.append(1)
    ask(adds="no"), work()
    assert can(inbox) == [], "a link that may not be changed goes"
    ask(adds="straight")
    with pytest.raises(NotReady, match="sharedLink.update"):
        work()
    old.clear()
    work()
    was, = api.links(album)
    assert was["allowUpload"]
    old.append(1)
    ask(adds="no"), work(), work()
    new, = api.links(album)
    assert new["id"] != was["id"] and not new["allowUpload"], "nor may the link to the album itself stay open"
    row_, = ask()["guests"]
    assert row_["replaced"] and row_["made"] and not row_["sent"] and not row_["mail"] and len(sent) == 1, "no mail goes by itself"
    ask(contacts=[c], upload=False, letter={**letter, "body": letter["plain"]}), work()
    assert len(sent) == 2 and not ask()["guests"][0]["replaced"]
    old.clear()
    ask(link=row["id"], upload=True)
    for bad in ({"adds": "all"}, {"link": str(uuid4()), "upload": True}):
        with pytest.raises(ValueError):
            ask(**bad)
    with pytest.raises(ValueError):
        Site(pipe, world.stranger).post("guests", {"trip": world.trip, "adds": "straight"})
    ask(adds="look"), work()
    came = [world.photo(world.a, 31, (1.0, 1.0), "Else", "Where", minutes=n) for n in range(2)]
    for a, waits in zip(came, (False, True)):
        conn.execute("INSERT INTO almanac.late_photo (asset_id, trip_id, owner_id, how, at, guest, waits) VALUES (%s,%s,%s,'link',now(),%s,%s)", (a, world.trip, world.a, row["id"], waits))
    api.mine |= set(map(str, came))
    api.add_assets(inbox, list(map(str, came)))
    guests.tidy(conn, api, world.trip)
    assert api.album_assets(inbox) == set(map(str, came)), "it is not in the album yet"
    api.add_assets(album, [str(came[0])])
    guests.tidy(conn, api, world.trip)
    assert api.album_assets(inbox) == {str(came[1])} and ask()["guests"][0]["came"] == 2 and ask()["guests"][0]["waits"] == 1
    api.remove_assets(inbox, [str(came[1])])
    ask(end=row["id"]), work()
    assert inbox not in api.everything, "nothing was in it"
    pipe.settings = replace(pipe.settings, guest_upload=False)
    assert ask()["adds"] == "no" and guests.ADD not in ask()["letter"]["body"]


def test_a_mail_that_fails_is_tried_again_and_a_link_is_made_once(there, monkeypatch):  # noqa: F811
    world, guest, near, _ = there
    api, album = published(world, world.a, near)
    pipe = world.pipe
    monkeypatch.setattr(guests, "ImmichAPI", lambda *_: api)
    c = guests.keep(pipe, world.a, {"name": "Vera", "email": "v@example.org"})
    guests.invite(pipe, world.a, world.trip, [UUID(c)], False, guests.letter(pipe, world.a, world.trip, False))
    job = Queue(world.conn).claim("mail")
    monkeypatch.delenv("ALMANAC_SMTP", raising=False)
    with pytest.raises(NotReady, match="mail account"):
        guests.do(world.conn, pipe.settings, lambda u: "key", job.payload)
    monkeypatch.setenv("ALMANAC_SMTP", json.dumps({"host": "127.0.0.1", "port": 1, "from": "a@example.org"}))
    with pytest.raises(mail.NotSent):
        guests.do(world.conn, pipe.settings, lambda u: "key", job.payload)
    assert world.conn.execute("SELECT sent_at FROM almanac.guest_link").fetchone() == (None,) and len(api.links(album)) == 1
    # Cut off between Immich and our note of it.
    world.conn.execute("UPDATE almanac.guest_link SET link_id=NULL, sealed=NULL, state='asked', body=NULL")
    guests.do(world.conn, pipe.settings, lambda u: "key", job.payload)
    assert len(api.links(album)) == 1


class Plain(socketserver.StreamRequestHandler):
    """A mail server without encryption."""
    def handle(self):
        say, self.server.got = lambda t: self.wfile.write(t.encode() + b"\r\n"), []
        try:
            self.talk(say)
        except ConnectionError:  # whoever wanted encryption hangs up
            pass

    def talk(self, say):
        say("220 hi")
        while line := self.rfile.readline().decode("latin-1").strip():
            self.server.got.append(line)
            if line.upper() == "DATA":
                say("354 go")
                while (line := self.rfile.readline().decode("latin-1").strip()) != ".":
                    self.server.got.append(line)
            say("221 bye" if line.upper() == "QUIT" else "250 ok")
            if line.upper() == "QUIT":
                return


def test_a_password_never_goes_out_in_the_clear():
    with socketserver.TCPServer(("127.0.0.1", 0), Plain) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        account = {"host": "127.0.0.1", "port": server.server_address[1], "from": "Us <a@example.org>", "secure": True}
        with pytest.raises(mail.NotSent):
            mail.send(account | {"username": "u", "password": "hidden"}, "b@example.org", "S", "T")
        assert not any(x.startswith("AUTH") for x in server.got)
        mail.send(account, "b@example.org", "Grüße", "Täxt\n")
        assert "rcpt to:<b@example.org>" in map(str.lower, server.got) and any(re.match("Subject: =\\?utf-8", x) for x in server.got)
        server.shutdown()


def test_an_address_is_kept_with_the_face_that_has_the_name(there, monkeypatch):  # noqa: F811
    """A guest is named in one library and only recognised in the other: the page offers the face with the name, whichever comes first."""
    world, *_ = there
    pipe, named, other = world.pipe, uuid4(), uuid4()
    photos = {o: [str(a) for a, in world.conn.execute("SELECT a.asset_id FROM almanac.trip_moment x JOIN almanac.moment m ON m.id=x.moment_id JOIN almanac.moment_asset a ON a.moment_id=m.id WHERE x.trip_id=%s AND m.owner_id=%s", (world.trip, o))] for o in (world.a, world.b)}
    assert all(photos.values()), "both libraries have photos on this trip"
    for who in {world.a: named, world.b: other}, {world.a: other, world.b: named}:
        holder = next(o for o, p in who.items() if p == named)
        monkeypatch.setattr(pipe.db, "named_faces", lambda o, since, said=None: [(a, str(who[o]), "Guest One") for a in photos.get(o, [])] if said is None else [])
        monkeypatch.setattr(pipe.db, "person_names", lambda ps: {(holder, named): "Guest One"} if named in ps else {})
        x, = readers.seen(pipe, world.trip)[1]
        assert (x["owner"], x["person"]) == (str(holder), str(named))
        assert guests.keep(pipe, world.a, {"name": "Guest One", "email": "one@example.org", "owner": x["owner"], "person": x["person"]})


def test_everybody_in_the_album_can_be_told_too(there, monkeypatch):  # noqa: F811
    world, guest, near, _ = there
    pipe, site, sent = world.pipe, Site(world.pipe, world.a), []
    api, album = published(world, world.a, near)
    monkeypatch.setattr(guests, "ImmichAPI", lambda *_: api)
    monkeypatch.setattr(guests.mail, "send", lambda *a: sent.append(a[1:]))
    monkeypatch.setattr(Immich, "album", lambda self, a: {"albumName": "T", "albumUsers": [{"user": {"id": u, "email": f"{u[:4]}@example.org"}, "role": "editor"} for u in [str(world.a), str(world.b)]]})
    letter = site.post("guests", {"trip": world.trip})["letter"]
    with pytest.raises(ValueError, match="only those"):
        site.post("guests", {"trip": world.trip, "tell": [str(world.stranger)], "letter": letter})
    with pytest.raises(ValueError, match="account"):
        site.post("guests", {"trip": world.trip, "tell": [str(world.b)], "letter": {**letter, "inside": "no address"}})
    assert site.post("guests", {"trip": world.trip, "tell": [str(world.b)], "letter": letter})["told"] == {str(world.b): None}
    monkeypatch.setenv("ALMANAC_SMTP", json.dumps({"host": "h", "port": 1, "from": "a@example.org"}))
    job = Queue(world.conn).claim("mail")
    guests.do(world.conn, pipe.settings, lambda u: "key", job.payload), guests.do(world.conn, pipe.settings, lambda u: "key", job.payload)
    (to, _, body), = sent
    assert to == f"{str(world.b)[:4]}@example.org" and f"https://photos.example.org/albums/{album}" in body and "/share/" not in body
    assert "example" not in str(world.conn.execute("SELECT * FROM almanac.album_mail").fetchall()), "their address is not kept"


def test_faces_from_trips_only_for_those_who_were_there(there, monkeypatch):  # noqa: F811
    world, *_ = there
    pipe, person = world.pipe, uuid4()
    photo, owner = world.conn.execute("SELECT a.asset_id, m.owner_id FROM almanac.trip_moment x JOIN almanac.moment m ON m.id=x.moment_id JOIN almanac.moment_asset a ON a.moment_id=m.id WHERE x.trip_id=%s AND a.left_out IS NULL LIMIT 1", (world.trip,)).fetchone()
    monkeypatch.setattr(pipe.db, "faces_on", lambda ids: [(photo, owner, person)] if photo in ids else [])
    monkeypatch.setattr(pipe.db, "person_names", lambda ps: {(owner, person): "Vera Q"} if person in ps else {})
    site = Site(pipe, world.a)
    row, = site.post("company", {})["people"]
    assert (row["name"], row["person"], [t["id"] for t in row["trips"]]) == ("Vera Q", str(person), [world.trip])
    c = guests.keep(pipe, world.a, {"name": "Vera Q", "email": "v@example.org", "owner": str(owner), "person": str(person)})
    site.post("contact", {"id": c, "send": "yes"})
    now = site.post("company", {})
    assert now["people"][0]["contact"] == c and now["contacts"][0]["send"] == "yes" and not world.conn.execute("SELECT 1 FROM almanac.job WHERE kind='mail'").fetchone()
    world.conn.execute("INSERT INTO almanac.known_face (owner_id, person, name, look, photos, picture) VALUES (%s,%s,'Vera Q','{1}',1,'\\x01')", (owner, person))
    assert site.picture(f"seen/{person}.jpg") == b"\x01" and Site(pipe, world.stranger).picture(f"seen/{person}.jpg") is None
    assert Site(pipe, world.stranger).post("company", {})["people"] == []


def test_the_server_takes_everything_the_pages_ask_for():
    import inspect
    from pathlib import Path

    from almanac import web
    from almanac.web import app
    handled = set(re.findall(r'"([a-z]+)"', " ".join(re.findall(r"if path (?:==|in) [^:]+", inspect.getsource(web.Site.post)))))
    assert handled <= set(web.SAID), "handled, but refused before it gets there"
    pages = Path(web.__file__).parents[3] / "web"
    asked = {w for d in ("app", "components", "lib") for f in (pages / d).rglob("*.ts*") for w in re.findall(r'\b(?:tell|post)(?:<[^(]*>)?\("([a-z]+)"', f.read_text())}
    server = inspect.getsource(web) + inspect.getsource(web.Admin) + inspect.getsource(app)
    assert asked and not {w for w in asked if w not in web.SAID and f'"{w}"' not in server.replace(inspect.getsource(web.Site), "")}


def test_what_the_server_forbids_holds_for_the_links_that_are_out(there, monkeypatch):  # noqa: F811
    world, guest, near, _ = there
    conn, pipe = world.conn, world.pipe
    api, album = published(world, world.a, near)
    monkeypatch.setattr(Immich, "open_link", lambda self, link, upload: next(x for a in self.everything.values() for x in a.get("links", []) if x["id"] == link).update(allowUpload=upload), raising=False)
    monkeypatch.setattr(guests, "ImmichAPI", lambda *_: api)
    monkeypatch.setattr(pipe.db, "is_admin", lambda u: True)
    site = Site(pipe, world.a)
    say = lambda on: site.post("everyone", {**{k: v for k, v in site.state()["everyone"].items() if k != "choices"}, "guest_upload": on})
    jobs = lambda: conn.execute("SELECT count(*) FROM almanac.job WHERE kind='mail' AND state='queued'").fetchone()[0]

    def work():
        for payload, in conn.execute("UPDATE almanac.job SET state='done' WHERE kind='mail' AND state='queued' RETURNING payload").fetchall():
            guests.do(conn, pipe.settings, lambda u: "key", payload)
    can = lambda: [x["allowUpload"] for x in api.links(album)]
    say(True)
    c = guests.keep(pipe, world.a, {"name": "Vera Q", "email": "v@example.org"})
    ask = lambda **b: site.post("guests", {"trip": world.trip, **b})
    ask(adds="straight")
    row, = ask(contacts=[c], upload=True)["guests"]
    work()
    assert can() == [True]
    say(True)
    assert not jobs(), "nothing was changed"
    say(False), work()
    assert can() == [False]
    for closed in ({"link": row["id"], "upload": False}, {"adds": "no"}):
        ask(**closed)
    for open_ in ({"link": row["id"], "upload": True}, {"adds": "straight"}, {"adds": "look"}):
        with pytest.raises(ValueError, match="on this server"):
            ask(**open_)
    say(True), work()
    assert can() == [False], "that stays as it was said"


def test_a_link_closes_whatever_else_waits_or_was_cut_off(there, monkeypatch):  # noqa: F811
    world, guest, near, _ = there
    conn, pipe, site = world.conn, world.pipe, Site(world.pipe, world.a)
    api, album = published(world, world.a, near)
    may = [True]

    def open_link(self, link, upload):
        if not may[0]:
            raise httpx.HTTPStatusError("no", request=httpx.Request("PATCH", "http://x"), response=httpx.Response(403))
        next(x for a in self.everything.values() for x in a.get("links", []) if x["id"] == link).update(allowUpload=upload)
    monkeypatch.setattr(Immich, "open_link", open_link, raising=False)
    monkeypatch.setattr(guests, "ImmichAPI", lambda *_: api)
    pipe.settings = replace(pipe.settings, guest_upload=True)
    ask = lambda **b: site.post("guests", {"trip": world.trip, **b})
    ask(adds="straight")
    row, = ask(contacts=[guests.keep(pipe, world.a, {"name": "Vera Q", "email": "v@example.org"})], upload=True)["guests"]
    work = lambda: guests.do(conn, pipe.settings, lambda u: "key", {"link": row["id"]})
    can = lambda: [x["allowUpload"] for x in api.links(album)]
    work()
    # Somebody on the trip says no to sharing: nothing new is opened, but closing goes on, with the right to change a link and without.
    monkeypatch.setattr(lend, "refusing", lambda *_: [world.b])
    ask(adds="no")
    with pytest.raises(NotReady, match="said no"):
        work()
    assert can() == [False]
    ask(adds="straight")
    with pytest.raises(NotReady, match="said no"):
        work()
    assert can() == [False]
    api.links(album)[0]["allowUpload"], may[0] = True, False
    ask(adds="no")
    with pytest.raises(NotReady, match="said no"):
        work()
    assert can() == []
    api.create_link(album, f"Almanac: Vera Q ({row['id']})", True)  # as if it had been cut off before the old one was deleted
    with pytest.raises(NotReady, match="said no"):
        work()
    assert can() == []
    monkeypatch.setattr(lend, "refusing", lambda *_: [])
    # Cut off before the old one was deleted, and they have another name by now.
    left = api.create_link(album, f"Almanac: Vera ({row['id']})", True)
    other = api.create_link(album, "made by hand", True)
    work()
    assert left not in api.links(album) and sorted(can()) == [False, True]
    api.create_link(album, f"Almanac: Vera ({row['id']})", True)
    ask(end=row["id"]), work()
    assert api.links(album) == [other], "one that somebody made in Immich stays"


def test_ending_a_link_while_it_is_worked_on_is_not_lost(there, monkeypatch):  # noqa: F811
    world, guest, near, _ = there
    conn, pipe, site = world.conn, world.pipe, Site(world.pipe, world.a)
    api, album = published(world, world.a, near)
    monkeypatch.setattr(guests, "ImmichAPI", lambda *_: api)
    ask = lambda **b: site.post("guests", {"trip": world.trip, **b})
    row, = ask(contacts=[guests.keep(pipe, world.a, {"name": "Vera Q", "email": "v@example.org"})], upload=False)["guests"]
    q = Queue(conn)
    job, real = q.claim("mail"), api.create_link
    monkeypatch.setattr(api, "create_link", lambda *a: (ask(end=row["id"]), real(*a))[1])  # just then somebody ends it
    guests.do(conn, pipe.settings, lambda u: "key", job.payload)
    q.complete(job)
    assert api.links(album), "made a moment too late"
    job = q.claim("mail")
    guests.do(conn, pipe.settings, lambda u: "key", job.payload)
    q.complete(job)
    assert not api.links(album) and q.claim("mail") is None
