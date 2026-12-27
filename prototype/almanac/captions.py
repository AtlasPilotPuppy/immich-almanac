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
LONGEST = {"occasion": 90, "photo": 60, "album": 230}   # words; a little more than asked for
WORN = re.compile(r"(?i)\b(captur(ed|es|ing)|unforgettable|breathtaking|stunning|nestled|vibrant|serene|picturesque|amidst|backdrop|testament|memories)\b")
STOCK = re.compile(r"(?i)\bnot a bad\b|\bcompet(e|es|ing|ition)\b|\b(steal|steals|stole|stealing) the (\w+ )?show\b|\bput(s|ting)? on (\w+ ){0,3}show\b|\btop billing\b|\bunderdressed\b|"
                   r"\b(doing|did|do) (its|their) best\b")  # funny once, not on every page
# What an album may never leave out when one of its occasions tells of it. Each row: words for the same thing.
MILESTONES = [r"havan|puja|pooja", r"mehndi|mehendi|henna", r"will you marry|proposal|engagement|engaged|big question", r"birthday", r"graduat\w+", r"baptism|christening"]
PRONOUNS = re.compile(r"(?i)\b(he|she|him|his|her|hers|himself|herself)\b")
VOICES = PROMPTS["voices"]  # key -> {name, about, prompt}
# Words that may begin with a capital without naming anything.
PLAIN = set("""i a an the and or of on in at by to from with for after before during between near above below under over into onto up down
monday tuesday wednesday thursday friday saturday sunday january february march april may june july august september october november december
spring summer autumn fall winter morning afternoon evening night christmas suv rv atv tv dj qr gps ok diy bbq""".split())
OF = r"(?:e?an|i?an|ian|n|ese|ish|i|er|s)"  # Chilean, Canadian, Japanese, Nepali, Icelander: another form of a name on the card


def version(kind: str, voice: str) -> str:
    """Changes with every word a writer is told, apart from the facts. voice: its prompt."""
    return hashlib.sha256("\0".join([PROMPTS["rules"], PROMPTS["people_named"], PROMPTS["people_coded"], PROMPTS[kind], voice]).encode()).hexdigest()[:8]


def request(kind: str, card: dict, image: bytes | None = None, fault: str | None = None, voice: str = VOICES["plain"]["prompt"], names: bool = False) -> Request:
    """voice: the prompt of a voice. names: the card has first names, not P1 and P2."""
    lines = [PROMPTS["rules"].strip(), PROMPTS["people_named" if names else "people_coded"], "YOUR VOICE", voice.strip(), PROMPTS[kind].strip()]
    fixed, lines = lines, ["FACTS"]  # what is the same for every caption in this voice comes first: providers charge little for it
    for grade in GRADES:
        lines += [f"{grade.upper()}: {x}" for x in card.get(grade, ())]
    if card.get("written"):
        lines += ["CAPTIONS ALREADY WRITTEN, in time order" if kind == "album" else "THE OCCASION'S CAPTION", *card["written"]]
    if fault:
        lines.append(f"Your last answer was refused: {fault}. Write it again without that.")
    text = {"type": "string"}
    props = {"title": text, "text": text} if kind == "album" else {"caption": text}
    return Request(kind, "\n".join(fixed), {"type": "object", "properties": props, "required": list(props), "additionalProperties": False},
                   (image,) if image else (), max_tokens=1500, about="\n".join(lines))


def words(answer: dict) -> str:
    return " ".join(answer.get(k, "") for k in ("title", "text", "caption")).strip()


def _flat(text) -> str:
    """Lower case without accents, so that a name counts however it is spelled."""
    return "".join(c for c in unicodedata.normalize("NFKD", str(text).casefold()) if not unicodedata.combining(c))


def _known(word: str, known: set[str]) -> bool:
    """On the card, also as another form of the same name: Himalayan for Himalayas."""
    return word in known or len(word) >= 7 and any(k[:-1] == word[:-1] for k in known if len(k) == len(word)) or len(word) >= 5 and any(
        len(k) >= 4 and re.fullmatch(f"(?:{re.escape(k.rstrip('aeiou'))}|{re.escape(k.rstrip('aeiouy'))}){OF}", word) for k in known if k[:3] == word[:3])


def problems(kind: str, card: dict, answer: dict) -> list[str]:
    """What a person should look at in this text. None of it hides the text: see must_fix."""
    text, out = words(answer), []
    facts = " ".join(x for g in GRADES[:3] for x in card.get(g, ())) + " " + " ".join(card.get("written", ()))
    true = " ".join(card.get("true", ()))  # right, though no writer was told it: the state a town is in
    known = set(re.findall(r"\w+", _flat(facts + " " + true))) - {_flat(n) for n in card.get("doubtful", ())}  # a flag stays, whoever repeats the name
    if not text:
        return ["empty"]
    limit = LONGEST[kind]
    if len(text.split()) > limit:
        out.append(f"longer than {limit} words")
    here = set(re.findall(r"\bP\d+\b", facts))
    if extra := set(re.findall(r"\bP\d+\b", text)) - here:
        out.append(f"people who are not in the facts: {', '.join(sorted(extra))}")
    if bad := WORN.search(text):
        out.append(f"the word '{bad[0]}'")
    if kind == "album":
        for m in MILESTONES:
            if (told := re.search(rf"(?i)\b({m})\b", " ".join(card.get("written", ())))) and not re.search(rf"(?i)\b({m})\b", text):
                out.append(f"the {told[0].casefold()} is missing, and it belongs in this album")
    if bad := STOCK.search(text):
        out.append(f"the stock joke '{bad[0]}': find one that belongs to this moment alone")
    if bad := PRONOUNS.search(text):
        out.append(f"the word '{bad[0]}': write the name, or turn the sentence")
    rest = re.sub(r"\bP\d+\b", " ", text)
    if odd := [n for n in re.findall(r"\d+(?:[.,:]\d+)*", rest) if n not in facts]:
        out.append(f"numbers that are not in the facts: {', '.join(odd[:3])}")
    # A name in the middle of a sentence must be on the card. At the start of one any word has a capital. Titles may be in title case.
    body = " ".join(answer.get(k, "") for k in ("text", "caption"))
    for part in re.split(r"(?<=[.!?:;])\s+|\n", re.sub(r"\bP\d+(?:'s|’s)?\b", "x", body)):
        for w in re.findall(r"[^\W\d_][\w’'-]*", part)[1:]:
            stem = re.sub(r"['’]s$", "", w)
            if stem[0].isupper() and _flat(stem) not in PLAIN and not all(_known(_flat(x), known) for x in re.findall(r"\w+", stem) if x[0].isupper()):
                out.append(f"the name '{stem}'")
    return list(dict.fromkeys(out))[:4]


def must_fix(found: list[str]) -> list[str]:
    """What is worth asking for once more. A name that is not in the facts may be something the writer knows of the place: only flagged."""
    return [x for x in found if not x.startswith("the name ")]


def doubtful(found: list[str]) -> list[str]:
    """The names among these flags, for the texts that build on this one."""
    return [x.removeprefix("the name '")[:-1] for x in found if x.startswith("the name ")]


def with_names(card: dict, people: dict[str, str]) -> dict:
    """The card as a writer sees it when names may be told."""
    return {k: [named(x, people) for x in v] if isinstance(v, list) else v for k, v in card.items()}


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
