"""Per-agent tool allowlists: least privilege, checked before binding.

``publish_or_simulate`` is absent from ``MODEL_TOOLS`` on purpose.  The
Publisher agent calls it from fixed code; no chat model may select it.  A test
asserts that every other tool appears in at least one allowlist and that the
publisher has none.
"""

from __future__ import annotations

from typing import Sequence

from langchain_core.tools import BaseTool

from contentos.rag.tool import rag_tool
from contentos.tools.browser import read_public_page
from contentos.tools.content import (
    calculate_rate,
    judge_quality,
    render_template,
    validate_caption,
    validate_hook,
    validate_image,
    validate_sources,
)
from contentos.tools.metrics import (
    compare_metrics,
    load_metrics_csv,
    read_metrics,
)
from contentos.tools.web import fetch_source, search_topic

MODEL_TOOLS: tuple[BaseTool, ...] = (
    search_topic,
    fetch_source,
    validate_sources,
    read_public_page,
    validate_hook,
    validate_caption,
    judge_quality,
    render_template,
    validate_image,
    calculate_rate,
    read_metrics,
    load_metrics_csv,
    compare_metrics,
    rag_tool,
)

TOOL_REGISTRY: dict[str, BaseTool] = {tool.name: tool for tool in MODEL_TOOLS}

AGENT_TOOL_NAMES: dict[str, tuple[str, ...]] = {
    "manager": ("judge_quality", "rag_tool"),
    "researcher": (
        "search_topic",
        "fetch_source",
        "validate_sources",
        "read_public_page",
    ),
    "hook-writer": ("validate_hook", "rag_tool"),
    "script-writer": ("validate_caption", "validate_sources", "rag_tool"),
    "designer": ("render_template", "validate_image", "rag_tool"),
    "analyst": (
        "read_metrics",
        "load_metrics_csv",
        "compare_metrics",
        "calculate_rate",
    ),
    "publisher": (),
}


class AllowlistError(RuntimeError):
    """Raised when an allowlist names a tool that does not exist."""


def tool_names_for_agent(agent: str) -> tuple[str, ...]:
    """Return the allowlisted names for ``agent``; unknown agents get nothing."""
    try:
        return AGENT_TOOL_NAMES[agent]
    except KeyError as exc:
        raise AllowlistError(f"unknown agent {agent!r}") from exc


def tools_for_agent(agent: str) -> tuple[BaseTool, ...]:
    """Return the actual tool objects for ``agent``.

    Raises:
        AllowlistError: if the agent is unknown or an allowlist name has no tool.
    """
    names = tool_names_for_agent(agent)
    missing = [name for name in names if name not in TOOL_REGISTRY]
    if missing:
        raise AllowlistError(f"agent {agent!r} names unknown tools: {missing}")
    return tuple(TOOL_REGISTRY[name] for name in names)


def assert_subset(bound: Sequence[BaseTool], agent: str) -> None:
    """Refuse to bind a tool outside the agent's allowlist."""
    allowed = set(tool_names_for_agent(agent))
    extra = sorted({tool.name for tool in bound} - allowed)
    if extra:
        raise AllowlistError(f"agent {agent!r} is not allowed to use {extra}")
