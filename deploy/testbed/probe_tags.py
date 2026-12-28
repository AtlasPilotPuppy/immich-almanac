"""Does Immich keep all tags of a photo? One call for each tag against all of them in one call. bash probe_albums.sh probe_tags"""
import io, os, sys, time
from pathlib import Path
import httpx
from PIL import Image
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "prototype"))
from almanac.source.api import ImmichAPI  # noqa: E402

URL, N = os.environ["PROBE_URL"], 150
c = httpx.Client(base_url=URL + "/api", timeout=60)
one = {"email": "a@example.com", "password": "probe-only-1", "name": "A"}
c.post("/auth/admin-sign-up", json=one).raise_for_status()
c.headers["authorization"] = "Bearer " + c.post("/auth/login", json={k: one[k] for k in ("email", "password")}).json()["accessToken"]
key = c.post("/api-keys", json={"name": "p", "permissions": ["tag.create", "tag.read", "tag.asset", "asset.read", "asset.update", "user.read", "server.about"]}).raise_for_status().json()["secret"]
ids = []
for n in range(3 * N):
    b = io.BytesIO(); Image.new("RGB", (32, 32), (n % 250, n // 250 * 90, 90)).save(b, "JPEG")
    ids.append(c.post("/assets", data={"deviceAssetId": str(n), "deviceId": "p", "fileCreatedAt": "2026-01-01T00:00:00Z", "fileModifiedAt": "2026-01-01T00:00:00Z"}, files={"assetData": (f"{n}.jpg", b.getvalue(), "image/jpeg")}).raise_for_status().json()["id"])


def quiet():
    """All queues empty twice in a row."""
    calm = 0
    for _ in range(120):
        jobs = c.get("/jobs").raise_for_status().json()
        busy = sum(q["jobCounts"][k] for q in jobs.values() for k in ("active", "waiting", "delayed"))
        calm = calm + 1 if not busy else 0
        if calm == 2:
            return
        time.sleep(0.5)
    print("still busy")


quiet()
api = ImmichAPI(URL, key)
names = [f"Almanac/{x}" for x in ("Quality/7", "Emotion/8", "Moment/3", "Score/8", "Print")]
tags = api.tags(names)
for how, photos, calls in (("one call for each tag, then stars", ids[:N], [[t] for t in tags.values()] + [5]), ("all in one call, then stars", ids[N:2 * N], [list(tags.values()), 5]),
                           ("stars, then all in one call", ids[2 * N:], [5, list(tags.values())])):
    for x in calls:
        api.rate(photos, x) if x == 5 else api.tag(x, photos)
    quiet()
    have = [c.get(f"/assets/{i}").json() for i in photos]
    print(f"{how}: {sum({t['value'] for t in h['tags']} >= set(names) for h in have)} of {N} photos have all their tags, {sum(h['exifInfo']['rating'] == 5 for h in have)} their stars")
