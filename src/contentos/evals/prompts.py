"""Load the evaluator prompts from ``DOCS/SYSTEM_PROMPTS.md``.

The Markdown file is the single source of truth.  Parsing it here keeps the
reviewable prompt text and the executable judge in sync; a missing or duplicated
key raises instead of silently falling back to a generic prompt.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from contentos.settings import PROJECT_ROOT

PROMPT_PATH = PROJECT_ROOT / "DOCS" / "SYSTEM_PROMPTS.md"

_EXPECTED_KEYS = {
    "researcher",
    "hook-writer",
    "script-writer",
    "designer",
    "analyst",
    "manager",
    "publisher",
    "end-to-end",
    "rag",
}

_BLOCK_RE = re.compile(
    r"^## judge:([a-z0-9-]+)\s*\n+```text\n(.*?)\n```",
    re.MULTILINE | re.DOTALL,
)

_AGENT_BLOCK_RE = re.compile(
    r"^## agent:([a-z0-9-]+)\s*\n+```text\n(.*?)\n```",
    re.MULTILINE | re.DOTALL,
)

_EXPECTED_AGENT_KEYS = {
    "researcher",
    "hook-writer",
    "script-writer",
    "script-critic",
    "subagent-web-searcher",
    "subagent-source-verifier",
    "subagent-brand-site-browser",
}


class PromptError(RuntimeError):
    """Raised when the prompt file is missing or malformed."""


@lru_cache(maxsize=1)
def load_judge_prompts(path: Path = PROMPT_PATH) -> dict[str, str]:
    if not path.is_file():
        raise PromptError(f"judge prompt file not found: {path}")
    text = path.read_text(encoding="utf-8")
    prompts = {key: body.strip() for key, body in _BLOCK_RE.findall(text)}
    missing = _EXPECTED_KEYS - set(prompts)
    if missing:
        raise PromptError(f"missing judge prompt(s): {sorted(missing)}")
    duplicates = [key for key in prompts if text.count(f"## judge:{key}") > 1]
    if duplicates:
        raise PromptError(f"duplicate judge prompt(s): {duplicates}")
    return prompts


def judge_prompt(key: str) -> str:
    prompts = load_judge_prompts()
    try:
        return prompts[key]
    except KeyError as exc:
        raise PromptError(f"unknown judge prompt {key!r}") from exc


@lru_cache(maxsize=1)
def load_agent_prompts(path: Path = PROMPT_PATH) -> dict[str, str]:
    """Load the deep-agent and subagent prompts, refusing a partial file."""
    if not path.is_file():
        raise PromptError(f"agent prompt file not found: {path}")
    text = path.read_text(encoding="utf-8")
    prompts = {key: body.strip() for key, body in _AGENT_BLOCK_RE.findall(text)}
    missing = _EXPECTED_AGENT_KEYS - set(prompts)
    if missing:
        raise PromptError(f"missing agent prompt(s): {sorted(missing)}")
    duplicates = [key for key in prompts if text.count(f"## agent:{key}") > 1]
    if duplicates:
        raise PromptError(f"duplicate agent prompt(s): {duplicates}")
    return prompts


def agent_prompt(key: str) -> str:
    prompts = load_agent_prompts()
    try:
        return prompts[key]
    except KeyError as exc:
        raise PromptError(f"unknown agent prompt {key!r}") from exc
