"""Probe: does publishing work on a real Immich, with a key that may do no more than it needs?

Runs ONLY against the throwaway "immich_probe" instance, freshly created, with synthetic users and images.
Env: PROBE_URL, PROBE_DSN.
"""
import json
import os
import secrets
import uuid
from uuid import UUID

import httpx
import psycopg
from psycopg.types.json import Jsonb

from almanac import store
from almanac.publish import albums
from almanac.source.api import ImmichAPI
from probe_sql_writes import png

URL, DSN = os.environ["PROBE_URL"], os.environ["PROBE_DSN"]
PERMISSIONS = ["server.about", "user.read", "album.create", "album.read", "album.delete", "albumAsset.create",
               "albumUser.create", "asset.read", "asset.share", "activity.statistics"]


def ok(what, passed):
    print("ok  " if passed else "FAIL", what)
    if not passed:
        raise SystemExit(1)


def main():
    assert psycopg.conninfo.conninfo_to_dict(DSN)["dbname"] == "immich_probe", "probe database only"
    password = secrets.token_hex(16)

    def api(path, body=None, token=None, method="POST", **kw):
        r = httpx.request(method, URL + "/api" + path, json=body, headers={"Authorization": f"Bearer {token}"} if token else {}, timeout=60, **kw)
        r.raise_for_status()
        return r.json() if r.content else None
    api("/auth/admin-sign-up", {"email": "a@example.test", "name": "A", "password": password})
    login = lambda who: api("/auth/login", {"email": f"{who}@example.test", "password": password})
    admin = login("a")
    for who in "bc":
        api("/admin/users", {"email": f"{who}@example.test", "name": who.upper(), "password": password}, admin["accessToken"])
    who = {"a": admin, "b": login("b"), "c": login("c")}
    token, uid = {k: v["accessToken"] for k, v in who.items()}, {k: v["userId"] for k, v in who.items()}

    def upload(owner):
        r = httpx.post(URL + "/api/assets", headers={"Authorization": f"Bearer {token[owner]}"}, timeout=60,
                       files={"assetData": ("p.png", png(9, 100, uuid.uuid4().int % 255, 64 + uuid.uuid4().int % 90))},
                       data={"fileCreatedAt": "2023-05-01T10:00:00Z", "fileModifiedAt": "2023-05-01T10:00:00Z"})
        r.raise_for_status()
        return r.json()["id"]
    mine, theirs, private = [upload("a") for _ in range(3)], [upload("b") for _ in range(2)], upload("c")
    for x, y in ("ab", "ba"):
        api("/partners", {"sharedWithId": uid[y]}, token[x])
        api(f"/partners/{uid[x]}", {"inTimeline": True}, token[y], "PUT")
    key = api("/api-keys", {"name": "almanac", "permissions": PERMISSIONS}, token["a"])["secret"]
    immich = ImmichAPI(URL, key)
    sees = lambda k: {x["albumName"]: x for x in api("/albums", token=token[k], method="GET")}

    with psycopg.connect(DSN, autocommit=True) as db:
        store.migrate(db)

        def trip(title, ids):
            tid = secrets.token_hex(8)
            db.execute("INSERT INTO almanac.trip (id, members, source, first_day, last_day, facts, title, description, status) VALUES "
                       "(%s,%s,'partners','2023-05-01','2023-05-02',%s,%s,'Words.','approved')", (tid, sorted([UUID(uid["a"]), UUID(uid["b"])]), Jsonb({}), title))
            for n, i in enumerate(ids):
                db.execute("INSERT INTO almanac.trip_asset VALUES (%s,%s,%s)", (tid, i, n))
            return tid
        first = trip("Lake", [*mine, *theirs, private])
        album = albums.make(db, immich, first)
        ok("the album holds both partners' photos, and not a stranger's", immich.album_assets(album) == {*mine, *theirs})
        ok("both partners see it, the stranger does not", "Lake" in sees("a") and "Lake" in sees("b") and "Lake" not in sees("c"))
        target = db.execute("SELECT target FROM almanac.change WHERE target->>'trip'=%s", (first,)).fetchone()[0]
        ok("the refused photo is on record", list(target["not_added"]) == [private])
        ok("a second run makes no second album", albums.make(db, immich, first) is None and len(sees("a")) == 1)
        ok("an untouched album can be taken back", albums.take_back(db, immich, first) and not sees("a"))
        ok("photos stay", api(f"/assets/{mine[0]}", token=token["a"], method="GET")["isTrashed"] is False)

        second = trip("Hills", mine)
        album = albums.make(db, immich, second)
        api(f"/albums/{album}/assets", {"ids": theirs[:1]}, token["b"], "PUT")
        try:
            albums.take_back(db, immich, second)
            ok("an album somebody added to is left alone", False)
        except albums.Changed:
            ok("an album somebody added to is left alone", "Hills" in sees("a"))

        for name, change in (("Shared on", lambda a: api("/shared-links", {"type": "ALBUM", "albumId": a}, token["a"])),
                             ("Talked about", lambda a: api("/activities", {"albumId": a, "type": "comment", "comment": "Nice"}, token["b"])),
                             ("Given a guest", lambda a: api(f"/albums/{a}/users", {"albumUsers": [{"userId": uid["c"], "role": "viewer"}]}, token["a"], "PUT"))):
            tid = trip(name, mine)
            change(albums.make(db, immich, tid))
            try:
                albums.take_back(db, immich, tid)
                ok(f"an album is left alone: {name}", False)
            except albums.Changed:
                ok(f"an album is left alone: {name}", name in sees("a"))

        third, real = trip("Crash", mine), immich.add_assets
        immich.add_assets = lambda *a: (_ for _ in ()).throw(ConnectionError("cut off"))
        try:
            albums.make(db, immich, third)
        except ConnectionError:
            pass
        immich.add_assets = real
        albums.make(db, immich, third)
        names = [x["albumName"] for x in api("/albums", token=token["a"], method="GET")]
        ok("after a crash the half-made album is finished, not doubled", names.count("Crash") == 1
           and db.execute("SELECT status FROM almanac.trip WHERE id=%s", (third,)).fetchone()[0] == "published")
        # Cut off again, and this time a person makes an album of the same name before the retry.
        fourth, create = trip("Twin", mine), immich.create_album
        immich.create_album = lambda *a: (_ for _ in ()).throw(ConnectionError("cut off"))
        try:
            albums.make(db, immich, fourth)
        except ConnectionError:
            pass
        immich.create_album = create
        theirs_too = api("/albums", {"albumName": "Twin", "description": "", "albumUsers": [{"userId": uid["c"], "role": "editor"}]}, token["a"])["id"]
        ok("a person's album of the same name is not taken over", albums.make(db, immich, fourth) != theirs_too
           and not immich.album_assets(theirs_too))

        fifth = trip("First words", mine)
        immich.add_assets = lambda *a: (_ for _ in ()).throw(ConnectionError("cut off"))
        try:
            albums.make(db, immich, fifth)
        except ConnectionError:
            pass
        immich.add_assets = real
        db.execute("UPDATE almanac.trip SET title='Better words' WHERE id=%s", (fifth,))
        albums.make(db, immich, fifth)
        ok("new words after a crash leave no old album behind", "Better words" in sees("a") and "First words" not in sees("a"))
        outsider = ImmichAPI(URL, api("/api-keys", {"name": "x", "permissions": PERMISSIONS}, token["c"])["secret"])
        try:
            albums.make(db, outsider, trip("Not yours", mine))
            ok("a stranger's key cannot make it", False)
        except PermissionError:
            ok("a stranger's key cannot make it", True)
    print(json.dumps({"permissions": PERMISSIONS}))


if __name__ == "__main__":
    main()
