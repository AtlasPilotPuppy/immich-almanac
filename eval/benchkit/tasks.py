"""The questions, identical for every arm, and the images each one sees."""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import random
import tomllib
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path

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
    kind: str  # choice | multi (all that apply) | score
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
SAMPLE = os.environ.get("BENCH_FAMILY", "family")  # which sample of the library; each has its own folder
if not re.fullmatch(r"family[a-z0-9-]*", SAMPLE):
    raise SystemExit("BENCH_FAMILY must start with 'family' and hold only a-z, 0-9 and -")
FAMILY = DATA / SAMPLE


def _folders():
    """Names people added, and their approval, carry over from the first sample to later ones."""
    return [FAMILY] if SAMPLE == "family" else [DATA / "family", FAMILY]


def own_names():
    """{group or "@facet": {"name", "activities": {id: text}}} that people added."""
    out = {}
    for path in (f / "own.json" for f in _folders()):
        for g, v in (json.loads(path.read_text()) if path.exists() else {}).items():
            out.setdefault(g, {"name": v.get("name"), "activities": {}})["activities"].update(v["activities"])
    return out


def allowed_answers():
    """Answers about moments a person allowed to be sent. A name used in one may be sent too."""
    for path in (f / "labels.json" for f in _folders()):
        for key, label in (json.loads(path.read_text()) if path.exists() else {}).items():
            if key.startswith("event:") and label.get("send") is True:
                yield label


def approved(stage):
    labels = json.loads((FAMILY / "labels.json").read_text()) if (FAMILY / "labels.json").exists() else {}
    for m in json.loads((FAMILY / "moments.json").read_text()):
        label = labels.get(f"{stage}:{m['id']}")
        if stage in m["stages"] and label and label.get("send") is True:
            yield m, label


def _family_photo(key):
    return FAMILY / "photos" / f"{key}.jpg"


def taxonomy():
    """{group: {"name", "activities": {id: text}}}: the defaults plus whatever the family added."""
    groups = tomllib.loads((Path(__file__).resolve().parents[1] / "activities.toml").read_text())
    for g, added in own_names().items():
        if g.startswith("@"):  # an own option of a facet, see facets()
            continue
        groups.setdefault(g, {"name": added["name"], "activities": {}})["activities"].update(added["activities"])
    return groups


def facets(for_provider=False):
    """{facet: {"name", "ask", "min", "options"}} with own options, which providers see only once approved."""
    out = tomllib.loads((Path(__file__).resolve().parents[1] / "facets.toml").read_text())
    own = own_names()
    used = {(f, x) for label in allowed_answers() for f, xs in label.get("facets", {}).items()
            for x in xs} if for_provider else set()
    for f, v in out.items():
        for k, text in own.get("@" + f, {"activities": {}})["activities"].items():
            if k not in v["options"] and (not for_provider or (f, k) in used):
                v["options"][k] = text
    return {f: v for f, v in out.items() if not (for_provider and v.get("local"))}


def _family_facets(tile=256, context=False):
    """All dimensions in one request, so the images are paid for once."""
    questions = [Question(f, "choice" if v.get("max") == 1 else "multi", v["ask"], tuple((k, d.split(" | ")[-1]) for k, d in v["options"].items()))
                 for f, v in facets(for_provider=True).items()]
    for m, label in approved("event"):
        if "facets" in label:
            yield Item(m["id"], "A contact sheet of photos taken on one occasion."
                       + ("\n" + m["context"] if context else ""),
                       [family_sheet(m["id"], label, tile)], questions,
                       {"truth": {f: xs for f, xs in label["facets"].items() if xs or not facets()[f]["min"]}})


def screened():
    """Moments a person allowed to be sent for a first guess. Valid only for the exact sheet and filter
    result they were shown: a new sample or a changed filter needs a new go-ahead."""
    path = FAMILY / "screened.json"
    allowed = json.loads(path.read_text())["allowed"] if path.exists() else {}
    return {i for i, seen in allowed.items() if fingerprint(i) == seen} if isinstance(allowed, dict) else set()


def fingerprint(moment_id):
    """Identifies what a person sees when screening a set. None if it has not been through the filter."""
    sheet_path, info = FAMILY / "sheets" / f"{moment_id}.jpg", tiles(moment_id)
    if "unfiltered" not in info or not sheet_path.exists():
        return None
    return hashlib.sha256(sheet_path.read_bytes() + json.dumps(info, sort_keys=True).encode()).hexdigest()


def _hints():
    path = FAMILY / "hints.json"
    return json.loads(path.read_text()) if path.exists() else {}


def family_suggest(places="off", labelled_only=False):
    """Activities and every dimension in one request: a first guess for a person to accept or correct.

    places: how much of the optional place layer the model sees, see benchkit.places.
    """
    from benchkit.places import text
    hints = _hints() if places != "off" else {}
    flat = flat_question()
    questions = [Question("activity", "multi", f"What are the people doing, or what is being visited, {ASK}? "
                          "At most three, the most specific first. Only what is clearly shown.", flat.options)]
    questions += [Question(f, "choice" if v.get("max") == 1 else "multi", v["ask"],
                           tuple((k, d.split(" | ")[-1]) for k, d in v["options"].items()))
                  for f, v in facets(for_provider=True).items()]
    done, allowed = {m["id"]: label for m, label in approved("event")}, screened()
    refused = refused_ids()
    for m in json.loads((FAMILY / "moments.json").read_text()):
        if m["id"] in refused or not (m["id"] in done or m["id"] in allowed) or fingerprint(m["id"]) is None:
            continue
        label = done.get(m["id"])
        if labelled_only and not label:
            continue
        truth = {**label.get("facets", {}), "activity": label["labels"]} if label else {}
        yield Item(m["id"], "A contact sheet of photos taken on one occasion.\n" + m["context"] + text(hints.get(m["id"]), places),
                   [family_sheet(m["id"], label)], questions, {"truth": truth})


def refused_ids():
    path = FAMILY / "labels.json"
    labels = json.loads(path.read_text()) if path.exists() else {}
    return {k.split(":")[1] for k, v in labels.items() if k.startswith("event:") and v.get("send") is not True}


def sendable():
    """What providers may see: the defaults, and own names only if an approved label uses them."""
    defaults = tomllib.loads((Path(__file__).resolve().parents[1] / "activities.toml").read_text())
    used = {x for label in allowed_answers() for x in label["labels"]}
    out = {}
    for g, v in taxonomy().items():
        known = defaults.get(g, {"activities": {}})["activities"]
        activities = {k: d for k, d in v["activities"].items() if k in known or f"{g}/{k}" in used}
        if g in defaults or activities or f"{g}/" in used:
            out[g] = {"name": v["name"], "activities": activities}
    return out


ASK = "in these photos taken on one occasion"


def group_question():
    """Layer 1. Each group is described by its activities, so a model knows where a niche one belongs."""
    return Question("event", "choice", f"What are the people doing, or what is being visited, {ASK}?",
                    options=tuple((g, f"{v['name']}: {', '.join(v['activities'].values())}")
                                  for g, v in sendable().items()))


def specific_question(group):
    """Layer 2, asked only within one group."""
    v = sendable()[group]
    return Question("event", "choice", f"Which kind of \"{v['name']}\" is shown {ASK}?",
                    options=tuple((f"{group}/{k}", d) for k, d in v["activities"].items())
                    + ((f"{group}/", "cannot tell which"),))


def flat_question():
    """The alternative to two layers: every activity in one list."""
    return Question("event", "choice", f"What are the people doing, or what is being visited, {ASK}? "
                    "Choose the most specific option.",
                    options=tuple((f"{g}/{k}", f"{v['name']}: {d}") for g, v in sendable().items()
                                  for k, d in v["activities"].items()))


def tiles(moment_id):
    """{"n": photos on the sheet, "odd": {index: why it probably does not belong}}"""
    path = FAMILY / "tiles.json"
    return (json.loads(path.read_text()) if path.exists() else {}).get(moment_id, {"n": 12, "odd": {}})


def family_sheet(moment_id, label=None, tile=256) -> bytes:
    """The contact sheet without the photos a person removed, or, before that, the ones that look odd."""
    info = tiles(moment_id)
    removed = label["removed"] if label and "removed" in label else [int(i) for i in info["odd"]]
    page = Image.open(FAMILY / "sheets" / f"{moment_id}.jpg")
    kept = [i for i in range(info["n"]) if i not in removed]
    columns = min(4, len(kept))
    out = Image.new("RGB", (columns * tile, -(-len(kept) // columns) * tile), "black")
    for at, i in enumerate(kept):
        x, y = i % 4 * 256, i // 4 * 256
        out.paste(page.crop((x, y, x + 256, y + 256)).resize((tile, tile)), (at % columns * tile, at // columns * tile))
    data = io.BytesIO()
    out.save(data, "JPEG", quality=88)
    return data.getvalue()


def _family_event(kind="flat", image=True, context=False, tile=256):
    for m, label in approved("event"):
        text = "A contact sheet of photos taken on one occasion." if image else "Photos taken on one occasion."
        text += "\n" + m["context"] if context else ""
        images = [family_sheet(m["id"], label, tile)] if image else []
        labels = label["labels"]  # "group/activity", or "group/" when the reviewer was unsure which
        groups = sorted({x.split("/")[0] for x in labels})
        meta = {"labels": labels, "groups": groups, "picked_by": m["picked_by"]}
        if kind == "specific":  # asked for the true group; the report combines it with layer 1
            for g in groups:
                if any(x.startswith(g + "/") and x != g + "/" for x in labels):
                    yield Item(f"{m['id']}/{g}", text, images, [specific_question(g)], {**meta, "group": g})
        else:
            yield Item(m["id"], text, images, [flat_question() if kind == "flat" else group_question()], meta)


def best_photos(moment, event_label):
    """Photos of the best-of-16 question, without strays and without any the person took out of the set."""
    if event_label and event_label.get("send") is not True:
        return []
    info = tiles(moment["id"])
    gone = set(info.get("odd_of_16", [])) if not event_label or "removed" not in event_label else set()
    for i in (event_label or {}).get("removed", []):
        gone.add(info.get("in_16", {}).get(str(i)))
    # A stray that is not on the 12-photo sheet was never offered to the person, so it stays out.
    gone |= set(info.get("odd_of_16", [])) - set(info.get("in_16", {}).values())
    return [p for p in moment["photos"] if int(p[-2:]) not in gone]


def _family_albums():
    events = {m["id"]: label for m, label in approved("event")}
    refused = refused_ids()
    for m, label in approved("best"):
        if m["id"] in refused or "unfiltered" not in tiles(m["id"]):
            continue
        # Only photos that were on screen when the person allowed this question.
        photos = [p for p in best_photos(m, events.get(m["id"])) if p in label.get("shown", [])]
        if not set(label["best"]) <= set(photos):
            continue  # a pick was taken out of the set afterwards: the answer no longer holds
        yield {"album": m["id"], "about": "one occasion",
               "images": [{"id": k, "human": int(k in label["best"])} for k in photos]}


def family_importance(side=768):
    for a in _family_albums():
        for p in a["images"]:
            yield Item(p["id"], "One photo from a personal album.", [jpeg(_family_photo(p["id"]), side)],
                       [IMPORTANCE], {"album": a["album"], "human": p["human"]})


def family_rank_sets():
    return _rank_sets(_family_albums(), _family_photo)


TASKS = {f.__name__: f for f in (event, event_text, importance, importance_context, rank_sets, quality,
                                 family_importance, family_rank_sets)}
TASKS |= {"family_flat": partial(_family_event, "flat"),
          "family_facets": _family_facets,
          "family_facets_context": partial(_family_facets, context=True),
          "family_suggest": family_suggest,
          "family_suggest_named": partial(family_suggest, "coordinates"),  # the larger sample, with the place layer
          **{f"family_full_{level}": partial(family_suggest, level, True) for level in ("off", "kind", "name", "coordinates")},
          "family_group": partial(_family_event, "group"),
          "family_specific": partial(_family_event, "specific"),
          "family_group_context": partial(_family_event, "group", context=True),
          "family_specific_context": partial(_family_event, "specific", context=True),
          "family_group_text": partial(_family_event, "group", image=False, context=True),
          "family_group_128px": partial(_family_event, "group", tile=128)}

# The same questions at other image sizes. Immich keeps a 250 px thumbnail and a preview (1440 px by
# default); anything between is a downscaled preview. CUFED photos are only 500 px, so larger sizes can
# be compared on family photos alone.
for _side in (250, 512, 1080):
    TASKS[f"family_importance_{_side}px"] = partial(family_importance, _side)
TASKS["importance_250px"] = partial(_importance, False, 250)
TASKS["event_128px"] = partial(event, 128)
