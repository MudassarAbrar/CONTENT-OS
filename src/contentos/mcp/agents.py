"""Who may connect to the CONTENT OS MCP server, and to which tools.

Only two agents have a reason to reach the read-only server:

* **Researcher** needs ``search_topic`` and ``fetch_source``.
* **Analyst** needs ``read_metrics``.

Every other agent gets no connection.  The allowlist is checked twice: once when
the adapter is constructed and again before each call, so a bug in an agent loop
cannot widen its own permissions.
"""

from __future__ import annotations

MCP_AGENT_ALLOWLISTS: dict[str, tuple[str, ...]] = {
    "researcher": ("search_topic", "fetch_source"),
    "analyst": ("read_metrics",),
}

ALL_TOOL_NAMES = ("search_topic", "fetch_source", "read_metrics")


class MCPError(RuntimeError):
    """Base class for MCP adapter failures."""


class MCPAllowlistError(MCPError):
    """Raised when an agent or a call is outside the allowlist."""


class MCPConnectionError(MCPError):
    """Raised when the adapter is used outside its async context."""


def assert_agent_can_connect(agent: str) -> tuple[str, ...]:
    """Return the allowlist or raise for an agent with no MCP access."""
    try:
        return MCP_AGENT_ALLOWLISTS[agent]
    except KeyError as exc:
        raise MCPAllowlistError(
            f"agent {agent!r} is not allowed to connect to the MCP server"
        ) from exc
