"""Probe: does Immich serve rows written by SQL, to both the REST API and the sync stream?

Runs ONLY against the throwaway "immich_probe" instance, using synthetic users and images.
Env: PROBE_URL, PROBE_DSN, PROBE_PASSWORD.
"""
import json
import os
import struct
import uuid
import zlib

import httpx
import psycopg
from psycopg.types.json import Jsonb

URL, DSN, PASSWORD = os.environ["PROBE_URL"], os.environ["PROBE_DSN"], os.environ["PROBE_PASSWORD"]
EMAIL = "probe@example.test"


def png(r, g, b, size=64):
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    rows = b"".join(b"\x00" + bytes((r, g, b)) * size for _ in range(size))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def sync(api, types):
    r = api.post("/sync/stream", json={"types": types})
    r.raise_for_status()
    return [json.loads(line) for line in r.text.splitlines() if line]


def main():
    assert psycopg.conninfo.conninfo_to_dict(DSN)["dbname"] == "immich_probe", "probe database only"
    api = httpx.Client(base_url=URL + "/api", timeout=60)
    api.post("/auth/admin-sign-up", json={"email": EMAIL, "name": "Probe", "password": PASSWORD})
    r = api.post("/auth/login", json={"email": EMAIL, "password": PASSWORD})
    r.raise_for_status()
    api.headers["Authorization"] = f"Bearer {r.json()['accessToken']}"

    ids = []
    for i in range(3):
        r = api.post("/assets", files={"assetData": (f"p{i}.png", png(60 * i, 100, uuid.uuid4().int % 255))},
                     data={"fileCreatedAt": f"2023-05-01T10:00:0{i}Z", "fileModifiedAt": f"2023-05-01T10:00:0{i}Z"})
        r.raise_for_status()
        ids.append(r.json()["id"])

    types = ["AssetsV2", "AssetExifsV1", "StacksV1", "AlbumsV2", "AlbumUsersV1", "AlbumToAssetsV1",
             "MemoriesV1", "MemoryToAssetsV1"]
    first = sync(api, types)
    api.post("/sync/ack", json={"acks": list({e["type"]: e["ack"] for e in first}.values())}).raise_for_status()

    with psycopg.connect(DSN, autocommit=True) as db:
        owner = db.execute('SELECT "ownerId" FROM asset WHERE id=%s', (ids[0],)).fetchone()[0]
        with db.transaction():  # one short transaction per logical change
            stack = db.execute('INSERT INTO stack ("ownerId","primaryAssetId") VALUES (%s,%s) RETURNING id',
                               (owner, ids[0])).fetchone()[0]
            db.execute('UPDATE asset SET "stackId"=%s WHERE id=ANY(%s::uuid[])', (stack, ids[:2]))
        with db.transaction():
            album = db.execute('INSERT INTO album ("albumName",description,"albumThumbnailAssetId") '
                               "VALUES ('Probe album','', %s) RETURNING id", (ids[0],)).fetchone()[0]
            db.execute('INSERT INTO album_user ("albumId","userId",role) VALUES (%s,%s,\'owner\')', (album, owner))
            for a in ids:
                db.execute('INSERT INTO album_asset ("albumId","assetId") VALUES (%s,%s)', (album, a))
        with db.transaction():
            db.execute('UPDATE asset_exif SET rating=4, "lockedProperties"='
                       'array(SELECT DISTINCT unnest(coalesce("lockedProperties", \'{}\') || ARRAY[\'rating\']::varchar[])) '
                       'WHERE "assetId"=%s', (ids[0],))
        with db.transaction():
            memory = db.execute('INSERT INTO memory ("ownerId",type,data,"memoryAt") '
                                "VALUES (%s,'on_this_day',%s,'2023-05-01') RETURNING id",
                                (owner, Jsonb({"year": 2023}))).fetchone()[0]
            db.execute('INSERT INTO memory_asset ("memoriesId","assetId") VALUES (%s,%s)', (memory, ids[2]))

    results = {}
    got = api.get(f"/stacks/{stack}").json()
    results["api stack has 2 assets"] = len(got.get("assets", [])) == 2
    got = api.get(f"/albums/{album}").json()
    results["api album has 3 assets"] = got.get("assetCount") == 3
    got = api.get(f"/assets/{ids[0]}").json()
    results["api rating is 4"] = got.get("exifInfo", {}).get("rating") == 4
    results["api memory listed"] = any(m["id"] == str(memory) for m in api.get("/memories").json())

    delta = sync(api, types)
    seen = sorted({e["type"] for e in delta})
    results["sync delivers stack"] = any(e["data"].get("id") == str(stack) for e in delta)
    results["sync delivers album"] = any(e["data"].get("id") == str(album) for e in delta)
    results["sync delivers memory"] = any(e["data"].get("id") == str(memory) for e in delta)
    results["sync delivers rating"] = any(e["data"].get("rating") == 4 for e in delta)

    with psycopg.connect(DSN, autocommit=True) as db:
        with db.transaction():
            db.execute("UPDATE asset SET visibility='archive' WHERE id=%s", (ids[2],))
    delta = sync(api, types)
    results["sync delivers archive"] = any(e["data"].get("id") == ids[2] and e["data"].get("visibility") == "archive"
                                           for e in delta)

    with psycopg.connect(DSN, autocommit=True) as db:  # undo must reach clients as deletions
        api.post("/sync/ack", json={"acks": list({e["type"]: e["ack"] for e in delta}.values())}).raise_for_status()
        with db.transaction():
            db.execute('UPDATE asset SET "stackId"=NULL WHERE "stackId"=%s', (stack,))
            db.execute("DELETE FROM stack WHERE id=%s", (stack,))
            db.execute("DELETE FROM album WHERE id=%s", (album,))
    delta = sync(api, types)
    deletes = [e for e in delta if "Delete" in e["type"]]
    results["sync delivers stack delete"] = any(e["data"].get("stackId") == str(stack) for e in deletes)
    results["sync delivers album delete"] = any(e["data"].get("albumId") == str(album) for e in deletes)

    for name, ok in results.items():
        print("PASS" if ok else "FAIL", name)
    print("sync event types after writes:", seen)


if __name__ == "__main__":
    main()
