"""The calls Almanac makes for guests and readers, against a real Immich, with a key that may do only what Almanac asks for.
bash probe_albums.sh probe_guests"""
import io, os, sys
from pathlib import Path
import httpx
from PIL import Image
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "prototype"))
from almanac import vault  # noqa: E402
from almanac.source.api import ImmichAPI  # noqa: E402

BASE = os.environ["PROBE_URL"]
c = httpx.Client(base_url=BASE + "/api", timeout=60)
one = {"email": "a@example.com", "password": "probe-only-1", "name": "A"}
c.post("/auth/admin-sign-up", json=one).raise_for_status()
c.headers["authorization"] = "Bearer " + c.post("/auth/login", json={k: one[k] for k in ("email", "password")}).json()["accessToken"]
two = c.post("/admin/users", json={"email": "b@example.com", "password": "probe-only-2", "name": "B"}).raise_for_status().json()["id"]
key = lambda may: c.post("/api-keys", json={"name": "k", "permissions": sorted(may)}).raise_for_status().json()["secret"]
b = io.BytesIO(); Image.new("RGB", (64, 64), (90, 40, 90)).save(b, "JPEG")
photo = c.post("/assets", data={"deviceAssetId": "1", "deviceId": "p", "fileCreatedAt": "2026-01-01T00:00:00Z", "fileModifiedAt": "2026-01-01T00:00:00Z"}, files={"assetData": ("1.jpg", b.getvalue(), "image/jpeg")}).raise_for_status().json()["id"]
api, old = ImmichAPI(BASE, key(vault.ALBUMS | vault.LINKS)), ImmichAPI(BASE, key(vault.ALBUMS))
album = api.create_album("T", "", [two]); api.add_assets(album, [photo])
print("address:", repr(api.address()), "| mail:", api.email())
link = api.create_link(album, "Almanac: V (x)", True)
print("link:", sorted(k for k in link if k in ("id", "key", "allowUpload", "description")), link["allowUpload"], "| found again:", [x["description"] for x in api.links(album)] == ["Almanac: V (x)"])
print("a guest opens it:", httpx.get(f"{BASE}/api/shared-links/me", params={"key": link["key"]}).status_code)
api.remove_user(album, two)
print("people left:", len(api.album(album)["albumUsers"]))
for what, do in (("link", lambda: old.create_link(album, "x", False)), ("list", lambda: old.links(album)), ("remove", lambda: old.remove_user(album, two))):
    try: do(); print("old key may", what)
    except httpx.HTTPStatusError as e: print("old key,", what + ":", e.response.status_code)
api.delete_link(link["id"])
print("ended:", httpx.get(f"{BASE}/api/shared-links/me", params={"key": link["key"]}).status_code, len(api.links(album)))
