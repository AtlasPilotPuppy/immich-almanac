"""Client for the OpenAI chat-completions format: Fireworks, OpenAI, and routers that speak it.

Provider details: docs/research/fireworks.md, docs/research/model-selection.md.
"""
from __future__ import annotations

import base64
import re
import json
import time

import httpx

from almanac.config import ModelSpec, ProviderSpec, env_secret
from almanac.models import Reply, Request, RequestRejected

# Only refusals made before any work is done. After a timeout or gateway error we may have been
# billed, so those fail the call and keep its reservation; the job queue retries with a new one.
RETRY = {429, 503}


class Chat:
    def __init__(self, spec: ProviderSpec, api_key: str, transport: httpx.BaseTransport | None = None,
                 retries: int = 4, sleep=time.sleep):
        api_key = api_key.strip()
        # A bad header value is quoted back in the HTTP library's error, so reject it here unechoed.
        if not api_key or not all("!" <= c <= "~" for c in api_key):
            raise ValueError("API key contains spaces or non-printable characters")
        self.spec = spec
        self.client = httpx.Client(transport=transport, timeout=120, headers={"Authorization": f"Bearer {api_key}"})
        self.retries, self.sleep = retries, sleep

    def questions(self, model: ModelSpec, request: Request) -> dict:
        content: list[dict] = [{"type": "input_text", "text": request.text}]
        content += [{"type": "input_image", "image_url": "data:image/jpeg;base64," + base64.b64encode(i).decode()} for i in request.images]
        return {"model": model.id, "input": [{"role": "user", "content": content}], "questions": list(request.questions)}

    @staticmethod
    def answers(data: dict) -> str:
        """{name: probability or score}. A question it refused is left out, so the reply fails the schema."""
        return json.dumps({a["name"]: a["probability"] if a["type"] == "predicate" else a["score"]
                           for a in data["answers"] if a["type"] in ("predicate", "score")})

    def body(self, model: ModelSpec, request: Request) -> dict:
        schema = json.dumps(request.schema, sort_keys=True)
        # The model should also be told the schema, or it may emit only whitespace (Fireworks).
        content: list[dict] = [{"type": "text", "text": f"{request.prompt}\nReply with JSON matching this schema:\n{schema}"}]
        marked = {}
        if request.about:
            if self.spec.marks_cache:
                content[0]["prompt_cache_breakpoint"], marked = {"mode": "explicit"}, {"prompt_cache_options": {"mode": "explicit"}}
            content.append({"type": "text", "text": request.about})
        for image in request.images:
            mime = "image/png" if image.startswith(b"\x89PNG") else "image/jpeg"
            url = f"data:{mime};base64," + base64.b64encode(image).decode()
            content.append({"type": "image_url", "image_url": {"url": url}})
        return {"model": model.id, self.spec.max_tokens_field: request.max_tokens,
                "messages": [{"role": "user", "content": content}],
                "response_format": {"type": "json_schema", "json_schema": {
                    "name": request.tier, "strict": True, "schema": request.schema}},
                **marked, **self.spec.extra, **model.extra}

    def complete(self, model: ModelSpec, request: Request) -> Reply:
        asks = bool(request.questions)
        body = self.questions(model, request) if asks else self.body(model, request)
        for attempt in range(self.retries + 1):
            r = self.client.post(self.spec.decisions_url if asks else self.spec.url, json=body)
            if r.status_code not in RETRY or attempt == self.retries:
                break
            try:
                wait = float(r.headers["retry-after"])
            except (KeyError, ValueError):
                wait = 2.0 ** attempt
            self.sleep(min(wait, 60))
        if 400 <= r.status_code < 500 and r.status_code != 408:  # a timeout may have been billed
            raise RequestRejected(f"{model.provider} returned {r.status_code}{_why(r)}")
        r.raise_for_status()
        data = r.json()
        usage = data["usage"]
        parts = usage.get("prompt_tokens_details") or usage.get("input_tokens_details") or {}
        known, kept = parts.get("cached_tokens") or 0, parts.get("cache_write_tokens") or 0
        if asks:
            return Reply(self.answers(data), usage["input_tokens"], usage["output_tokens"], cached=known, written=kept)
        cost = usage.get("cost")  # routers report what they charged, since they choose the model
        return Reply(data["choices"][0]["message"]["content"], usage["prompt_tokens"], usage["completion_tokens"],
                     float(cost) if isinstance(cost, (int, float)) and cost >= 0 else None, known, kept)


def _why(r) -> str:
    """What the provider says of a refusal, without anything that looks like a key."""
    try:
        said = r.json().get("error") or {}
        said = said if isinstance(said, dict) else {"message": str(said)}
        text = ", ".join(str(said[k]) for k in ("code", "type", "message") if said.get(k))
    except (ValueError, AttributeError):
        return ""
    return ": " + re.sub(r"\S*(?:[a-z]{2}[-_][\w*-]{12,}|\*{4,})\S*", "[...]", text)[:300] if text else ""


def connect(settings) -> dict[str, Chat]:
    """A client for every provider the routes need. Fails here, not halfway, when a key is missing."""
    used = {m for r in settings.routes.values() for m in r.models} | {m for v in settings.writers.values() for m in v} | ({settings.judge} if settings.judge else set()) | set(settings.critics) | set(settings.scorers)
    needed = {settings.models[m].provider for m in used}
    return {name: Chat(settings.providers[name], env_secret(settings.providers[name].key_env)) for name in sorted(needed)}
