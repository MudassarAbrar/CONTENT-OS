"""Async MCP client adapter used by the Researcher and Analyst agents.

Usage::

    async with MCPAdapter(Path("server.py"), agent="analyst") as client:
        payload = await client.ainvoke("read_metrics", {"campaign_id": "..."})

The adapter owns four responsibilities that an agent should not have to repeat:

* **Allowlist** - only the names in the agent's list can be called.
* **Latency** - measured around the actual MCP call.
* **Error category** - transport, timeout, tool error or schema problem.
* **Schema validity** - checked before the payload reaches the model.

It never logs arguments or returned text.  ``as_langchain_tools`` turns the same
allowlisted tools into LangChain ``StructuredTool`` objects, so an agent can bind
them and call ``await tool.ainvoke({...})``.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any, Mapping, Sequence

from fastmcp import Client
from fastmcp.client.transports import PythonStdioTransport
from langchain_core.tools import BaseTool, StructuredTool

from contentos.mcp.agents import (
    MCP_AGENT_ALLOWLISTS,
    MCPAllowlistError,
    MCPConnectionError,
    MCPError,
    assert_agent_can_connect,
)
from contentos.mcp.audit import DEFAULT_AUDIT_LOG, AuditRecord, append_audit, classify
from contentos.mcp.schemas import model_from_input_schema, validate_tool_result
from contentos.settings import PROJECT_ROOT


class MCPProtocolError(MCPError):
    """Raised when a tool result is not a valid payload for that tool."""


def resolve_server_path(server: str | Path) -> Path:
    """Resolve ``Path("server.py")`` from the project root's ``mcp`` folder."""
    candidate = Path(server).expanduser()
    if candidate.is_absolute():
        resolved = candidate.resolve()
    elif candidate.exists():
        resolved = candidate.resolve()
    else:
        resolved = (PROJECT_ROOT / "mcp" / candidate).resolve()
    if not resolved.is_file():
        raise FileNotFoundError(f"MCP server not found: {resolved}")
    return resolved


def _unwrap(result: Any) -> Any:
    """Return the Python value from a FastMCP CallToolResult."""
    data = getattr(result, "data", None)
    if data is not None:
        return data
    structured = getattr(result, "structured_content", None)
    if structured is not None:
        return structured
    blocks = getattr(result, "content", None) or []
    texts = [str(getattr(block, "text", "")) for block in blocks if getattr(block, "text", None)]
    if not texts:
        return None
    joined = "\n".join(texts)
    try:
        return json.loads(joined)
    except json.JSONDecodeError:
        return joined


class MCPAdapter:
    """One MCP connection with an agent allowlist and an audit log."""

    def __init__(
        self,
        server: str | Path,
        *,
        agent: str | None = None,
        allowlist: Sequence[str] | None = None,
        audit_log: str | Path | None = None,
        env: Mapping[str, str] | None = None,
        timeout: float = 30.0,
    ) -> None:
        self.server = resolve_server_path(server)
        self.agent = agent
        if agent is not None:
            names = assert_agent_can_connect(agent)
            if allowlist is not None and tuple(allowlist) != names:
                raise MCPAllowlistError(
                    f"explicit allowlist {tuple(allowlist)!r} does not match "
                    f"agent {agent!r} ({names!r})"
                )
            self.allowlist: tuple[str, ...] = names
        elif allowlist is not None:
            self.allowlist = tuple(allowlist)
        else:
            # Discovery-only: list tools/resources/prompts, but do not call.
            self.allowlist = ()
        self.audit_log = Path(audit_log) if audit_log is not None else DEFAULT_AUDIT_LOG
        self.env = dict(env) if env is not None else None
        self.timeout = timeout
        self._client: Client | None = None
        self._tool_infos: dict[str, Any] = {}

    # -- lifecycle ---------------------------------------------------------

    async def __aenter__(self) -> "MCPAdapter":
        # The stdio child only receives a minimal default environment, so pass
        # the project's own environment explicitly.  Otherwise settings such as
        # CONTENTOS_METRICS_DB or TAVILY_API_KEY never reach the server.  Values
        # stay in process memory; none of them are written to the audit log.
        child_env = {**os.environ, **(self.env or {})}
        transport = PythonStdioTransport(str(self.server), env=child_env)
        client = Client(transport, timeout=self.timeout)
        self._client = client
        await client.__aenter__()
        infos = await client.list_tools()
        self._tool_infos = {info.name: info for info in infos}
        missing = [name for name in self.allowlist if name not in self._tool_infos]
        if missing:
            await client.__aexit__(None, None, None)
            self._client = None
            raise MCPAllowlistError(
                f"allowlist names tools the server does not expose: {missing}"
            )
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        client, self._client = self._client, None
        self._tool_infos = {}
        if client is not None:
            await client.__aexit__(exc_type, exc, tb)

    def _require_client(self) -> Client:
        if self._client is None:
            raise MCPConnectionError("use MCPAdapter inside 'async with'")
        return self._client

    # -- discovery ---------------------------------------------------------

    async def list_tool_names(self) -> list[str]:
        """Return every tool the server exposes, sorted."""
        self._require_client()
        return sorted(self._tool_infos)

    async def list_tools(self) -> list[Any]:
        """Return the raw MCP tool definitions the server exposes."""
        self._require_client()
        return list(self._tool_infos.values())

    async def list_resources(self) -> list[Any]:
        return await self._require_client().list_resources()

    async def list_prompts(self) -> list[Any]:
        return await self._require_client().list_prompts()

    async def read_resource(self, uri: str) -> Any:
        """Read a resource and decode JSON when the server returns JSON text."""
        blocks = await self._require_client().read_resource(uri)
        texts = [str(getattr(block, "text", "")) for block in blocks]
        if len(texts) == 1:
            try:
                return json.loads(texts[0])
            except json.JSONDecodeError:
                return texts[0]
        return texts

    async def prompt_text(self, name: str, arguments: Mapping[str, Any]) -> str:
        """Return the text of a rendered prompt."""
        result = await self._require_client().get_prompt(name, dict(arguments))
        parts: list[str] = []
        for message in result.messages:
            content = message.content
            text = getattr(content, "text", None)
            if text is not None:
                parts.append(str(text))
            elif isinstance(content, str):
                parts.append(content)
        return "\n".join(parts)

    # -- calls -------------------------------------------------------------

    async def ainvoke(
        self,
        name: str,
        args: Mapping[str, Any] | None = None,
    ) -> Any:
        """Call one allowlisted tool and return its JSON payload."""
        client = self._require_client()
        if name not in self._tool_infos:
            raise MCPError(f"server does not expose a tool named {name!r}")
        if name not in self.allowlist:
            self._write_audit(
                tool=name,
                ok=False,
                error_category="allowlist",
                latency_ms=0.0,
                schema_valid=False,
                schema_problems=("call is outside the agent allowlist",),
            )
            raise MCPAllowlistError(
                f"agent {self.agent!r} may not call {name!r}; "
                f"allowed: {list(self.allowlist)}"
            )

        arguments = dict(args or {})
        started = time.perf_counter()
        payload: Any = None
        error: BaseException | None = None
        try:
            result = await client.call_tool(name, arguments)
            payload = _unwrap(result)
        except Exception as exc:  # recorded, then re-raised below
            error = exc
        latency_ms = (time.perf_counter() - started) * 1000
        check = validate_tool_result(name, arguments, payload)
        category = classify(payload=payload, error=error, schema_valid=check.valid)
        self._write_audit(
            tool=name,
            ok=error is None and isinstance(payload, Mapping) and payload.get("ok") is True,
            error_category=category,
            latency_ms=latency_ms,
            schema_valid=check.valid,
            schema_problems=check.problems,
            output_chars=len(json.dumps(payload, ensure_ascii=False)) if payload is not None else 0,
        )
        if error is not None:
            raise error
        if not isinstance(payload, Mapping):
            raise MCPProtocolError(
                f"{name} returned {type(payload).__name__}, expected a JSON object"
            )
        if not check.valid:
            raise MCPProtocolError(
                f"{name} returned an invalid payload: {'; '.join(check.problems[:3])}"
            )
        return payload

    def _write_audit(self, **fields: Any) -> None:
        append_audit(
            self.audit_log,
            AuditRecord(
                tool=fields.pop("tool"),
                agent=self.agent,
                **fields,
            ),
        )

    # -- LangChain bridge --------------------------------------------------

    async def as_langchain_tools(self) -> list[BaseTool]:
        """Convert the allowlisted MCP tools into LangChain ``StructuredTool``s."""
        self._require_client()
        tools: list[BaseTool] = []
        for name in self.allowlist:
            info = self._tool_infos[name]

            async def _call(_name: str = name, **kwargs: Any) -> Any:
                return await self.ainvoke(_name, kwargs)

            tools.append(
                StructuredTool.from_function(
                    coroutine=_call,
                    name=name,
                    description=info.description or f"MCP tool {name}",
                    args_schema=model_from_input_schema(name, info.inputSchema),
                )
            )
        return tools


def connect(
    agent: str,
    server: str | Path = Path("server.py"),
    **kwargs: Any,
) -> MCPAdapter:
    """Agent-facing factory; refuses every agent except Researcher and Analyst."""
    assert_agent_can_connect(agent)
    return MCPAdapter(server, agent=agent, **kwargs)


__all__ = [
    "MCPAdapter",
    "MCPAllowlistError",
    "MCPConnectionError",
    "MCPError",
    "MCPProtocolError",
    "MCP_AGENT_ALLOWLISTS",
    "connect",
    "resolve_server_path",
]
