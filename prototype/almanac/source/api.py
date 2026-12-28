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

    def email(self) -> str:
        return self._call("GET", "/users/me")["email"]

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

    def create_album(self, name: str, description: str, share_with: list[str], role: str = "editor") -> str:
        return self._call("POST", "/albums", json={"albumName": name, "description": description, "albumUsers": [
            {"userId": u, "role": role} for u in share_with]})["id"]

    def add_users(self, album: str, users: list[str]) -> None:
        self._call("PUT", f"/albums/{album}/users", json={"albumUsers": [{"userId": u, "role": "editor"} for u in users]})

    def remove_user(self, album: str, user: str) -> None:
        self._call("DELETE", f"/albums/{album}/user/{user}")

    def address(self) -> str:
        """Where people open this Immich from outside, as its admin set it; empty if nobody did."""
        return (self._call("GET", "/server/config").get("externalDomain") or "").rstrip("/")

    def links(self, album: str) -> list[dict]:
        return self._call("GET", "/shared-links", params={"albumId": album})

    def create_link(self, album: str, about: str, upload: bool) -> dict:
        """Opens this album for whoever has the address, until it is deleted. about: only its owner sees that."""
        return self._call("POST", "/shared-links", json={"type": "ALBUM", "albumId": album, "description": about, "allowUpload": upload, "allowDownload": True, "showMetadata": True})

    def open_link(self, link: str, upload: bool) -> None:
        """Whether photos can be added through it. Its address and everything else stay."""
        self._call("PATCH", f"/shared-links/{link}", json={"allowUpload": upload})

    def delete_link(self, link: str) -> None:
        self._call("DELETE", f"/shared-links/{link}")

    def add_assets(self, album: str, ids: list[str]) -> dict[str, str]:
        """{asset: why} for those Immich did not add. Already being there is fine."""
        out = {}
        for a in range(0, len(ids), 500):
            for x in self._call("PUT", f"/albums/{album}/assets", json={"ids": ids[a:a + 500]}):
                if not x["success"] and x.get("error") != "duplicate":
                    out[x["id"]] = x.get("error") or "refused"
        return out

    def remove_assets(self, album: str, ids: list[str]) -> None:
        """Takes photos out of an album. The photos themselves stay."""
        for a in range(0, len(ids), 500):
            self._call("DELETE", f"/albums/{album}/assets", json={"ids": ids[a:a + 500]})

    def update_album(self, album: str, title: str | None = None, description: str | None = None) -> None:
        self._call("PATCH", f"/albums/{album}", json={k: v for k, v in (("albumName", title), ("description", description)) if v is not None})

    def name_person(self, person: str, name: str) -> None:
        self._call("PUT", f"/people/{person}", json={"name": name})

    def make_person(self, name: str) -> str:
        return self._call("POST", "/people", json={"name": name})["id"]

    def faces(self, asset: str) -> dict[str, str | None]:
        """{face on this photo: who it is, or None}."""
        return {f["id"]: f["person"] and f["person"]["id"] for f in self._call("GET", "/faces", params={"id": asset})}

    def give_face(self, face: str, person: str) -> None:
        self._call("PUT", f"/faces/{person}", json={"id": face})

    def rate(self, ids: list[str], stars: int | None) -> None:
        """1 to 5, or None for no stars. Immich writes them into an XMP file beside the photo; the photo's own file stays as it is."""
        for a in range(0, len(ids), 500):
            self._call("PATCH", "/assets", json={"ids": ids[a:a + 500], "rating": stars})

    def describe(self, asset: str, text: str) -> None:
        """The description of one photo. Immich writes it into an XMP file too."""
        self._call("PATCH", f"/assets/{asset}", json={"description": text})

    def tags(self, names: list[str]) -> dict[str, str]:
        """{name: id} of these tags, such as "Almanac/Quality/7", made where they are missing."""
        return {t["value"]: t["id"] for t in self._call("PUT", "/tags", json={"tags": names})} if names else {}

    def tag(self, tags: list[str], ids: list[str], on: bool = True) -> None:
        """All tags of a photo in one call. After each call Immich writes its file and reads it back later, and two of those at once lose tags."""
        for a in range(0, len(ids), 500):
            self._call("PUT" if on else "DELETE", "/tags/assets", json={"tagIds": tags, "assetIds": ids[a:a + 500]})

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
