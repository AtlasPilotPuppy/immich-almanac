"""Probe: photos of a guest wait in an album of their own until somebody takes them in. Whether a link can be changed later and with which right,
and what becomes of the photos when the link or that album goes.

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

    def api(method, path, body=None, token=None, key=None, params=None):
        r = httpx.request(method, URL + "/api" + path, json=body, params=params, headers={"Authorization": f"Bearer {token}"} if token else {"x-api-key": key} if key else {}, timeout=60)
        return r.status_code if r.is_error else r.json() if r.content else None

    def upload(link=None, token=None):
        r = httpx.post(URL + "/api/assets", headers={"Authorization": f"Bearer {token}"} if token else None, params={"key": link} if link else None, timeout=60,
                       files={"assetData": ("p.png", png(9, 100, uuid.uuid4().int % 255, 64 + uuid.uuid4().int % 90))}, data={"fileCreatedAt": "2023-05-01T10:00:00Z", "fileModifiedAt": "2023-05-01T10:00:00Z"})
        return r.json()["id"] if r.is_success else r.status_code

    api("POST", "/auth/admin-sign-up", {"email": "a@example.test", "name": "A", "password": password})
    a = api("POST", "/auth/login", {"email": "a@example.test", "password": password})
    t = a["accessToken"]
    api("POST", "/admin/users", {"email": "b@example.test", "name": "B", "password": password}, t)
    b = api("POST", "/auth/login", {"email": "b@example.test", "password": password})
    now = ["user.read", "album.create", "album.read", "album.update", "album.delete", "albumAsset.create", "albumAsset.delete", "albumUser.create", "asset.read", "asset.share",
           "sharedLink.create", "sharedLink.read", "sharedLink.delete"]
    k, more = (api("POST", "/api-keys", {"name": "x", "permissions": p}, t)["secret"] for p in (now, [*now, "sharedLink.update"]))
    main_ = api("POST", "/albums", {"albumName": "Lake", "assetIds": [upload(token=t)]}, key=k)["id"]
    inbox = api("POST", "/albums", {"albumName": "From Vera", "albumUsers": [{"userId": b["userId"], "role": "viewer"}]}, key=k)["id"]
    link = lambda album, up: api("POST", "/shared-links", {"type": "ALBUM", "albumId": album, "allowUpload": up, "allowDownload": True, "showMetadata": True}, key=k)
    see, add = link(main_, False), link(inbox, True)
    print("an empty album has a link:", isinstance(add, dict), "| upload to the album one may only see:", upload(see["key"]))
    photo = upload(add["key"])
    print("upload to the other one:", isinstance(photo, str))
    with psycopg.connect(DSN) as db:
        print("of the owner, there in the same moment:", db.execute('SELECT a."ownerId"=%s, a."createdAt"=x."createdAt", x."albumId"=%s FROM asset a JOIN album_asset x ON x."assetId"=a.id WHERE a.id=%s', (a["userId"], inbox, photo)).fetchall())
    print("change a link without the right:", api("PATCH", f"/shared-links/{add['id']}", {"allowUpload": False}, key=k))
    off = api("PATCH", f"/shared-links/{add['id']}", {"allowUpload": False}, key=more)
    print("with it:", off["allowUpload"], "| same address:", off["key"] == add["key"], "| the rest stays:", off["allowDownload"], off["showMetadata"], "| upload now:", upload(add["key"]))
    api("PATCH", f"/shared-links/{add['id']}", {"allowUpload": True}, key=more)
    print("on again:", isinstance(upload(add["key"]), str))
    print("into the main album:", api("PUT", f"/albums/{main_}/assets", {"ids": [photo]}, key=k))
    print("the other person sees the inbox:", [x["albumName"] for x in api("GET", "/albums", token=b["accessToken"], params={"isShared": "true"})], "| the owner's list:", sorted(x["albumName"] for x in api("GET", "/albums", key=k)))
    print("the inbox goes:", api("DELETE", f"/albums/{inbox}", key=k), "| the photo stays:", api("GET", f"/assets/{photo}", key=k)["isTrashed"] is False, "| its link:", upload(add["key"]))


main()
