"""What writers are asked, and the check of what they wrote. No database here: see Pipeline.compose and almanac.worker.

A card is {"measured": [...], "confirmed": [...], "matched": [...], "hints": [...]}: lines of plain text with people as P1, P2.
"""
from __future__ import annotations

import hashlib
import re
import tomllib
import unicodedata
from pathlib import Path

from almanac.models import Request

PROMPTS = tomllib.loads((Path(__file__).parents[2] / "contracts/prompts/captions.toml").read_text())
GRADES = ("confirmed", "measured", "matched", "hints")
LONGEST = {"occasion": 45, "photo": 30, "album": 140}   # words; a little more than asked for
BANNED = re.compile(r"(?i)\b(captur\w+|memor(y|ies)|adventur\w+|breathtaking|stunning|nestled|vibrant|serene|picturesque|unforgettable|"
                    r"embrac\w+|amidst|backdrop|testament)\b")
PRONOUNS = re.compile(r"(?i)\b(he|she|him|his|her|hers|himself|herself)\b")
VERSION = {k: hashlib.sha256((PROMPTS["rules"] + PROMPTS[k]).encode()).hexdigest()[:8] for k in ("occasion", "photo", "album")}  # another prompt: written again
# Words that may begin with a capital without naming anything.
PLAIN = set("""i a an the and or of on in at by to from with for after before during between near above below under over into onto up down
monday tuesday wednesday thursday friday saturday sunday january february march april may june july august september october november december
spring summer autumn fall winter morning afternoon evening night christmas""".split())


def request(kind: str, card: dict, image: bytes | None = None, fault: str | None = None) -> Request:
    lines = [PROMPTS["rules"].strip(), PROMPTS[kind].strip(), "FACTS"]
    for grade in GRADES:
        lines += [f"{grade.upper()}: {x}" for x in card.get(grade, ())]
    if card.get("written"):
        lines += ["CAPTIONS ALREADY WRITTEN, in time order" if kind == "album" else "THE OCCASION'S CAPTION", *card["written"]]
    if fault:
        lines.append(f"Your last answer was refused: {fault}. Write it again without that.")
    text = {"type": "string"}
    props = {"title": text, "text": text} if kind == "album" else {"caption": text}
    return Request(kind, "\n".join(lines), {"type": "object", "properties": props, "required": list(props), "additionalProperties": False},
                   (image,) if image else (), max_tokens=3000)


def words(answer: dict) -> str:
    return " ".join(answer.get(k, "") for k in ("title", "text", "caption")).strip()


def _flat(text) -> str:
    """Lower case without accents, so that a name counts however it is spelled."""
    return "".join(c for c in unicodedata.normalize("NFKD", str(text).casefold()) if not unicodedata.combining(c))


def problems(kind: str, card: dict, answer: dict) -> list[str]:
    """What in this text is not on the card. Empty: accepted."""
    text, out = words(answer), []
    facts = " ".join(x for g in GRADES[:3] for x in card.get(g, ())) + " " + " ".join(card.get("written", ()))
    known = set(re.findall(r"\w+", _flat(facts)))
    if not text:
        return ["empty"]
    limit = LONGEST[kind]
    if len(text.split()) > limit:
        out.append(f"longer than {limit} words")
    here = set(re.findall(r"\bP\d+\b", facts))
    if extra := set(re.findall(r"\bP\d+\b", text)) - here:
        out.append(f"people who are not in the facts: {', '.join(sorted(extra))}")
    if bad := BANNED.search(text):
        out.append(f"the word '{bad[0]}'")
    if bad := PRONOUNS.search(text):
        out.append(f"the word '{bad[0]}': write P1 or P2, or turn the sentence")
    rest = re.sub(r"\bP\d+\b", " ", text)
    if odd := [n for n in re.findall(r"\d+(?:[.,:]\d+)*", rest) if n not in facts]:
        out.append(f"numbers that are not in the facts: {', '.join(odd[:3])}")
    # A name in the middle of a sentence must be on the card. At the start of one any word has a capital. Titles may be in title case.
    body = " ".join(answer.get(k, "") for k in ("text", "caption"))
    for part in re.split(r"(?<=[.!?:;])\s+|\n", re.sub(r"\bP\d+(?:'s|’s)?\b", "x", body)):
        for w in re.findall(r"[^\W\d_][\w’'-]*", part)[1:]:
            stem = re.sub(r"['’]s$", "", w)
            if stem[0].isupper() and _flat(stem) not in PLAIN and not set(re.findall(r"\w+", _flat(stem))) <= known:
                out.append(f"the name '{stem}'")
    return list(dict.fromkeys(out))[:4]


def standing(conn, sheets: list[dict]) -> list[bool]:
    """For each {moment: sheet hash}: does the go-ahead for every one of exactly these sheets still hold?"""
    ids = sorted({m for s in sheets for m in s})
    now = dict(conn.execute("SELECT id, sheet_sha FROM almanac.moment WHERE id = ANY(%s) AND upload='allowed' AND allowed_sha = sheet_sha", (ids,)).fetchall())
    return [bool(s) and all(now.get(m) == sha for m, sha in s.items()) for s in sheets]


def named(text: str, people: dict[str, str]) -> str:
    """Names in place of P1, P2. Done on this server, after everything else."""
    return re.sub(r"\bP\d+\b", lambda m: people.get(m[0], "somebody"), text)


def plain(card: dict) -> str:
    """The caption without a writer: where and when."""
    return card.get("plain", "")
