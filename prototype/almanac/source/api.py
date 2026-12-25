"""Minimal Immich REST client. Endpoints are documented in docs/research/immich-api.md."""
from __future__ import annotations

import httpx


class ImmichAPI:
    def __init__(self, base_url: str, api_key: str | None = None, transport: httpx.BaseTransport | None = None):
        headers = {"x-api-key": api_key} if api_key else {}
        self.client = httpx.Client(base_url=base_url.rstrip("/") + "/api", headers=headers,
                                   timeout=30, transport=transport)

    def version(self) -> str:
        r = self.client.get("/server/version")
        r.raise_for_status()
        v = r.json()
        return f"{v['major']}.{v['minor']}.{v['patch']}"
