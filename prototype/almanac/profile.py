"""What a person tells Almanac about themselves, and what is still worth telling it."""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from almanac import captions, taxonomy
from almanac.config import JUDGE_LEVELS, NAME_LEVELS, PLACE_LEVELS, SIGN_LEVELS, Settings


@dataclass
class Profile:
    hobbies: list[str] = field(default_factory=list)    # "air/paragliding"
    own: dict = field(default_factory=dict)             # added activities and options, see almanac.taxonomy
    household: list[str] = field(default_factory=list)  # person ids seen all the time: never named in a title
    apart: list[str] = field(default_factory=list)      # asked about, and does not live here: not asked again
    relations: dict[str, str] = field(default_factory=dict)  # person or user id -> "mother"; only this person sees them
    periods: dict[str, list] = field(default_factory=dict)   # same ids -> ["2024-07", None]: from when, until when
    closeness: dict[str, int] = field(default_factory=dict)  # same ids -> 0 to 2: how much a photo with them matters; without: by the relation
    share_trips: bool | None = None                     # whether their photos of a trip are added for the others on it. None: as an admin chose
    join_faces: bool | None = None                      # whether what others join with faces of this library counts without asking them. None: as an admin chose
    route: str | None = None                            # which models to use; None: the instance default
    places: str | None = None                           # what a model may be told about places
    names: str | None = None                            # what writers of captions are told about people, and about signs
    signs: str | None = None
    judge_names: str | None = None                      # what the models that judge single photos are told about people
    voice: str | None = None                            # who writes the captions; None: the instance default
    voices: dict = field(default_factory=dict)          # own ones: "own_x" -> {"name", "about", "prompt"}
    stacks: bool = False                                # stack RAW and JPEG of one shot in Immich
    bursts: bool = False                                # and the frames of a burst, or of one view tried again
    graph: bool = False                                 # build a knowledge graph and keep it up to date, see almanac.graph
    score: dict | bool | None = None                    # {"to": providers, "what": extent}: have one's new trip photos scored without asking again. False: no. None: the instance default
    views: list[str] | None = None                      # what "Who, when, where" shows them, see almanac.where. None: the usual ones
    ties: str = "rows"                                  # how a person's page shows who else was on which trips: "rows" or "grid"
    done: bool = False                                  # the person has been through the setup page
    consent: bool | None = None                         # stored in its own column, which the gateway checks


def load(conn: psycopg.Connection, owner: UUID) -> Profile:
    row = conn.execute("SELECT profile, cloud_consent FROM almanac.user_setting WHERE owner_id=%s", (owner,)).fetchone()
    return Profile(**{**row[0], "consent": row[1]}) if row else Profile()


def save(conn: psycopg.Connection, owner: UUID, p: Profile) -> None:
    data = asdict(p)
    consent = data.pop("consent")
    conn.execute("INSERT INTO almanac.user_setting (owner_id, cloud_consent, profile) VALUES (%s,%s,%s) "
                 "ON CONFLICT (owner_id) DO UPDATE SET cloud_consent=excluded.cloud_consent, "
                 "profile=excluded.profile, updated_at=now()", (owner, consent, Jsonb(data)))


def clean(body: dict, settings: Settings) -> Profile:
    """A profile from the setup page. Raises ValueError on anything that does not fit."""
    own: dict = {}
    for g, v in dict(body.get("own") or {}).items():
        added = {taxonomy.slug(taxonomy.tidy(t)): taxonomy.tidy(t) for t in v["activities"].values()}
        added.pop("", None)
        if g.startswith("@"):
            if g[1:] not in taxonomy.facets():
                raise ValueError("unknown list")
            key, name = g, None
        else:
            name = taxonomy.tidy(v.get("name") or "")
            key = g if g in taxonomy.activities() else "own_" + taxonomy.slug(name)
            if key == "own_":
                raise ValueError("a group needs a name")
        if added:
            own.setdefault(key, {"name": name, "activities": {}})["activities"].update(added)
    if sum(len(v["activities"]) for v in own.values()) > 200:
        raise ValueError("too many own entries")  # every entry is sent, and paid for, with every set
    known = taxonomy.names(own)
    route, places, consent = body.get("route"), body.get("places"), body.get("consent")
    if route is not None and route not in settings.routes:
        raise ValueError("unknown model choice")
    if places is not None and places not in PLACE_LEVELS:
        raise ValueError("unknown place level")
    names, signs = body.get("names"), body.get("signs")
    if names not in (None, *NAME_LEVELS) or signs not in (None, *SIGN_LEVELS):
        raise ValueError("unknown choice for names or signs")
    if body.get("judge_names") not in (None, *JUDGE_LEVELS):
        raise ValueError("unknown choice for the photo judges")
    score = body.get("score")
    if score not in (None, False) and not (isinstance(score, dict) and set(score) == {"to", "what"} and isinstance(score["to"], list) and all(isinstance(x, str) and x in settings.providers for x in score["to"]) and isinstance(score["what"], str)):
        raise ValueError("unknown choice for scoring")
    if consent not in (True, False, None):
        raise ValueError("consent must be yes, no or unset")
    return Profile(hobbies=[h for h in dict.fromkeys(body.get("hobbies") or []) if h in known][:60], own=own,
                   household=[str(UUID(x)) for x in body.get("household") or []][:100],
                   apart=[str(UUID(x)) for x in body.get("apart") or []][:100],
                   relations={str(UUID(k)): v for k, x in list(dict(body.get("relations") or {}).items())[:200]
                              if (v := taxonomy.tidy(str(x)).casefold()[:30])},
                   periods={str(UUID(k)): months for k, x in list(dict(body.get("periods") or {}).items())[:200] if any(months := _months(x))}, route=route, places=places, names=names, signs=signs, judge_names=body.get("judge_names"), voice=body.get("voice"), voices=body.get("voices") or {},
                   closeness={str(UUID(k)): n for k, n in list(dict(body.get("closeness") or {}).items())[:200] if type(n) is int and 0 <= n <= 2}, share_trips=body["share_trips"] if type(body.get("share_trips")) is bool else None, join_faces=body["join_faces"] if type(body.get("join_faces")) is bool else None,
                   graph=body.get("graph") is True, score=score, done=True, consent=consent)


CLOSEST = {"partner", "wife", "husband", "spouse", "fiancé", "fiancée", "girlfriend", "boyfriend", "son", "daughter", "child"}
NOT_KIN = {"friend", "colleague", "neighbour", "neighbor", "roommate", "coach", "teacher"}


def close(p: Profile, who: str) -> int:
    """How much a photo with this relative matters: 2 closest, 1 family, 0 like anybody one has named."""
    rel = p.relations.get(who, "")
    return p.closeness.get(who, 2 if rel in CLOSEST else 0 if rel in NOT_KIN else 1)


def voices(p: Profile) -> dict[str, dict]:
    """The writers this person can choose from."""
    return {**captions.VOICES, **p.voices}


def told(profiles: list[Profile], settings: Settings) -> tuple[bool, bool]:
    """(first names, all words on signs): only what everybody in the trip agreed to."""
    return all((p.names or settings.names_level) == "names" for p in profiles), all((p.signs or settings.signs_level) == "all" for p in profiles)


def judges_told(profiles: list[Profile], settings: Settings) -> bool:
    """Whether the models that judge a photo may know first names: only if everybody concerned agreed."""
    return bool(profiles) and all((p.judge_names or settings.judge_names_level) == "names" for p in profiles)


def choose_voice(p: Profile, key: str, name: str | None = None, prompt: str | None = None) -> str:
    """Choose a writer, or add or change an own one. A voice is about style: the rules about truth are always sent before it."""
    if prompt is not None:
        name, prompt = taxonomy.tidy(name or "")[:40], "".join(c for c in prompt if c.isprintable() or c == "\n").strip()[:1500]
        if not name or len(prompt) < 20:
            raise ValueError("a writer needs a name and a few words on how they write")
        key = "own_" + taxonomy.slug(name)
        if key not in p.voices and len(p.voices) >= 12:
            raise ValueError("too many own writers")
        p.voices = {**p.voices, key: {"name": name, "about": "Your own.", "prompt": prompt}}
    if key not in voices(p):
        raise ValueError("unknown writer")
    p.voice = key
    return key


def _months(x) -> list:
    """[from, until], each "2024-07" or None."""
    since, until = (str(m) if m else None for m in x)
    for m in (since, until):
        if m and not re.fullmatch(r"(19|20)\d\d-(0[1-9]|1[0-2])", m):
            raise ValueError("a month looks like 2024-07")
    if since and until and until < since:
        raise ValueError("the end is before the start")
    return [since, until]


def lived_with(p: Profile, month: str) -> set[str]:
    """Who lived with this person in that month. Without dates: always."""
    out = set()
    for x in p.household:
        since, until = p.periods.get(x) or (None, None)
        if (since or "") <= month <= (until or "9999"):
            out.add(x)
    return out


def alerts(p: Profile, settings: Settings, allowed: bool) -> list[str]:
    """What to sort out before the first paid run. Shown, never blocking, except consent."""
    out = []
    if not allowed:
        out.append("Cloud detection is off for you, so trips get names from dates and places only.")
    if not p.hobbies:
        out.append("No hobbies chosen. Tick what you do often: it settles close calls, such as paragliding or skydiving.")
    if not p.own:
        out.append("No own activities added. If something you do is missing from the list, add it before the run: "
                   "adding it later means paying to look at those photos again.")
    if not p.household:
        out.append("Nobody is marked as living with you, so a trip title may name someone who is always there.")
    if p.route is None and len(settings.routes) > 1:
        out.append(f"Using the default model choice, '{settings.default_route}'.")
    return out if not p.done or not allowed else [a for a in out if not a.startswith("No ")]
