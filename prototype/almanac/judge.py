"""A decision model looks at what was written, and at what happened. It gives probabilities; the rules here turn them into a request to
write again, a flag for a person, or an order of importance. No database here: see almanac.worker."""
from __future__ import annotations

import re
import tomllib
from pathlib import Path

from almanac.captions import GRADES
from almanac.models import Request

ASK = tomllib.loads((Path(__file__).parents[2] / "contracts/prompts/judge.toml").read_text())
SURE = 0.6       # from here on a claim is called unsupported. On planted errors: 4 of 5 invented events, 3 of 5 wrong people, 1 in 13 false alarms
DULL = 1.0       # a quality below this is worth asking for once more


def sentences(answer: dict) -> list[str]:
    body = " ".join(answer.get(k, "") for k in ("text", "caption"))
    return [s for s in re.split(r"(?<=[.!?])[\"”’]?\s+", " ".join(body.split())) if s]


def _facts(card: dict) -> list[str]:
    return [f"{g.upper()}: {x}" for g in GRADES for x in card.get(g, ())]


def _request(tier: str, prompt: list[str], questions: list[dict], image: bytes | None = None) -> Request:
    names = [q["name"] for q in questions]
    return Request(tier, "\n".join(prompt), {"type": "object", "required": names, "additionalProperties": False,
                                             "properties": {n: {"type": "number"} for n in names}},
                   (image,) if image else (), max_tokens=0, questions=tuple(questions))


def about_text(kind: str, card: dict, answer: dict, image: bytes | None = None) -> Request:
    said = sentences(answer)
    prompt = [ASK["rules"].strip(), "FACTS", *_facts(card)]
    if card.get("written"):
        prompt += ["ALSO KNOWN, from captions that were checked before", *card["written"]]
    prompt += ["TEXT" + (f", titled {answer['title']}" if answer.get("title") else ""), *(f"{n}. {s}" for n, s in enumerate(said, 1))]
    yes = lambda name, text: {"type": "predicate", "name": name, "instructions": text}
    return _request("judge", prompt, [
        *(yes(f"s{n}", ASK["unsupported"].format(n=n, text=s)) for n, s in enumerate(said, 1)),
        yes("wrong_person", ASK["wrong_person"]), yes("missed", ASK["missed"]),
        {"type": "score", "name": "quality", "instructions": ASK["quality"]["ask"], "levels": [{"label": x} for x in ASK["quality"]["levels"]]}], image)


def faults(answer: dict, said: dict) -> list[str]:
    """What the judge is sure is wrong, in words that a writer and a person understand."""
    out = [f"not in the facts or the picture: “{s}”" for n, s in enumerate(sentences(answer), 1) if said.get(f"s{n}", 0) >= SURE]
    if said.get("wrong_person", 0) >= SURE:
        out.append("it may give something to the wrong person")
    if said.get("missed", 0) >= SURE:
        out.append("the event that mattered is not named")
    return out


def dull(said: dict) -> list[str]:
    return ["it would fit any photo: find what was special about this moment"] if said.get("quality", 9) < DULL else []


def better(new: tuple[dict, dict], old: tuple[dict, dict]) -> bool:
    """Whether the second try is worth keeping: fewer faults, or as few and better told. Each: (answer, what the judge said)."""
    a, b = len(faults(*new)), len(faults(*old))
    return a < b or a == b and new[1].get("quality", 0) > old[1].get("quality", 0)


def about_weight(occasions: list[tuple[dict, str]]) -> Request:
    """One question for each occasion of a trip, all seen together. occasions: (card, caption), in time order."""
    prompt = [ASK["weight"]["rules"].strip()]
    for n, (card, text) in enumerate(occasions, 1):
        told = [x.split(": ", 1)[1] for x in card.get("matched", ()) if x.startswith(("activity:", "place:"))]
        prompt.append(f"{n}. {'; '.join([*card.get('measured', ())[:1], *told])}. {text}")
    levels = [{"label": x} for x in ASK["weight"]["levels"]]
    return _request("weight", prompt, [{"type": "score", "name": f"o{n}", "instructions": ASK["weight"]["ask"].format(n=n), "levels": levels}
                                       for n in range(1, len(occasions) + 1)])
