"""Every model call goes through Gateway: consent, cache, budget, schema validation."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from collections.abc import Mapping
from typing import Protocol
from uuid import UUID

import jsonschema
import psycopg

from almanac import instance
from almanac.config import ModelSpec, Settings, cloud_allowed
from almanac.jobs import NotReady
from almanac.ledger import Ledger


class ConsentDenied(RuntimeError):
    pass


class InvalidModelOutput(RuntimeError):
    pass


class RequestRejected(RuntimeError):
    """The provider refused the request, so nothing was billed."""


@dataclass(frozen=True)
class Request:
    tier: str
    prompt: str
    schema: dict
    images: tuple[bytes, ...] = ()
    max_tokens: int = 500
    questions: tuple[dict, ...] = ()  # for a decision model: it answers {name: number} instead of text
    about: str = ""                   # what differs from one request to the next. It is sent last, so that providers can reuse the rest

    @property
    def text(self) -> str:
        return f"{self.prompt}\n\n{self.about}" if self.about else self.prompt


@dataclass(frozen=True)
class Reply:
    text: str
    input_tokens: int
    output_tokens: int
    cost: float | None = None  # what the provider says it charged, if it does
    cached: int = 0            # of the input tokens, those it still knew
    written: int = 0           # and those it kept for the next request


class Provider(Protocol):
    def complete(self, model: ModelSpec, request: Request) -> Reply: ...


def cache_key(model: ModelSpec, r: Request) -> str:
    h = hashlib.sha256()
    for part in (model.provider, model.id, json.dumps(model.extra, sort_keys=True), r.tier, r.prompt, json.dumps(r.schema, sort_keys=True), str(r.max_tokens)):
        h.update(hashlib.sha256(part.encode()).digest())
    for image in r.images:
        h.update(hashlib.sha256(image).digest())
    if r.questions:
        h.update(json.dumps(r.questions, sort_keys=True).encode())
    if r.about:
        h.update(hashlib.sha256(r.about.encode()).digest())
    return h.hexdigest()


class Gateway:
    def __init__(self, settings: Settings, conn: psycopg.Connection, providers: Mapping[str, Provider], work: int | None = None, job: int | None = None):
        """work, job: the run and the job this is for, to be found again from what it cost."""
        self.settings, self.conn, self.providers, self.work, self.job = settings, conn, providers, work, job
        self.ledger = Ledger(conn)

    def _require_consent(self, owner_ids: list[UUID]) -> None:
        if not owner_ids:
            raise ConsentDenied("a model call must name whose data it carries")
        choices = dict(self.conn.execute(
            "SELECT owner_id, cloud_consent FROM almanac.user_setting WHERE owner_id = ANY(%s)",
            (owner_ids,)).fetchall())
        mode = instance.over(self.settings, self.conn).consent_mode  # as it is now, whatever the caller was started with
        for owner in owner_ids:
            if not cloud_allowed(mode, choices.get(owner)):
                raise ConsentDenied(f"user {owner} has not allowed cloud processing")

    def run(self, model: ModelSpec, request: Request, owner_ids: list[UUID]) -> dict:
        # Normalised first: a string id would miss a stored refusal and fall back to the default.
        owner_ids = [UUID(str(o)) for o in owner_ids]
        self._require_consent(owner_ids)  # before the cache: withdrawal applies at once
        key = cache_key(model, request)
        if (hit := self.ledger.cached(key)) is not None:
            return hit
        if model.provider not in self.providers:
            raise NotReady(f"no key for {model.provider}")
        # ~3 characters per token over-counts English, which is the safe direction.
        estimate_in = (len(request.prompt) + len(request.about) + 2 * len(json.dumps(request.schema)) + 2 * len(json.dumps(request.questions))) // 3 \
            + model.tokens_per_image * len(request.images)
        call = self.ledger.reserve(self.settings.budget_usd, model.cost(estimate_in, request.max_tokens),
                                   cache_key=key, tier=request.tier, model=model.id, owner_ids=owner_ids, work=self.work, job=self.job)
        try:
            reply = self.providers[model.provider].complete(model, request)
        except RequestRejected as e:
            self.ledger.settle(call, "failed", cost=0, problem=str(e))
            raise
        except BaseException:
            self.ledger.settle(call, "unknown")  # may have been billed: keep the reservation
            raise
        billed = model.cost(reply.input_tokens, reply.output_tokens, reply.cached, reply.written) if reply.cost is None else reply.cost
        usage = {"cost": billed,
                 "input_tokens": reply.input_tokens, "output_tokens": reply.output_tokens, "cached": reply.cached}
        try:
            data = json.loads(reply.text)
            jsonschema.validate(data, request.schema)
        except (json.JSONDecodeError, jsonschema.ValidationError) as e:
            self.ledger.settle(call, "failed", problem=f"unusable answer: {str(e).splitlines()[0]}", **usage)
            raise InvalidModelOutput(str(e).splitlines()[0]) from e
        self.ledger.settle(call, "ok", response=data, **usage)
        return data
