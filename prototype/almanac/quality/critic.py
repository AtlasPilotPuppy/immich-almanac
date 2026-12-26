"""A vision model's draft of a judgement: the same scale, dimensions, faults and strengths as a person gets, for the person to correct."""
from __future__ import annotations

import io
import re
import unicodedata

from PIL import Image, ImageOps

from almanac import quality
from almanac.models import Request

SIDE = 768       # pixels on the long side of what is sent
RULES = """You judge photographs the way a jury of experienced photographers does. Judge this one photo against all photographs ever taken, not against snapshots only.
Be strict. Most family photos are a 4, 5 or 6 overall. 7 is rare, 8 is one in a hundred, 9 and 10 you will hardly ever give. One serious flaw holds a photo at 4 or 5.
Use the whole scale for each dimension, and judge each by itself: a sharp photo can have dull light, a badly lit one a wonderful moment.
Do not praise. What the people mean to the family you cannot know; judge what the picture shows. A rare event well caught is worth more than an ordinary evening.
You see a small copy. Trust the MEASURED lines about sharpness, grain and exposure more than your eyes."""


SMALL = 512      # for the short question
SHORT = """You judge photographs like an experienced photo editor choosing for a family's album. Judge against all photographs, not snapshots only. Be strict: most family photos are 4, 5 or 6, 7 is rare, 8 is one in a hundred. One serious flaw holds a photo at 4 or 5."""


def picture(path, side: int = SIDE) -> bytes:
    """What is sent: small, and without anything the camera wrote into the file."""
    image = Image.open(path)
    image.draft("RGB", (side, side))  # a JPEG is made smaller while it is read, never below this size
    image = ImageOps.exif_transpose(image).convert("RGB")
    image.thumbnail((side, side), Image.Resampling.LANCZOS)
    clean, out = Image.new("RGB", image.size), io.BytesIO()
    clean.paste(image)
    clean.save(out, "JPEG", quality=88)
    return out.getvalue()


def request(image: bytes, measured: dict[str, list[str]], technical: float | None, about: str = "", names: list[str] = ()) -> Request:
    """about: when and where it was taken, names: who was recognised in it, both as far as its owner lets models know."""
    known = [f"{quality.DIMENSIONS[d]['name']}: {'. '.join(v)}" for d, v in measured.items()]
    if technical is not None:
        known.append(f"Craft alone, learned from what people think of sharpness, grain and exposure: {technical} of 10")
    lines = [RULES, "\nThe scale:", *(f"{n} = {x}" for n, x in quality.SCALE.items()),
             *(["\nABOUT THE PHOTO. It may tell what is going on: let it help with moment, story and subject, and never with the craft. A hint, not a fact, unless you see it:\n" + about] if about else []),
             *(["\nPEOPLE this family named and the server recognised here: " + ", ".join(names) + ". Somebody they know and care about, not a stranger: let it help with feeling only. Never write a name."] if names else []),
             "\nkind: what kind of photo it is. Options: " + "; ".join(f"{k} = {v['name']} (good means: {v['good']})" for k, v in quality.KINDS.items()),
             "\nThe dimensions. For each a score, and the marks that plainly apply, mostly none or one:"]
    props = {"why": {"type": "string"}, "kind": {"type": "string", "enum": list(quality.KINDS)}}
    for k, d in quality.DIMENSIONS.items():
        marks = {**d.get("strengths", {}), **d.get("faults", {})}
        lines.append(f"{k}: {d['name']}. 0 = {d['low']}. 10 = {d['high']}. Marks: " + "; ".join(f"{m} = {x}" for m, x in marks.items()))
        props[k] = {"type": "object", "additionalProperties": False, "required": ["score", "marks"], "properties": {
            "score": {"type": "integer", "enum": list(range(11))}, "marks": {"type": "array", "items": {"type": "string", "enum": list(marks)}}}}
    f = quality.FEELING
    lines.append(f"\nfeeling: a question of its own, not about quality. {f['ask']} A dark, crooked or blurred photo may have an 8, a flawless one a 2: do not let the craft pull it down, "
                 "nor the feeling lift the craft. Funny counts as much as moving, animals as much as people. " + " ".join(f"{n} = {x}." for n, x in f["scale"].items())
                 + "\nexpresses: one to three, only what plainly shows, the strongest first. nothing stands alone: "
                 + "; ".join(f"{k} = {v['name']}" for k, v in f["options"].items()))
    props["expresses"] = {"type": "array", "items": {"type": "string", "enum": list(f["options"])}}
    props["feeling"] = {"type": "integer", "enum": list(range(11))}
    props["score"] = {"type": "integer", "enum": list(range(11))}
    lines += ["\nscore: the photo as a whole. Moment and story weigh more than craft; it is not the average.",
              "why: at most 25 words, first what holds the photo back, then what lifts it.",
              "\nMEASURED on the full picture:", *(known or ["nothing"])]
    return Request("critic", "\n".join(lines), {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}, (image,), max_tokens=3000)


def short(image: bytes, measured: dict[str, list[str]], technical: float | None, about: str = "") -> Request:
    """Only what an album is chosen by: how good, what it means, and what kind. A fifth of the price of the long question. No names are sent.
    What is the same for every photo comes first."""
    f = quality.FEELING
    fixed = [SHORT, "score, the photo as a whole; moment and story weigh more than craft: " + " ".join(f"{n} = {x}." for n, x in quality.SCALE.items()),
             f"feeling, a separate question, not about quality: {f['ask']} A dark or blurred photo may have an 8, a flawless one a 2. " + " ".join(f"{n} = {x}." for n, x in f["scale"].items()),
             "expresses: the one or two that plainly show: " + ", ".join(f["options"]), "kind: " + "; ".join(f"{k} = {v['name']}" for k, v in quality.KINDS.items())]
    known = ". ".join(x for v in measured.values() for x in v) or "nothing"
    ten = {"type": "integer", "enum": list(range(11))}
    props = {"kind": {"type": "string", "enum": list(quality.KINDS)}, "expresses": {"type": "array", "items": {"type": "string", "enum": list(f["options"])}}, "feeling": ten, "score": ten}
    return Request("score", "\n".join(fixed), {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}, (image,), max_tokens=1500,
                   about=(f"Known: {about}\n" if about else "") + f"Measured: {known}" + ("" if technical is None else f"; craft {technical:.1f} of 10"))


def both(drafts: list[dict], kind: str) -> dict:
    """One score from the short answers of one or two models. kind: what the server took it for, unless they agree on something else."""
    said, mean = {d["kind"] for d in drafts}, lambda k: round(sum(d[k] for d in drafts) / len(drafts), 1)
    shows = [x for x in dict.fromkeys(drafts[0]["expresses"]) if x != "nothing" and all(x in d["expresses"] for d in drafts)] or drafts[0]["expresses"][:1]
    return {"kind": said.pop() if len(said) == 1 else kind, "score": mean("score"), "feeling": mean("feeling"), "expresses": shows[:3]}


def nameless(text: str, names: list[str]) -> str:
    """The text without these names, whatever stands around them."""
    text = unicodedata.normalize("NFC", text)
    bare = sorted({b for n in names if (b := re.sub(r"^[\W_]+|[\W_]+$", "", unicodedata.normalize("NFC", n)))}, key=len, reverse=True)
    return re.sub(r"(?i)(?<![^\W_])(?:" + "|".join(map(re.escape, bare)) + r")(?:s(?![^\W_])|(?![^\W_]))", "somebody", text) if bare else text


def together(drafts: list[dict], kind: str) -> dict:
    """One draft from those of several models: the mean of their scores, and the marks they agree on. kind: what the server took it for,
    unless they all say it is something else."""
    if len(drafts) == 1:
        return drafts[0]
    mean = lambda v: round(sum(v) / len(v), 1)
    marks = {k: [m for m in drafts[0]["marks"].get(k, []) if all(m in d["marks"].get(k, []) for d in drafts)] for k in quality.DIMENSIONS}
    said = {d["kind"] for d in drafts}
    return {"kind": said.pop() if len(said) == 1 else kind, "score": mean([d["score"] for d in drafts]), "scores": {k: mean([d["scores"][k] for d in drafts]) for k in quality.DIMENSIONS},
            "marks": {k: v for k, v in marks.items() if v}, "why": drafts[0]["why"],
            "feeling": mean([d["feeling"] for d in drafts]), "expresses": [x for x in drafts[0]["expresses"] if all(x in d["expresses"] for d in drafts)] or drafts[0]["expresses"][:1]}


def draft(said: dict, hide: list[str] = ()) -> dict:
    """The model's reply in the form of a person's answer. hide: names that must not be in it."""
    scores = {k: said[k]["score"] for k in quality.DIMENSIONS}
    marks = {k: list(dict.fromkeys(said[k]["marks"])) for k in quality.DIMENSIONS if said[k]["marks"]}
    return {"kind": said["kind"], "score": said["score"], "scores": scores, "marks": marks, "why": nameless(" ".join(said["why"].split()), hide)[:240],
            "feeling": said["feeling"], "expresses": ([x for x in dict.fromkeys(said["expresses"]) if x != "nothing"] or list(dict.fromkeys(said["expresses"])))[:3]}
