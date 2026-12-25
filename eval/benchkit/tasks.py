"""The questions, identical for every arm, and the images each one sees."""
from __future__ import annotations

import io
import json
import random
from dataclasses import dataclass, field

from PIL import Image, ImageDraw, ImageOps

from benchkit import DATA

EVENTS = {
    "Architecture": "photographing buildings", "BeachTrip": "beach trip", "Birthday": "birthday party",
    "BusinessActivity": "work or business event", "CasualFamilyGather": "casual family or friends gathering",
    "Christmas": "Christmas", "Cruise": "cruise or boat trip", "Graduation": "graduation",
    "GroupActivity": "organised group activity", "Halloween": "Halloween", "Museum": "museum visit",
    "NatureTrip": "nature trip or hike", "PersonalArtActivity": "art or craft activity",
    "PersonalMusicActivity": "playing music", "PersonalSports": "taking part in sport",
    "Protest": "protest or march", "ReligiousActivity": "religious ceremony", "Show": "show, concert or parade",
    "Sports": "watching a sports game", "ThemePark": "theme park", "UrbanTrip": "city trip",
    "Wedding": "wedding", "Zoo": "zoo or aquarium"}


@dataclass(frozen=True)
class Question:
    name: str
    kind: str  # choice | score
    instructions: str
    options: tuple[tuple[str, str], ...] = ()  # choice: (value, description)
    levels: tuple[str, ...] = ()               # score: worst to best


@dataclass
class Item:
    id: str
    text: str
    images: list[bytes]
    questions: list[Question]
    meta: dict = field(default_factory=dict)


IMPORTANCE = Question("importance", "score", "How much would the album's owner want to keep this photo "
                      "in a short highlight album of the event?",
                      levels=("clearly leave out", "probably leave out", "could go either way",
                              "probably include", "must include"))
QUALITY = Question("quality", "score", "Rate the technical quality: focus, noise, exposure, colour.",
                   levels=("bad", "poor", "fair", "good", "excellent"))
EVENT = Question("event", "choice", "What event do these photos from one album show?", options=tuple(EVENTS.items()))


def jpeg(path, side=768) -> bytes:
    image = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    image.thumbnail((side, side))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=85)
    return out.getvalue()


def sheet(paths, columns, tile, numbered=False) -> bytes:
    rows = -(-len(paths) // columns)
    canvas = Image.new("RGB", (columns * tile, rows * tile), "black")
    for i, path in enumerate(paths):
        image = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
        image.thumbnail((tile - 6, tile - 6))
        x, y = i % columns * tile, i // columns * tile
        canvas.paste(image, (x + (tile - image.width) // 2, y + (tile - image.height) // 2))
        if numbered:
            draw = ImageDraw.Draw(canvas)
            draw.rectangle((x, y, x + 44, y + 40), fill="white")
            draw.text((x + 8, y + 2), str(i + 1), fill="black", font_size=32)
    out = io.BytesIO()
    canvas.save(out, "JPEG", quality=85)
    return out.getvalue()


def _load(name):
    return json.loads((DATA / f"{name}.json").read_text())


def _cufed(key):
    return DATA / "cufed" / "images" / f"{key}.jpg"


def event():
    for a in _load("events"):
        yield Item(a["id"], "A contact sheet of photos from one personal album.",
                   [sheet([_cufed(k) for k in a["images"]], 4, 256)], [EVENT], {"labels": a["labels"]})


def event_text():
    """No image: only what the free local tagger says. Tests text-only decision models."""
    tags = _load("local_event_tags")
    for a in _load("events"):
        yield Item(a["id"], "A local image tagger scored one personal photo album. Match strength per event, "
                   "strongest first:\n" + "\n".join(tags[a["id"]]), [], [EVENT], {"labels": a["labels"]})


def _importance(context):
    for a in _load("importance"):
        about = f" The album shows: {EVENTS[a['labels'][0]]}." if context else ""
        for p in a["images"]:
            yield Item(p["id"], "One photo from a personal album." + about, [jpeg(_cufed(p["id"]))],
                       [IMPORTANCE], {"album": a["album"], "human": p["human"]})


def importance():
    return _importance(False)


def importance_context():
    return _importance(True)


def rank_sets():
    """Best-worst sets of 8: every photo appears in 4 sets, shuffled with a fixed seed."""
    for a in _load("importance"):
        rng, ids = random.Random(a["album"]), [p["id"] for p in a["images"]]
        options = tuple((str(i + 1), f"photo {i + 1}") for i in range(8))
        for r in range(4):
            rng.shuffle(ids)
            for s in range(0, len(ids), 8):
                group = ids[s:s + 8]
                yield Item(f"{a['album']}/{r}/{s}",
                           f"Eight numbered photos from one album. It shows: {EVENTS[a['labels'][0]]}.",
                           [sheet([_cufed(k) for k in group], 4, 384, numbered=True)],
                           [Question("best", "choice", "Which photo belongs most in a short highlight album?", options),
                            Question("worst", "choice", "Which photo should be left out first?", options)],
                           {"album": a["album"], "group": group})


def quality():
    for p in _load("quality"):
        if p["test"]:
            yield Item(p["id"], "One photo.", [jpeg(DATA / "koniq" / "images" / p["id"], 1024)],
                       [QUALITY], {"human": p["human"]})


TASKS = {f.__name__: f for f in (event, event_text, importance, importance_context, rank_sets, quality)}
