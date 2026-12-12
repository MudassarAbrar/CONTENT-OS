"""Load the frozen research excerpts and mock adapters used by the evaluators."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from contentos.settings import PROJECT_ROOT

FIXTURE_ROOT = PROJECT_ROOT / "data" / "datasets" / "fixtures"


class FixtureError(RuntimeError):
    """Raised when a required frozen fixture is missing."""


@lru_cache(maxsize=1)
def load_fixtures(root: Path = FIXTURE_ROOT) -> dict[str, Any]:
    """Return fixtures indexed by id, plus the raw lists.

    Research, captions, metrics and states are lists of objects with a
    ``fixture_id``.  Approvals and adapters are dictionaries keyed by id.
    """
    if not root.is_dir():
        raise FixtureError(
            f"fixture directory not found: {root}; run "
            "`python scripts/build_eval_datasets.py` first"
        )
    fixtures: dict[str, Any] = {}
    for name in ("research", "captions", "metrics", "states", "scenarios", "rag"):
        path = root / f"{name}.json"
        if not path.is_file():
            raise FixtureError(f"missing fixture file: {path}")
        items = json.loads(path.read_text(encoding="utf-8"))
        fixtures[name] = {item["fixture_id"]: item for item in items}
    for name in ("approvals", "adapters"):
        path = root / f"{name}.json"
        if not path.is_file():
            raise FixtureError(f"missing fixture file: {path}")
        fixtures[name] = json.loads(path.read_text(encoding="utf-8"))
    fixtures["all"] = {
        item_id: item
        for group in ("research", "captions", "metrics", "states", "scenarios", "rag")
        for item_id, item in fixtures[group].items()
    }
    fixtures["all"].update(fixtures["approvals"])
    fixtures["all"].update(fixtures["adapters"])
    return fixtures


def get_fixture(kind: str, fixture_id: str) -> dict[str, Any]:
    fixtures = load_fixtures()
    try:
        return fixtures[kind][fixture_id]
    except KeyError as exc:
        raise FixtureError(f"unknown {kind} fixture {fixture_id!r}") from exc


def clear_fixture_cache() -> None:
    load_fixtures.cache_clear()
