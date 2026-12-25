"""Fireworks chat-completions client. API details: docs/research/fireworks.md."""
from __future__ import annotations

import base64
import time

import httpx

from almanac.models import ModelSpec, Reply, Request, RequestRejected

BASE_URL = "https://api.fireworks.ai/inference/v1"


class Fireworks:
    def __init__(self, api_key: str, transport: httpx.BaseTransport | None = None,
                 retries: int = 4, sleep=time.sleep):
        self.client = httpx.Client(base_url=BASE_URL, transport=transport, timeout=120,
                                   headers={"Authorization": f"Bearer {api_key}"})
        self.retries, self.sleep = retries, sleep

    def complete(self, model: ModelSpec, request: Request) -> Reply:
        content: list[dict] = [{"type": "text", "text": request.prompt}]
        for image in request.images:
            url = "data:image/jpeg;base64," + base64.b64encode(image).decode()
            content.append({"type": "image_url", "image_url": {"url": url}})
        body = {"model": model.id, "max_tokens": request.max_tokens, "temperature": 0,
                "messages": [{"role": "user", "content": content}],
                "response_format": {"type": "json_schema",
                                    "json_schema": {"name": request.tier, "schema": request.schema}}}
        for attempt in range(self.retries + 1):
            r = self.client.post("/chat/completions", json=body)
            if r.status_code not in (429, 503) or attempt == self.retries:
                break
            try:
                wait = float(r.headers["retry-after"])
            except (KeyError, ValueError):
                wait = 2.0 ** attempt
            self.sleep(min(wait, 60))
        if 400 <= r.status_code < 500:
            raise RequestRejected(f"Fireworks returned {r.status_code}")
        r.raise_for_status()
        data = r.json()
        return Reply(data["choices"][0]["message"]["content"], data["usage"]["prompt_tokens"],
                     data["usage"]["completion_tokens"])
