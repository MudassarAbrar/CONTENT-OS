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

_HELPER_BLOCK_RE = re.compile(
    r"^## helper:([a-z0-9-]+)\s*\n+```text\n(.*?)\n```",
    re.MULTILINE | re.DOTALL,
)

_EXPECTED_AGENT_KEYS = {
    "manager",
    "researcher",
    "hook-writer",
    "script-writer",
    "designer",
    "analyst",
    "publisher",
    "script-critic",
    "subagent-web-searcher",
    "subagent-source-verifier",
    "subagent-brand-site-browser",
}

_EXPECTED_HELPER_KEYS = {
    "entry-router",
    "memory-extractor",
    "conversation-summarizer",
    "input-guardrail",
    "output-guardrail",
}

_AGENT_CONTEXT = {
    "manager": {
        "brief": "the current campaign brief supplied in the task message",
        "profile_registry": "the available platform profiles supplied by the host",
        "state_summary": "the current campaign state supplied by the host",
        "gate_feedback": "the most recent gate feedback, if any",
        "memories": "the creator preferences supplied by the host",
        "recommendations": "the recommendations supplied by the host",
        "evaluator_feedback": "none on the first attempt",
        "attempt": "the attempt number supplied by the host",
    },
    "researcher": {
        "topic": "the topic supplied in the task message",
        "audience": "the audience supplied in the task message",
        "objective": "the objective supplied in the task message",
        "platform_profile": "the active platform profile supplied by the host",
        "memories": "the creator preferences supplied by the host",
        "evaluator_feedback": "none on the first attempt",
        "attempt": "the attempt number supplied by the host",
    },
    "hook-writer": {
        "research_results": "the validated research supplied in the task message",
        "audience": "the audience supplied in the task message",
        "objective": "the objective supplied in the task message",
        "platform_profile": "the active platform profile supplied by the host",
        "memories": "the creator preferences supplied by the host",
        "skill": "the platform rules supplied by the host",
        "evaluator_feedback": "none on the first attempt",
        "attempt": "the attempt number supplied by the host",
    },
    "script-writer": {
        "research_results": "the validated research supplied in the task message",
        "selected_hook": "the approved hook supplied in the task message",
        "platform_profile": "the active platform profile supplied by the host",
        "brand_guidelines": "the brand guidance supplied by the host",
        "memories": "the creator preferences supplied by the host",
        "skill": "the platform rules supplied by the host",
        "evaluator_feedback": "none on the first attempt",
        "attempt": "the attempt number supplied by the host",
    },
    "designer": {
        "generated_content": "the approved caption supplied in the task message",
        "visual_brief": "the visual brief supplied by the host",
        "brand_palette": "the brand palette supplied by the host",
        "platform_profile": "the active platform profile supplied by the host",
        "brand_context": "the brand notes supplied by the host",
        "evaluator_feedback": "none on the first attempt",
        "attempt": "the attempt number supplied by the host",
    },
    "analyst": {
        "metrics": "the supplied metrics rows",
        "provenance": "the metrics provenance supplied by the host",
        "objective": "the campaign objective supplied by the host",
        "memories": "relevant campaign history supplied by the host",
        "evaluator_feedback": "none on the first attempt",
        "attempt": "the attempt number supplied by the host",
    },
    "publisher": {
        "approved_content": "the approved content supplied by the host",
        "asset": "the approved asset supplied by the host",
        "platform_profile": "the active platform profile supplied by the host",
        "destination": "the destination supplied by the host",
        "schedule": "the requested schedule supplied by the host",
        "approval_record": "the approval record supplied by the host",
        "adapter_result": "the publishing adapter result supplied by the host",
        "evaluator_feedback": "none on the first attempt",
        "attempt": "the attempt number supplied by the host",
    },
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


def render_agent_prompt(key: str) -> str:
    """Render a role prompt with neutral descriptions for runtime context slots."""
    try:
        values = _AGENT_CONTEXT[key]
    except KeyError as exc:
        raise PromptError(f"no runtime context mapping for agent prompt {key!r}") from exc
    rendered = agent_prompt(key)
    for name, value in values.items():
        rendered = rendered.replace("{" + name + "}", value)
    missing = sorted(set(re.findall(r"\{([a-z_][a-z0-9_]*)\}", rendered)))
    if missing:
        raise PromptError(f"unresolved placeholder(s) in agent prompt {key!r}: {missing}")
    return rendered


@lru_cache(maxsize=1)
def load_helper_prompts(path: Path = PROMPT_PATH) -> dict[str, str]:
    """Load helper prompt references, refusing a partial or duplicated registry."""
    if not path.is_file():
        raise PromptError(f"helper prompt file not found: {path}")
    text = path.read_text(encoding="utf-8")
    prompts = {key: body.strip() for key, body in _HELPER_BLOCK_RE.findall(text)}
    missing = _EXPECTED_HELPER_KEYS - set(prompts)
    if missing:
        raise PromptError(f"missing helper prompt(s): {sorted(missing)}")
    duplicates = [key for key in prompts if text.count(f"## helper:{key}") > 1]
    if duplicates:
        raise PromptError(f"duplicate helper prompt(s): {duplicates}")
    return prompts


def helper_prompt(key: str) -> str:
    prompts = load_helper_prompts()
    try:
        return prompts[key]
    except KeyError as exc:
        raise PromptError(f"unknown helper prompt {key!r}") from exc
