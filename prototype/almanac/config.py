"""Instance settings. Secrets come from the environment only, never from the config file."""
from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum
from pathlib import Path


class ConsentMode(StrEnum):
    OPT_IN = "opt_in"    # nothing goes to the cloud until the user says yes
    OPT_OUT = "opt_out"  # everything may, unless the user says no


@dataclass(frozen=True)
class Settings:
    consent_mode: ConsentMode = ConsentMode.OPT_IN
    date_floor: date = date(2022, 1, 1)
    budget_usd: float = 0.0
    # container path prefix -> host path prefix
    path_map: dict[str, str] = field(default_factory=dict)
    immich_url: str | None = None

    @classmethod
    def load(cls, path: Path) -> "Settings":
        raw = tomllib.loads(Path(path).read_text())
        unknown = set(raw) - set(cls.__dataclass_fields__)
        if unknown:
            raise ValueError(f"unknown settings: {sorted(unknown)}")
        if "consent_mode" in raw:
            raw["consent_mode"] = ConsentMode(raw["consent_mode"])
        return cls(**raw)


def cloud_allowed(mode: ConsentMode, user_choice: bool | None) -> bool:
    if user_choice is not None:
        return user_choice
    return mode is ConsentMode.OPT_OUT


def env_secret(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"environment variable {name} is not set")
    return value
