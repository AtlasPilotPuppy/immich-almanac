"""The questions, identical for every arm, and the images each one sees."""
from __future__ import annotations

import io
import json
import random
from dataclasses import dataclass, field
from functools import partial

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


# What one family's moments are likely to show, niche pursuits included. "other" keeps models honest.
ACTIVITIES = {
    "snow_sports": "skiing or snowboarding", "hunting": "hunting or shooting", "fishing": "fishing",
    "paragliding": "paragliding, skydiving or hang gliding", "climbing": "rock climbing or mountaineering",
    "water_sports": "surfing, diving, kayaking or paddling", "boating": "boat trip or cruise",
    "cycling": "cycling or mountain biking", "motorsport": "motorbikes, racing or off-road driving",
    "riding": "horse riding", "camping": "camping", "hiking": "hike or nature walk", "beach": "beach or lake day",
    "pool": "swimming pool", "landmark": "visiting a monument, landmark or tourist attraction",
    "museum": "museum or gallery", "city": "walking around a city", "travel": "airport, flight, train or road trip",
    "theme_park": "theme park or fairground", "zoo": "zoo, aquarium or farm animals",
    "team_sport": "playing or watching a ball game", "running": "race or running event", "gym": "gym or fitness",
    "concert": "concert, show or festival", "wedding": "wedding", "birthday": "birthday party",
    "graduation": "graduation or award", "religious": "religious ceremony or festival such as Diwali or Holi",
    "christmas": "Christmas", "halloween": "Halloween or costume party", "baby": "baby or newborn at home",
    "kids_play": "children playing at home or in a playground", "pets": "pets",
    "meal": "restaurant or shared meal", "cooking": "cooking or food preparation",
    "gathering": "family or friends gathering at home", "gardening": "gardening or yard work",
    "building": "home improvement, repair or construction", "work": "work, office or conference",
    "objects": "things photographed for reference: products, documents, screens", "other": "none of these"}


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
ACTIVITY = Question("event", "choice", "What are the people doing, or what is being visited, in these photos taken "
                    "on one occasion? Choose the most specific option.", options=tuple(ACTIVITIES.items()))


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


def event(tile=256):
    for a in _load("events"):
        yield Item(a["id"], "A contact sheet of photos from one personal album.",
                   [sheet([_cufed(k) for k in a["images"]], 4, tile)], [EVENT], {"labels": a["labels"]})


def event_text():
    """No image: only what the free local tagger says. Tests text-only decision models."""
    tags = _load("local_event_tags")
    for a in _load("events"):
        yield Item(a["id"], "A local image tagger scored one personal photo album. Match strength per event, "
                   "strongest first:\n" + "\n".join(tags[a["id"]]), [], [EVENT], {"labels": a["labels"]})


def _importance(context, side=768):
    for a in _load("importance"):
        about = f" The album shows: {EVENTS[a['labels'][0]]}." if context else ""
        for p in a["images"]:
            yield Item(p["id"], "One photo from a personal album." + about, [jpeg(_cufed(p["id"]), side)],
                       [IMPORTANCE], {"album": a["album"], "human": p["human"]})


def importance():
    return _importance(False)


def importance_context():
    return _importance(True)


def _rank_sets(albums, path):
    """Best-worst sets of 8: every photo appears in 4 sets, shuffled with a fixed seed."""
    for a in albums:
        rng, ids = random.Random(a["album"]), [p["id"] for p in a["images"]]
        human = {p["id"]: p["human"] for p in a["images"]}
        options = tuple((str(i + 1), f"photo {i + 1}") for i in range(8))
        for r in range(4):
            rng.shuffle(ids)
            for s in range(0, len(ids), 8):
                group = ids[s:s + 8]
                yield Item(f"{a['album']}/{r}/{s}",
                           f"Eight numbered photos from one album. It shows: {a['about']}.",
                           [sheet([path(k) for k in group], 4, 384, numbered=True)],
                           [Question("best", "choice", "Which photo belongs most in a short highlight album?", options),
                            Question("worst", "choice", "Which photo should be left out first?", options)],
                           {"album": a["album"], "group": group, "human": [human[k] for k in group]})


def rank_sets():
    return _rank_sets([{**a, "about": EVENTS[a["labels"][0]]} for a in _load("importance")], _cufed)


def quality():
    for p in _load("quality"):
        if p["test"]:
            yield Item(p["id"], "One photo.", [jpeg(DATA / "koniq" / "images" / p["id"], 1024)],
                       [QUALITY], {"human": p["human"]})


# --- The family's own photos. Only moments a person approved on the review page are ever returned.
FAMILY = DATA / "family"


def approved(stage):
    labels = json.loads((FAMILY / "labels.json").read_text()) if (FAMILY / "labels.json").exists() else {}
    for m in json.loads((FAMILY / "moments.json").read_text()):
        label = labels.get(f"{stage}:{m['id']}")
        if stage in m["stages"] and label and label.get("send") is True:
            yield m, label


def _family_photo(key):
    return FAMILY / "photos" / f"{key}.jpg"


def _shrink(path, share):
    """A sheet as if built from smaller tiles."""
    return jpeg(path, round(1024 * share))


def _family_event(image, context, tile=256):
    for m, label in approved("event"):
        text = "A contact sheet of photos taken on one occasion." if image else "Photos taken on one occasion."
        yield Item(m["id"], text + ("\n" + m["context"] if context else ""),
                   [_shrink(FAMILY / "sheets" / f"{m['id']}.jpg", tile / 256)] if image else [],
                   [ACTIVITY], {"labels": label["labels"], "picked_by": m["picked_by"]})


def family_event():
    return _family_event(True, False)


def family_event_context():
    return _family_event(True, True)


def family_event_text():
    return _family_event(False, True)


def _family_albums():
    for m, label in approved("best"):
        yield {"album": m["id"], "about": "one occasion",
               "images": [{"id": k, "human": int(k in label["best"])} for k in m["photos"]]}


def family_importance(side=768):
    for a in _family_albums():
        for p in a["images"]:
            yield Item(p["id"], "One photo from a personal album.", [jpeg(_family_photo(p["id"]), side)],
                       [IMPORTANCE], {"album": a["album"], "human": p["human"]})


def family_rank_sets():
    return _rank_sets(_family_albums(), _family_photo)


TASKS = {f.__name__: f for f in (event, event_text, importance, importance_context, rank_sets, quality,
                                 family_event, family_event_context, family_event_text, family_importance,
                                 family_rank_sets)}

# The same questions at other image sizes. Immich keeps a 250 px thumbnail and a preview (1440 px by
# default); anything between is a downscaled preview. CUFED photos are only 500 px, so larger sizes can
# be compared on family photos alone.
for _side in (250, 512, 1080):
    TASKS[f"family_importance_{_side}px"] = partial(family_importance, _side)
TASKS["importance_250px"] = partial(_importance, False, 250)
TASKS["event_128px"] = partial(event, 128)
TASKS["family_event_128px"] = partial(_family_event, True, False, 128)
