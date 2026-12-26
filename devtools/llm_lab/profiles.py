"""Validated model profiles."""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

import tomllib

DIRECTORY = Path(__file__).resolve().parent / "profiles"
NAMES = ("small", "large")
_OPTIONS = {"num_ctx": int, "num_predict": int, "temperature": float}
_LIMITS = {"timeout_seconds": int, "max_rounds": int, "max_calls": int}


@dataclass(frozen=True, slots=True)
class Profile:
    name: str
    requested: str
    aliases: tuple[str, ...]
    think: bool | None
    options: dict[str, float]
    timeout_seconds: int
    max_rounds: int
    max_calls: int

    def override(self, **changes: object) -> Profile:
        options = dict(self.options)
        if (temperature := changes.pop("temperature", None)) is not None:
            options["temperature"] = temperature
        return replace(self, options=options, **{k: v for k, v in changes.items() if v is not None})


def _section(data: dict, name: str, fields: dict[str, type]) -> dict:
    section = data.get(name)
    if not isinstance(section, dict) or set(section) != set(fields):
        raise ValueError(f"[{name}] must define exactly: {', '.join(fields)}")
    for key, kind in fields.items():
        value = section[key]
        if isinstance(value, bool) or not isinstance(value, (int, kind)) or value < 0 or (kind is int and value == 0):
            raise ValueError(f"{name}.{key} is out of range")
    return section


def load_profile(name: str, directory: Path = DIRECTORY) -> Profile:
    data = tomllib.loads((directory / f"{name}.toml").read_text(encoding="utf-8"))
    if set(data) - {"requested", "aliases", "think", "options", "limits"}:
        raise ValueError("the profile has unknown fields")
    if not isinstance(data.get("requested"), str) or not isinstance(data.get("aliases"), list):
        raise ValueError("requested must be a string and aliases a list")
    options, limits = _section(data, "options", _OPTIONS), _section(data, "limits", _LIMITS)
    return Profile(name, data["requested"], tuple(data["aliases"]), data.get("think"), options, **limits)
