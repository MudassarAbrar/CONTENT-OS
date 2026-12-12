"""Small, dependency-free helpers for reading settings from the environment."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Final

PROJECT_ROOT: Final[Path] = Path(__file__).resolve().parents[2]

_TRUE: Final[frozenset[str]] = frozenset({"1", "true", "yes", "on"})
_FALSE: Final[frozenset[str]] = frozenset({"0", "false", "no", "off", ""})


def env_str(name: str, default: str | None = None) -> str | None:
    """Return a stripped environment value, treating blank values as unset."""
    raw = os.getenv(name)
    if raw is None:
        return default
    value = raw.strip()
    return value or default


def env_bool(name: str, default: bool = False) -> bool:
    """Parse a boolean environment flag.

    Anything other than a known true/false spelling raises, so a typo cannot
    silently turn caching or logging on or off.
    """
    raw = env_str(name)
    if raw is None:
        return default
    lowered = raw.casefold()
    if lowered in _TRUE:
        return True
    if lowered in _FALSE:
        return False
    msg = f"{name} must be a boolean (true/false), got {raw!r}"
    raise ValueError(msg)


def env_float(name: str, default: float) -> float:
    """Parse a float environment value."""
    raw = env_str(name)
    if raw is None:
        return default
    try:
        return float(raw)
    except ValueError as exc:
        msg = f"{name} must be a number, got {raw!r}"
        raise ValueError(msg) from exc


def env_int(name: str, default: int) -> int:
    """Parse an integer environment value."""
    raw = env_str(name)
    if raw is None:
        return default
    try:
        return int(raw)
    except ValueError as exc:
        msg = f"{name} must be an integer, got {raw!r}"
        raise ValueError(msg) from exc


def resolve_project_path(value: str | Path) -> Path:
    """Resolve a path relative to the project root, not the current directory."""
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    return path
