"""Typed, JSON-safe results shared by every CONTENT OS tool.

A tool never returns a bare string for an expected failure.  It returns::

    {"ok": True,  "data": {...}}
    {"ok": False, "error": {"code": "...", "message": "...", "retryable": ...}}

The distinction matters.  A model can read ``blocked_address`` and decide to
stop; it cannot inspect a Python exception.  An unexpected exception is turned
into ``tool_crash`` by the graph wrapper, so one broken tool does not kill the
whole run either.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Literal, Mapping

#: Every expected failure has one of these codes.  Keep the list small and
#: stable: the model's recovery prompt and the tests both key off it.
ErrorCode = Literal[
    "blocked_address",
    "blocked_domain",
    "database_error",
    "decode_error",
    "empty_content",
    "http_error",
    "invalid_input",
    "invalid_output",
    "judge_error",
    "login_required",
    "missing_key",
    "network_error",
    "not_found",
    "render_failed",
    "robots_disallowed",
    "timeout",
    "too_many_redirects",
    "tool_crash",
    "unsupported_content_type",
    "unsupported_scheme",
    "output_check_failed",
]


@dataclass(frozen=True)
class ToolError:
    """A failure the caller is allowed to see and act on.

    ``details`` must never contain a secret, a full URL with credentials or a
    raw provider response.  It is for short, safe context such as a status code
    or a host name.
    """

    code: ErrorCode
    message: str
    retryable: bool = False
    details: Mapping[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "message": self.message,
            "retryable": self.retryable,
            "details": dict(self.details),
        }


def ok(data: Any, **extra: Any) -> dict[str, Any]:
    """Return a successful tool payload."""
    payload: dict[str, Any] = {"ok": True, "data": data}
    payload.update(extra)
    return payload


def fail(error: ToolError) -> dict[str, Any]:
    """Return a failed tool payload."""
    return {"ok": False, "error": error.as_dict()}


def crash_tool_message(exc: Exception) -> str:
    """Convert an unexpected tool exception into a readable ToolMessage.

    This is the ``handle_tool_errors`` callback for ``ToolNode``.  It keeps the
    graph alive and gives the model a chance to choose a different action.  The
    traceback is deliberately omitted: it is noise to the model and can leak
    local paths.
    """
    detail = str(exc).strip() or "no message"
    return json.dumps(
        fail(
            ToolError(
                code="tool_crash",
                message=f"{type(exc).__name__}: {detail}",
                retryable=False,
            )
        ),
        ensure_ascii=False,
    )
