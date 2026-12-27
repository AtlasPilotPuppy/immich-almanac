"""Does Immich see what almanac_rw writes into its database, and can that login do nothing else? bash probe_albums.sh probe_direct"""
import io, os, sys, uuid
from pathlib import Path
import httpx, psycopg
from PIL import Image
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "prototype"))
from almanac.source.direct import Direct  # noqa: E402

URL, DSN = os.environ["PROBE_URL"] + "/api", os.environ["PROBE_DSN"]
c = httpx.Client(base_url=URL, timeout=60)
one = {"email": "a@example.com", "password": "probe-only-1", "name": "A"}
c.post("/auth/admin-sign-up", json=one).raise_for_status()
login = c.post("/auth/login", json={k: one[k] for k in ("email", "password")}).json()
c.headers["authorization"] = f"Bearer {login['accessToken']}"
me = uuid.UUID(login["userId"])
ids = []
for n in range(2):
    b = io.BytesIO(); Image.new("RGB", (64, 64), (n * 90, 40, 90)).save(b, "JPEG")
    ids.append(c.post("/assets", data={"deviceAssetId": str(n), "deviceId": "p", "fileCreatedAt": "2026-01-01T00:00:00Z", "fileModifiedAt": "2026-01-01T00:00:00Z"}, files={"assetData": (f"{n}.jpg", b.getvalue(), "image/jpeg")}).raise_for_status().json()["id"])
person = c.post("/people", json={"name": "Old"}).raise_for_status().json()["id"]
with psycopg.connect(DSN, autocommit=True) as root:
    root.execute("DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='almanac_rw_probe') THEN DROP OWNED BY almanac_rw_probe; DROP ROLE almanac_rw_probe; END IF; END $$")
    root.execute("CREATE ROLE almanac_rw_probe")
    for line in (Path(__file__).resolve().parents[1] / "roles.sql").read_text().split(";"):
        line = "\n".join(x for x in line.split("\n") if not x.startswith("--")).strip()
        if line.startswith("GRANT"):
            root.execute(line.replace("almanac_ro, almanac_rw", "almanac_rw").replace("almanac_rw", "almanac_rw_probe"))
    for _ in range(100):  # Immich reads the files first
        if root.execute("SELECT count(*) FROM asset_exif").fetchone()[0] == 2: break
        import time; time.sleep(0.2)
    root.execute("SET ROLE almanac_rw_probe")
    d = Direct(root, me)
    t = d.tags(["Almanac/Quality/7", "Almanac/Print"])
    d.tag(t["Almanac/Quality/7"], ids); d.tag(t["Almanac/Print"], ids[:1]); d.rate(ids[:1], 5); d.name_person(person, "New")
    a = c.get(f"/assets/{ids[0]}").json()
    print("Immich shows:", a["exifInfo"]["rating"], sorted(x["value"] for x in a["tags"]), c.get(f"/people/{person}").json()["name"], "| all tags:", sorted(x["value"] for x in c.get("/tags").json()))
    print("found by tag:", len(c.post("/search/metadata", json={"tagIds": [t["Almanac/Quality/7"]]}).json()["assets"]["items"]), "| by a tag above:", len(c.post("/search/metadata", json={"tagIds": [next(x["id"] for x in c.get("/tags").json() if x["value"] == "Almanac")]}).json()["assets"]["items"]), "| by stars:", len(c.post("/search/metadata", json={"rating": 5}).json()["assets"]["items"]))
    d.tag(t["Almanac/Print"], ids[:1], on=False); d.rate(ids[:1], None)
    a = c.get(f"/assets/{ids[0]}").json()
    print("taken back:", a["exifInfo"]["rating"], sorted(x["value"] for x in a["tags"]))
    for q in ("DELETE FROM asset", "UPDATE asset SET visibility='locked'", "DELETE FROM album", "INSERT INTO album_user (\"albumId\",\"userId\") VALUES (gen_random_uuid(), gen_random_uuid())", 'SELECT password FROM "user"', 'SELECT email FROM "user"',
              "SELECT key FROM shared_link", "SELECT * FROM api_key", "SELECT * FROM system_metadata", "UPDATE asset_exif SET description='x'", "DELETE FROM person", "DELETE FROM tag"):
        try:
            root.execute(q); print("MAY", q)
        except psycopg.errors.InsufficientPrivilege:
            pass
    print("everything else refused")
    root.execute("RESET ROLE"); root.execute("DROP OWNED BY almanac_rw_probe"); root.execute("DROP ROLE almanac_rw_probe")
