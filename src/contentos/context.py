"""The runtime context shared by middleware, tools and memory.

``user_id`` and ``role`` belong here, not in a model-chosen tool argument.  The
host builds this object and passes it to ``invoke(..., context=...)``; tools
receive it through ``ToolRuntime[AgentContext]``.
"""

from __future__ import annotations

from pydantic import BaseModel


class AgentContext(BaseModel):
    """Runtime context that must not come from a model-chosen argument.

    ``browser_allowlist`` is the creator's explicit read-only browser allowlist.
    It belongs here, not in a tool argument: the model cannot widen its own
    browsing rights.  The brief fields are optional so existing agents keep
    working with the same context object.
    """

    platform: str = "linkedin"
    user_id: str | None = None
    role: str | None = None
    topic: str | None = None
    audience: str | None = None
    objective: str | None = None
    memories: str | None = None
    evaluator_feedback: str | None = None
    attempt: int = 1
    browser_allowlist: tuple[str, ...] = ()
    # B18 context-engineering: stage/agent tag for telemetry; never in prompts.
    agent_name: str | None = None


__all__ = ["AgentContext"]
