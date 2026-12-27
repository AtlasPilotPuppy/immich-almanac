"""Probe: what a guest's link to an album does on a real Immich: with which key it can be made, whose the uploaded photos are, and how to
tell them from the owner's own.

Runs ONLY against the throwaway "immich_probe" instance, freshly created, with synthetic users and images.
Env: PROBE_URL, PROBE_DSN.
"""
import os
import secrets
import uuid

import httpx
import psycopg
from probe_sql_writes import png

URL, DSN = os.environ["PROBE_URL"], os.environ["PROBE_DSN"]


def main():
    assert psycopg.conninfo.conninfo_to_dict(DSN)["dbname"] == "immich_probe", "probe database only"
    password = secrets.token_hex(16)

    def api(path, body=None, token=None, method="POST", key=None):
        r = httpx.request(method, URL + "/api" + path, json=body, headers={"Authorization": f"Bearer {token}"} if token else {"x-api-key": key} if key else {}, timeout=60)
        if r.is_error:
            return r.status_code
        return r.json() if r.content else None

    def upload(headers=None, params=None, name="p.png"):
        r = httpx.post(URL + "/api/assets", headers=headers, params=params, timeout=60, files={"assetData": (name, png(9, 100, uuid.uuid4().int % 255, 64 + uuid.uuid4().int % 90))},
                       data={"fileCreatedAt": "2023-05-01T10:00:00Z", "fileModifiedAt": "2023-05-01T10:00:00Z"})
        return r.json()["id"] if r.is_success else r.status_code
    api("/auth/admin-sign-up", {"email": "a@example.test", "name": "A", "password": password})
    a = api("/auth/login", {"email": "a@example.test", "password": password})
    api("/admin/users", {"email": "b@example.test", "name": "B", "password": password}, a["accessToken"])
    b = api("/auth/login", {"email": "b@example.test", "password": password})
    t = a["accessToken"]
    own = upload({"Authorization": f"Bearer {t}"})
    album = api("/albums", {"albumName": "Lake", "assetIds": [own], "albumUsers": [{"userId": b["userId"], "role": "editor"}]}, t)["id"]
    needs = ["sharedLink.create", "sharedLink.read", "sharedLink.delete", "sharedLink.update"]
    key = lambda *p: api("/api-keys", {"name": "x", "permissions": list(p)}, t)["secret"]
    body = {"type": "ALBUM", "albumId": album, "allowUpload": True, "allowDownload": True, "description": "Guest"}
    print("only sharedLink.create:", type(api("/shared-links", body, key=key("sharedLink.create"))).__name__)
    k = key(*needs, "album.read")
    links = [api("/shared-links", {**body, "description": n}, key=k) for n in ("One", "Two")]
    print("two links to one album:", links[0]["key"] != links[1]["key"])
    guest = [upload(params={"key": x["key"]}, name=f"g{n}.png") for n, x in enumerate(links)]
    late = upload({"Authorization": f"Bearer {t}"})
    api(f"/albums/{album}/assets", {"ids": [late]}, t, "PUT")
    by_b = upload({"Authorization": f"Bearer {b['accessToken']}"})
    api(f"/albums/{album}/assets", {"ids": [by_b]}, b["accessToken"], "PUT")
    print("guest uploads:", guest)
    with psycopg.connect(DSN) as db:
        for n, i in (("guest one", guest[0]), ("guest two", guest[1]), ("owner, then added", late), ("editor, then added", by_b)):
            print(n, db.execute('SELECT a."ownerId" = %s AS "of the owner", a."createdAt" = x."createdAt" AS "same moment" FROM asset a JOIN album_asset x ON x."assetId"=a.id WHERE a.id=%s', (a["userId"], i)).fetchone())
        print("left in asset_upload:", db.execute("SELECT count(*) FROM asset_upload").fetchone())
    print("ended:", api(f"/shared-links/{links[0]['id']}", key=k, method="DELETE"), "| upload after that:", upload(params={"key": links[0]["key"]}), "| the other still works:", isinstance(upload(params={"key": links[1]["key"]}), str))
    print("external address:", api("/server/config", token=t, method="GET").get("externalDomain"))


main()
