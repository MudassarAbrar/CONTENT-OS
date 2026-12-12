"""Multi-server MCP configuration, with the remote docs server off by default.

``mcp/servers.json`` is the human-readable file.  FastMCP accepts a config with a
``mcpServers`` mapping; this module filters disabled entries and makes the local
server path absolute so the config works from any working directory.

The remote server is an *optional* docs search endpoint over Streamable HTTP.  It
stays disabled unless ``MCP_DOCS_ENABLED=true`` or ``include_remote=True``.  A
remote server is read-only in this project and is never allowed to publish.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from contentos.settings import PROJECT_ROOT, env_bool, env_str

DEFAULT_CONFIG_PATH = PROJECT_ROOT / "mcp" / "servers.json"


def load_multi_server_config(path: str | Path | None = None) -> dict[str, Any]:
    """Load and lightly validate the raw multi-server config file."""
    target = Path(path) if path is not None else DEFAULT_CONFIG_PATH
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise FileNotFoundError(f"MCP config not found: {target}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"MCP config is not valid JSON: {target}: {exc}") from exc
    servers = raw.get("mcpServers")
    if not isinstance(servers, dict) or not servers:
        raise ValueError("MCP config must contain a non-empty 'mcpServers' object")
    return raw


def _local_server_args(entry: dict[str, Any]) -> list[str]:
    args: list[str] = []
    for argument in entry.get("args") or []:
        text = str(argument)
        if text.endswith("server.py"):
            args.append(str((PROJECT_ROOT / "mcp" / Path(text).name).resolve()))
        else:
            args.append(text)
    return args


def build_multi_server_config(
    *,
    include_remote: bool | None = None,
    docs_url: str | None = None,
    path: str | Path | None = None,
) -> dict[str, Any]:
    """Return a FastMCP-ready config with disabled servers filtered out."""
    raw = load_multi_server_config(path)
    remote_enabled = (
        env_bool("MCP_DOCS_ENABLED", False)
        if include_remote is None
        else bool(include_remote)
    )
    remote_url = docs_url or env_str("MCP_DOCS_URL") or "http://127.0.0.1:8765/mcp"

    servers: dict[str, dict[str, Any]] = {}
    for name, entry in raw["mcpServers"].items():
        if not isinstance(entry, dict):
            raise ValueError(f"MCP server {name!r} must be an object")
        if name == "docs":
            # The file records the default (off); an explicit include/environment
            # flag is what actually enables this optional remote server.
            enabled = remote_enabled
        else:
            enabled = bool(entry.get("enabled", True))
        if not enabled:
            continue
        clean = {
            key: value
            for key, value in entry.items()
            if key not in {"enabled", "note", "transport"}
        }
        if name == "contentops":
            clean["command"] = sys.executable
            clean["args"] = _local_server_args(clean)
        if name == "docs":
            clean["url"] = remote_url
        servers[name] = clean
    return {"mcpServers": servers}


def enabled_server_names(**kwargs: Any) -> list[str]:
    """Names that would actually be connected, for demos and tests."""
    return sorted(build_multi_server_config(**kwargs)["mcpServers"])
