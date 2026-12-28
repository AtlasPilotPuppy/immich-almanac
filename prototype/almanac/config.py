"""Instance settings. Secrets come from the environment only, never from the config file."""
from __future__ import annotations

import json
import os
import tomllib
from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum
from pathlib import Path


class ConsentMode(StrEnum):
    OPT_IN = "opt_in"    # nothing goes to the cloud until the user says yes
    OPT_OUT = "opt_out"  # everything may, unless the user says no


PLACE_LEVELS = ("off", "kind", "name", "coordinates")  # what a model may be told about a place
NAME_LEVELS, SIGN_LEVELS, JUDGE_LEVELS = ("codes", "names"), ("some", "all"), ("none", "names")   # the careful one first


@dataclass(frozen=True)
class ModelSpec:
    id: str
    usd_per_mtok_in: float
    usd_per_mtok_out: float
    tokens_per_image: int  # upper estimate, for budget reservation
    provider: str = "fireworks"
    extra: dict = field(default_factory=dict)      # more request fields, such as reasoning_effort
    typical_tokens: tuple[int, int] = (6000, 150)  # in and out for one detection, for the cost shown beforehand
    usd_per_mtok_cached: float | None = None       # for the start of a request the provider still knows from the last one
    usd_per_mtok_write: float | None = None        # for what it keeps for the next one, where that costs more
    batch: float = 1.0                             # the part of this price that is left if the answer may take a day

    def cost(self, input_tokens: int, output_tokens: int, cached: int = 0, written: int = 0) -> float:
        """cached and written are parts of the input tokens."""
        plain = self.usd_per_mtok_in
        again, keep = (plain if x is None else x for x in (self.usd_per_mtok_cached, self.usd_per_mtok_write))
        return ((input_tokens - cached - written) * plain + cached * again + written * keep + output_tokens * self.usd_per_mtok_out) / 1e6


@dataclass(frozen=True)
class ProviderSpec:
    """Any service that speaks the OpenAI chat format: a model host, or a router in front of several."""
    url: str
    key_env: str
    extra: dict = field(default_factory=dict)
    max_tokens_field: str = "max_tokens"
    marks_cache: bool = False  # it keeps only what is marked: the start that is the same for every request (OpenAI, from GPT-5.6 on)
    decisions_url: str = ""  # for models that answer questions with probabilities


@dataclass(frozen=True)
class Route:
    """How a task uses models. vote: ask all, trust what two agree on. cascade: ask the next only when the
    last was unsure. first: ask the next only when the last failed."""
    models: tuple[str, ...]
    how: str = "vote"
    about: str = ""


@dataclass(frozen=True)
class Settings:
    consent_mode: ConsentMode = ConsentMode.OPT_IN
    date_floor: date = date(1900, 1, 1)  # work on photos since that day; by default all. The page can say otherwise
    budget_usd: float = 0.0
    # container path prefix -> host path prefix
    path_map: dict[str, str] = field(default_factory=dict)
    immich_url: str | None = None
    ml_url: str | None = None          # Immich's machine-learning service, for local text matching
    data_dir: Path = Path("data")      # contact sheets, as a person sees them and a model gets them
    places_dir: Path | None = None     # open map data, see almanac.places
    places_level: str = "kind"         # default for users who chose nothing
    judge_names_level: str = "none"    # the models that judge single photos are told nobody (none) or first names (names). Users can change theirs
    names_level: str = "codes"         # writers of captions are told P1, P2 (codes) or first names (names). Users can change theirs
    signs_level: str = "some"          # words on signs for them: harmless ones (some), or also names, numbers and addresses (all)
    voice: str = "travel"              # who writes, for users who chose nobody
    look_first: bool = True            # what the page suggests for a run: a person looks at every sheet before it is sent
    share_partners: bool = True        # partners who share both ways are one library
    share_albums: bool = True          # photos in an album everyone in the group can see count too
    providers: dict[str, ProviderSpec] = field(default_factory=dict)
    models: dict[str, ModelSpec] = field(default_factory=dict)
    routes: dict[str, Route] = field(default_factory=dict)
    default_route: str | None = None
    writers: dict[str, list[str]] = field(default_factory=dict)  # occasion, photo, album -> models. The first is used, others are compared
    judge: str | None = None           # the decision model that checks finished texts and weighs occasions; None: nobody does
    critics: list[str] = field(default_factory=list)  # draft a judgement of photo quality for a person to correct; several are averaged
    scorers: list[str] = field(default_factory=list)  # score single trip photos with a short question: the first always, the next only where it is close. None: the critics
    special: float = 6                 # the writers of key pictures and album texts are for trips this special (compose.rank); others are written by whoever writes occasions
    keys: float = 1                    # more or fewer key pictures than worked out, for everybody
    # The next ones are defaults for everybody, which an admin sets on the page: see almanac.instance.
    every_hours: float = 12            # between two runs that start by themselves, see auto
    look_every: int = 60               # minutes between two looks for changes in Immich: sorting is free, also without auto
    private_filter: str = "careful"    # "careful" holds back whatever may be private, and is wrong most of the time; "balanced" looks closer first
    write_every: str = "over"          # when a run by itself also writes: with each ("run"), at most once a "day" or "week", with each but only about trips that are "over", or never ("asked")
    pairs_every: int = 60              # seconds between two looks for RAW and finished pictures to stack, for who wants stacks; 0: only with the look for new photos
    everybody: bool = False            # work on every library, not only of those who have been through the setup page
    album_owner: str = "most"          # whose albums of several people are: "most" photos in it, whoever "asked", or a user id
    send_shared: bool = False          # photos others added to a shared album of a trip go to the models too, as far as their owner allows the cloud
    admins_lend: bool = False          # an admin may say yes for somebody who was on a trip and did not share their photos of it
    album_else: str = "most"           # and if that person was not on the trip: "most", "taken" (of all photos of the trip) or "asked"
    auto_add: tuple[str, ...] = ()     # whose photos of a trip are added for the others who were on it, by user id, unless that person says no
    same_people: bool = False          # one person in several libraries counts as one, under one name
    join_faces: bool = False           # what one person joins with faces of another's library counts at once; else its owner is asked, unless they chose otherwise
    near: int = 2                      # big moments at home or near it: 0 none, 1 only the clearest, 2 the usual ones, 3 many
    open_words: bool = False           # whoever sees a trip also reads what the models and the others said about its photos
    write_back: bool = False           # scores of album photos go into Immich as tags and stars
    write_words: bool = False          # and captions, where a photo has no description
    link_albums: bool = False          # the text of an album in Immich says where to find it here
    take_changes: bool = False         # what others than the owner change in Immich counts at once too; else it is a suggestion, see almanac.heard
    gets: str = "members"              # who gets the album of a trip: "there" (everybody with an account who was there), "ask" (the page asks) or "members" (whose trip it is)
    map_url: str = ""                  # an online map service in the OpenMapTiles layout, asked by this server only: "https://tiles.openfreemap.org". Empty: none
    mail_to: str = "guests"            # who hears of an album by mail when it is shared: "guests", or "all" for those with an account in it too
    guest_upload: bool = False         # guests without an account may add photos through their link
    db_write: bool = False             # where a key is missing or may not: names, tags and stars go straight into Immich's database, with a login that can do nothing else
    least: int | None = None           # new photos of all people together that a run by itself needs; None: worked out from the prices
    longest: int = 14                  # days after which fewer are sent too
    budget_monthly: float = 0.0        # what every month adds to the budget; set on the page
    auto: dict | None = None           # {"usd" a month, "to" providers, "unseen" sheets may go, "since"}: new photos are worked on without asking. None: only runs started on the page cost money
    score_all: dict | None = None      # {"to", "what"}: score new trip photos of all who did not choose otherwise
    weather_dir: Path | None = None    # open weather records, see almanac.context
    immich_keys: dict[str, str] = field(default_factory=dict)  # user id -> environment variable with their API key. IMMICH_API_KEYS adds to it

    @classmethod
    def load(cls, path: Path) -> "Settings":
        path = Path(path)
        raw = tomllib.loads(path.read_text())
        unknown = set(raw) - set(cls.__dataclass_fields__)
        if unknown:
            raise ValueError(f"unknown settings: {sorted(unknown)}")
        if "consent_mode" in raw:
            raw["consent_mode"] = ConsentMode(raw["consent_mode"])
        for name in ("data_dir", "places_dir", "weather_dir"):
            if name in raw:
                raw[name] = (path.parent / raw[name]).resolve()
        # Where Immich answers depends on which network a program is in, so each may be told by itself.
        for name in ("immich_url", "ml_url"):
            if there := os.environ.get(f"ALMANAC_{name.upper()}"):
                raw[name] = there
        raw["providers"] = {k: ProviderSpec(**v) for k, v in raw.get("providers", {}).items()}
        raw["models"] = {k: ModelSpec(**{**v, "typical_tokens": tuple(v.get("typical_tokens", (6000, 150)))})
                         for k, v in raw.get("models", {}).items()}
        raw["routes"] = {k: Route(**{**v, "models": tuple(v["models"])}) for k, v in raw.get("routes", {}).items()}
        out = cls(**raw)
        out.check()
        return out

    def check(self) -> None:
        if self.places_level not in PLACE_LEVELS:
            raise ValueError(f"places_level must be one of {PLACE_LEVELS}")
        if self.judge_names_level not in JUDGE_LEVELS:
            raise ValueError(f"judge_names_level must be one of {JUDGE_LEVELS}")
        if self.names_level not in NAME_LEVELS or self.signs_level not in SIGN_LEVELS:
            raise ValueError(f"names_level must be one of {NAME_LEVELS} and signs_level one of {SIGN_LEVELS}")
        for name, m in self.models.items():
            if m.provider not in self.providers:
                raise ValueError(f"model {name} names an unknown provider {m.provider}")
        for name, r in self.routes.items():
            if not r.models or set(r.models) - set(self.models) or r.how not in ("vote", "cascade", "first"):
                raise ValueError(f"route {name} names an unknown model or method")
        if set(self.writers) - {"occasion", "photo", "album"} or {m for v in self.writers.values() for m in v} - set(self.models):
            raise ValueError("writers names an unknown task or model")
        if self.judge is not None and (self.judge not in self.models or not self.providers[self.models[self.judge].provider].decisions_url):
            raise ValueError("judge must be a model whose provider has a decisions_url")
        if set(self.critics + self.scorers) - set(self.models):
            raise ValueError("critics or scorers names an unknown model")
        if self.default_route is not None and self.default_route not in self.routes:
            raise ValueError("default_route is not a route")

    def usd_per_set(self, route: str) -> float:
        """Expected cost of one detection. For a cascade or fallback it is the most it normally costs."""
        return sum(self.models[m].cost(*self.models[m].typical_tokens) for m in self.routes[route].models)


def immich_people() -> list[str]:
    """Whose Immich keys are here."""
    try:
        return [str(k) for k in json.loads(os.environ.get("IMMICH_API_KEYS") or "{}")]
    except ValueError:
        return []


def immich_key(settings: Settings, user) -> str | None:
    """This person's own Immich key: from IMMICH_API_KEYS, which is JSON {user id: key}, or the variable named in the settings."""
    try:
        every = json.loads(os.environ.get("IMMICH_API_KEYS") or "{}")
    except ValueError:
        raise RuntimeError("IMMICH_API_KEYS is not JSON") from None  # its text would hold the keys
    name = settings.immich_keys.get(str(user))
    return every.get(str(user)) or (os.environ.get(name) if name else None) or None


def cloud_allowed(mode: ConsentMode, user_choice: bool | None) -> bool:
    if user_choice is not None:
        return user_choice
    return mode is ConsentMode.OPT_OUT


def env_secret(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"environment variable {name} is not set")
    return value
