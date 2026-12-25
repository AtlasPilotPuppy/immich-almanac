"""Fireworks chat-completions client. API details: docs/research/fireworks.md."""
from __future__ import annotations

import base64
import json
import time

import httpx

from almanac.models import ModelSpec, Reply, Request, RequestRejected

BASE_URL = "https://api.fireworks.ai/inference/v1"
# Only refusals made before any work is done. After a timeout or gateway error we may have been
# billed, so those fail the call and keep its reservation; the job queue retries with a new one.
RETRY = {429, 503}


class Fireworks:
    def __init__(self, api_key: str, transport: httpx.BaseTransport | None = None,
                 retries: int = 4, sleep=time.sleep):
        api_key = api_key.strip()
        # A bad header value is quoted back in the HTTP library's error, so reject it here unechoed.
        if not api_key or not all("!" <= c <= "~" for c in api_key):
            raise ValueError("API key contains spaces or non-printable characters")
        self.client = httpx.Client(base_url=BASE_URL, transport=transport, timeout=120,
                                   headers={"Authorization": f"Bearer {api_key}"})
        self.retries, self.sleep = retries, sleep

    def complete(self, model: ModelSpec, request: Request) -> Reply:
        schema = json.dumps(request.schema, sort_keys=True)
        # Fireworks: the model should also be told the schema, or it may emit only whitespace.
        content: list[dict] = [{"type": "text",
                                "text": f"{request.prompt}\nReply with JSON matching this schema:\n{schema}"}]
        for image in request.images:
            mime = "image/png" if image.startswith(b"\x89PNG") else "image/jpeg"
            url = f"data:{mime};base64," + base64.b64encode(image).decode()
            content.append({"type": "image_url", "image_url": {"url": url}})
        body = {"model": model.id, "max_tokens": request.max_tokens, "temperature": 0,
                # The default silently shrinks max_tokens instead of failing.
                "context_length_exceeded_behavior": "error",
                "messages": [{"role": "user", "content": content}],
                "response_format": {"type": "json_schema",
                                    "json_schema": {"name": request.tier, "schema": request.schema}}}
        for attempt in range(self.retries + 1):
            r = self.client.post("/chat/completions", json=body)
            if r.status_code not in RETRY or attempt == self.retries:
                break
            try:
                wait = float(r.headers["retry-after"])
            except (KeyError, ValueError):
                wait = 2.0 ** attempt
            self.sleep(min(wait, 60))
        if 400 <= r.status_code < 500 and r.status_code != 408:  # a timeout may have been billed
            raise RequestRejected(f"Fireworks returned {r.status_code}")
        r.raise_for_status()
        data = r.json()
        return Reply(data["choices"][0]["message"]["content"], data["usage"]["prompt_tokens"],
                     data["usage"]["completion_tokens"])
