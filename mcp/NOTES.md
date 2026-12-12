# MCP notes

## The three roles

- **Host** - the application that owns the conversation and launches or connects
  to servers. In production that is the CONTENT OS app; while developing, any MCP
  host (Claude Desktop, Open WebUI, LibreChat) can point at `mcp/server.py`.
- **Client** - the protocol connection inside the host. Here it is
  `contentos.mcp.client.MCPAdapter`, which wraps FastMCP's `Client`, enforces an
  agent allowlist, measures latency, checks the result schema and writes the
  audit line.
- **Server** - `mcp/server.py`, a `FastMCP("contentops")` process that exposes
  three read-only tools, one resource and one prompt. It has no publishing,
  insert or update tool.

## stdio vs Streamable HTTP

| | stdio | Streamable HTTP |
|---|---|---|
| Process | Host launches a child process | Server runs independently |
| Transport | stdin/stdout pipes | HTTP requests/responses |
| Clients | One client per process (simple) | Many clients, concurrent |
| Auth | Inherits the host's OS identity | Needs TLS + an auth provider |
| Best for | Local tools, this project | Shared or remote services |
| Gotcha | Anything on stdout that is not protocol corrupts the stream; logs go to stderr | Network exposure, CORS, auth, timeouts |

`mcp/server.py` uses stdio because it runs on the creator's machine and reads a
local SQLite file. The optional `docs` server in `mcp/servers.json` uses
Streamable HTTP because it would be a separate service. It is **disabled by
default** and is never allowed to publish.

## N+M integration

With **N servers and M clients**, connecting every pair directly creates `N x M`
connections and `N x M` trust decisions. The practical pattern is one client
catalog per host:

- Each server keeps its own transport, credentials and lifecycle.
- The host aggregates the catalogs. Tool names must not collide, so a multi-server
  config prefixes tools with the server name (`docs_search`, `contentops_read_metrics`).
- Policy stays on the client side: the Researcher binds only `search_topic` and
  `fetch_source`; the Analyst binds only `read_metrics`; no other agent connects.
- One audit log records every call, whichever server produced it.

This keeps the matrix at `N + M` code paths (one per server adapter, one per
client policy) instead of `N x M` bespoke integrations.

## Read-only guarantees

`read_metrics` opens SQLite with `file:...?mode=ro` **and** sets
`PRAGMA query_only=ON`. A write attempt fails with
`sqlite3.OperationalError: attempt to write a readonly database`. The server has
no write tool at all, so the database cannot be changed through MCP.

## Audit fields

Each line in `data/logs/mcp_calls.jsonl` has: `tool`, `agent`, `ok`,
`error_category`, `latency_ms`, `schema_valid`, `schema_problems`, `output_chars`,
`ts`. Arguments and returned text are **not** logged, so pages and metrics rows
cannot leak secrets into the trace.

## Adding the remote docs server

```powershell
$env:MCP_DOCS_ENABLED = "true"
$env:MCP_DOCS_URL = "https://docs.example.com/mcp"
```

Then build the config with `build_multi_server_config()`. Keep it read-only and
outside every agent allowlist until it has a typed-error contract, an output
check and an audit entry.
