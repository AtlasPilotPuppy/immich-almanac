"""Minimal Immich REST client. Endpoints are documented in docs/research/immich-api.md."""
from __future__ import annotations

import httpx


class ImmichAPI:
    def __init__(self, base_url: str, api_key: str | None = None, transport: httpx.BaseTransport | None = None):
        api_key = (api_key or "").strip()
        # A bad header value is quoted back in the HTTP library's error, so reject it here unechoed.
        if not all("!" <= c <= "~" for c in api_key):
            raise ValueError("the Immich API key contains spaces or non-printable characters")
        headers = {"x-api-key": api_key} if api_key else {}
        self.client = httpx.Client(base_url=base_url.rstrip("/") + "/api", headers=headers,
                                   timeout=60, transport=transport)

    def _call(self, method: str, path: str, **kwargs):
        r = self.client.request(method, path, **kwargs)
        r.raise_for_status()
        return r.json() if r.content else None

    def version(self) -> str:
        v = self._call("GET", "/server/version")
        return f"{v['major']}.{v['minor']}.{v['patch']}"

    def me(self) -> str:
        return self._call("GET", "/users/me")["id"]

    def asset(self, asset: str) -> dict:
        return self._call("GET", f"/assets/{asset}")

    def create_stack(self, ids: list[str]) -> str:
        """The first one is on top."""
        return self._call("POST", "/stacks", json={"assetIds": ids})["id"]

    def stack(self, stack: str) -> dict:
        return self._call("GET", f"/stacks/{stack}")

    def delete_stack(self, stack: str) -> None:
        """Takes it apart. The photos stay."""
        self._call("DELETE", f"/stacks/{stack}")

    def my_albums(self) -> list[dict]:
        return self._call("GET", "/albums", params={"isOwned": "true"})

    def create_album(self, name: str, description: str, share_with: list[str]) -> str:
        return self._call("POST", "/albums", json={"albumName": name, "description": description, "albumUsers": [
            {"userId": u, "role": "editor"} for u in share_with]})["id"]

    def add_assets(self, album: str, ids: list[str]) -> dict[str, str]:
        """{asset: why} for those Immich did not add. Already being there is fine."""
        out = {}
        for a in range(0, len(ids), 500):
            for x in self._call("PUT", f"/albums/{album}/assets", json={"ids": ids[a:a + 500]}):
                if not x["success"] and x.get("error") != "duplicate":
                    out[x["id"]] = x.get("error") or "refused"
        return out

    def album_assets(self, album: str) -> set[str]:
        ids, page = set(), 1
        while page:
            found = self._call("POST", "/search/metadata", json={"albumIds": [album], "page": page, "size": 1000})["assets"]
            ids |= {a["id"] for a in found["items"]}
            page = int(found["nextPage"]) if found.get("nextPage") else None
        return ids

    def album(self, album: str) -> dict:
        return self._call("GET", f"/albums/{album}")

    def reactions(self, album: str) -> list[int]:
        """[comments, likes]"""
        s = self._call("GET", "/activities/statistics", params={"albumId": album})
        return [s["comments"], s.get("likes", 0)]

    def delete_album(self, album: str) -> None:
        self._call("DELETE", f"/albums/{album}")
