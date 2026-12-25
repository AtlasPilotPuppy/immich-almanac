"""One adapter per wire format. Each returns {question: {option_or_level: probability}} plus usage."""
from __future__ import annotations

import base64
import json
from dataclasses import dataclass

from benchkit.tasks import Item, Question


@dataclass(frozen=True)
class Arm:
    name: str
    wire: str          # openai_decisions | systemone | chat
    url: str
    key_env: str
    model: str
    usd_in: float      # per million tokens
    usd_out: float = 0.0
    images: bool = True
    extra: tuple = ()  # additional top-level body fields


def _data_url(image: bytes) -> str:
    return "data:image/jpeg;base64," + base64.b64encode(image).decode()


def body(arm: Arm, item: Item) -> dict:
    extra = dict(arm.extra)
    if arm.wire == "openai_decisions":
        content = [{"type": "input_text", "text": item.text}]
        content += [{"type": "input_image", "image_url": _data_url(i)} for i in item.images]
        questions = []
        for q in item.questions:
            if q.kind == "multi":  # one yes/no question per option, all in the same request
                questions += [{"type": "predicate", "name": f"{q.name}.{v}", "instructions": f"{q.instructions} "
                               f"Is this one of them: {d}?"} for v, d in q.options]
                continue
            entry = {"type": "choice" if q.kind == "choice" else "score", "name": q.name,
                     "instructions": q.instructions}
            if q.kind == "choice":
                entry["choices"] = [{"value": v, "description": d} for v, d in q.options]
            else:
                entry["levels"] = [{"label": level} for level in q.levels]
            questions.append(entry)
        payload = [{"role": "user", "content": content}] if item.images else item.text
        return {"model": arm.model, "input": payload, "questions": questions, **extra}
    if arm.wire == "systemone":
        state = [item.text] + [{"type": "image_url", "image_url": {"url": _data_url(i)}} for i in item.images]
        questions = {q.name: {"type": q.kind, "instructions": q.instructions,
                              "criteria": dict(q.options) if q.kind == "choice" else list(q.levels)}
                     for q in item.questions if q.kind != "multi"}
        questions |= {f"{q.name}.{v}": {"type": "noul", "instructions": f"{q.instructions} Is this one of them: {d}?"}
                      for q in item.questions if q.kind == "multi" for v, d in q.options}
        return {"model": arm.model, "state": state, "questions": questions, **extra}
    if arm.wire == "chat":
        lines, props = [item.text], {}
        for q in item.questions:
            if q.kind == "choice":
                lines.append(f"{q.name}: {q.instructions} Options: " + "; ".join(f"{v} = {d}" for v, d in q.options))
                props[q.name] = {"type": "string", "enum": [v for v, _ in q.options]}
            elif q.kind == "multi":
                lines.append(f"{q.name}: {q.instructions} List all that apply, or none. Options: "
                             + "; ".join(f"{v} = {d}" for v, d in q.options))
                props[q.name] = {"type": "array", "items": {"type": "string", "enum": [v for v, _ in q.options]}}
            else:
                lines.append(f"{q.name}: {q.instructions} Whole number from 0 ({q.levels[0]}) to 100 ({q.levels[-1]}).")
                props[q.name] = {"type": "integer"}
        schema = {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}
        lines.append("Reply only with JSON matching this schema: " + json.dumps(schema))
        content = [{"type": "text", "text": "\n".join(lines)}]
        content += [{"type": "image_url", "image_url": {"url": _data_url(i)}} for i in item.images]
        return {"model": arm.model, "messages": [{"role": "user", "content": content}],
                "response_format": {"type": "json_schema", "json_schema": {"name": "answer", "strict": True,
                                                                           "schema": schema}}, **extra}
    raise ValueError(arm.wire)


def _score_probs(q: Question, probabilities) -> dict:
    """Levels come back as indices or labels, depending on the vendor."""
    index = {label: str(i) for i, label in enumerate(q.levels)}
    return {index.get(str(k), str(k)): float(p) for k, p in probabilities}


def parse(arm: Arm, item: Item, data: dict) -> tuple[dict, int, int, float | None]:
    """Returns answers, input tokens, output tokens, and the provider's own cost if it reports one."""
    usage, answers = data.get("usage") or {}, {}
    if arm.wire == "chat":
        choice = data["choices"][0]
        if choice.get("finish_reason") == "length":
            raise ValueError("answer cut off")
        given = json.loads(choice["message"]["content"])
        for q in item.questions:
            value = given[q.name]
            if q.kind == "choice":
                if value not in dict(q.options):
                    raise ValueError("answer is not an option")
                answers[q.name] = {value: 1.0}
            elif q.kind == "multi":
                if not set(value) <= set(dict(q.options)):
                    raise ValueError("answer is not an option")
                answers[q.name] = {v: 1.0 for v in value}
            else:
                answers[q.name] = {"value": min(max(float(value), 0), 100) / 100}
        return answers, usage["prompt_tokens"], usage["completion_tokens"], usage.get("cost")
    raw = data["answers"]
    raw = raw if isinstance(raw, dict) else {a["name"]: a for a in raw}
    for q in item.questions:
        if q.kind == "multi":
            each = {v: raw[f"{q.name}.{v}"] for v, _ in q.options}
            answers[q.name] = {v: float(a.get("probability", a.get("noul", 0))) for v, a in each.items()}
            continue
        a = raw[q.name]
        if a["type"] == "refusal":
            answers[q.name] = None
            continue
        probs = a.get("probabilities")
        pairs = probs.items() if isinstance(probs, dict) else [(p["value"], p["probability"]) for p in probs or []]
        if q.kind == "choice":
            answers[q.name] = {str(k): float(p) for k, p in pairs} or {str(a["choice"]): 1.0}
        else:
            levels = _score_probs(q, pairs)
            mean = sum(int(k) * p for k, p in levels.items()) if levels else float(a["score"])
            answers[q.name] = {"value": mean / (len(q.levels) - 1)}
    return (answers, usage.get("input_tokens", usage.get("input_units", 0)),
            usage.get("output_tokens", usage.get("output_units", 0)), usage.get("cost"))
