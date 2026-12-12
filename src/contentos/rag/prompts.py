"""Load the brand-book RAG prompts from ``DOCS/SYSTEM_PROMPTS.md``.

The Markdown file stays the single reviewable source of truth.  A missing or
duplicated ``## rag:<name>`` block raises instead of silently falling back to a
generic prompt, exactly like the judge prompt loader.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from contentos.settings import PROJECT_ROOT

PROMPT_PATH = PROJECT_ROOT / "DOCS" / "SYSTEM_PROMPTS.md"

RAG_PROMPT_KEYS: tuple[str, ...] = (
    "answer",
    "direct-answer",
    "brand-image-describer",
    "crag-grader",
    "query-rewriter",
    "self-check",
    "agentic-plan",
)

_BLOCK_RE = re.compile(
    r"^## rag:([a-z0-9-]+)\s*\n+```text\n(.*?)\n```",
    re.MULTILINE | re.DOTALL,
)


class RagPromptError(RuntimeError):
    """Raised when the RAG prompt file is missing or malformed."""


@lru_cache(maxsize=1)
def load_rag_prompts(path: Path = PROMPT_PATH) -> dict[str, str]:
    if not path.is_file():
        raise RagPromptError(f"RAG prompt file not found: {path}")
    text = path.read_text(encoding="utf-8")
    prompts = {key: body.strip() for key, body in _BLOCK_RE.findall(text)}
    missing = set(RAG_PROMPT_KEYS) - set(prompts)
    if missing:
        raise RagPromptError(f"missing RAG prompt(s): {sorted(missing)}")
    duplicates = [
        key for key in prompts if text.count(f"## rag:{key}") > 1
    ]
    if duplicates:
        raise RagPromptError(f"duplicate RAG prompt(s): {duplicates}")
    return prompts


def rag_prompt(key: str) -> str:
    prompts = load_rag_prompts()
    try:
        return prompts[key]
    except KeyError as exc:
        raise RagPromptError(f"unknown RAG prompt {key!r}") from exc


def render_rag_prompt(key: str, **values: object) -> str:
    """Replace only the named ``{placeholder}`` tokens we pass in.

    The prompt text contains JSON examples such as ``{grade: ...}``; a normal
    ``str.format`` would treat those braces as fields and crash.
    """
    rendered = rag_prompt(key)
    for name, value in values.items():
        rendered = rendered.replace("{" + name + "}", str(value))
    return rendered


__all__ = [
    "PROMPT_PATH",
    "RAG_PROMPT_KEYS",
    "RagPromptError",
    "load_rag_prompts",
    "rag_prompt",
    "render_rag_prompt",
]
