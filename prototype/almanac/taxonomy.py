"""The lists a moment is described with: two-layer activities, and scene, subject, light and so on.

Defaults live in contracts/taxonomy. Users add their own as {"group": {"name", "activities": {id: text}}},
or {"@scene": {"activities": {id: text}}} for another list. Ids never change once stored.
"""
from __future__ import annotations

import copy
import tomllib
from functools import cache
from pathlib import Path

FOLDER = Path(__file__).resolve().parents[2] / "contracts" / "taxonomy"


@cache
def _defaults(name: str) -> dict:
    return tomllib.loads((FOLDER / f"{name}.toml").read_text())


def activities(own: dict | None = None) -> dict:
    out = copy.deepcopy(_defaults("activities"))
    for g, added in (own or {}).items():
        if not g.startswith("@"):
            out.setdefault(g, {"name": added["name"], "activities": {}})["activities"].update(added["activities"])
    return out


def facets(own: dict | None = None, for_provider: bool = False) -> dict:
    out = copy.deepcopy(_defaults("facets"))
    for g, added in (own or {}).items():
        if g.startswith("@") and g[1:] in out:
            for k, text in added["activities"].items():
                out[g[1:]]["options"].setdefault(k, text)
    return {f: v for f, v in out.items() if not (for_provider and v.get("local"))}


def merge(owns: list[dict]) -> dict:
    out: dict = {}
    for own in owns:
        for g, v in own.items():
            out.setdefault(g, {"name": v.get("name"), "activities": {}})["activities"].update(v["activities"])
    return out


def names(own: dict | None = None) -> dict[str, str]:
    """{"group/activity": text}"""
    ours, added = _defaults("activities"), {g: v for g, v in (own or {}).items() if not g.startswith("@")}  # nothing is copied: a page asks for this a few hundred times
    return {f"{g}/{k}": d for g in {**ours, **added} for k, d in {**ours.get(g, {}).get("activities", {}), **added.get(g, {}).get("activities", {})}.items()}


def vocabulary(own: dict | None = None) -> dict[str, set[str]]:
    """{list: every tag in it}"""
    return {"activity": set(names(own)), **{f: set(v["options"]) for f, v in facets(own).items()}}


def slug(text: str) -> str:
    return "".join(c if c.isalnum() else "_" for c in text.lower()).strip("_")


def tidy(text) -> str:
    """A name a person typed: one line, printable, short."""
    return "".join(c for c in " ".join(str(text).split()) if c.isprintable())[:60]
