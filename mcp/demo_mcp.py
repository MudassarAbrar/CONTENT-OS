"""Offline demonstration of the CONTENT OS MCP server.

Run from the project root:

    python mcp/demo_mcp.py

It shows discovery, the two agent allowlists, real calls (search without a key,
an SSRF block, metrics), the resource and prompt, a failed database write and the
metadata-only audit log.  It never publishes and never needs a network.
"""

from __future__ import annotations

import asyncio
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
for entry in (ROOT, SRC):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from contentos.mcp.agents import MCPAllowlistError  # noqa: E402
from contentos.mcp.audit import read_audit, summarize  # noqa: E402
from contentos.mcp.client import MCPAdapter, connect  # noqa: E402
from contentos.mcp.config import (  # noqa: E402
    DEFAULT_CONFIG_PATH,
    build_multi_server_config,
    load_multi_server_config,
)
from contentos.mcp.metrics import (  # noqa: E402
    DEFAULT_DB_PATH,
    open_read_only,
    sample_metrics_rows,
    seed_metrics_db,
)

SERVER = Path("server.py")


def heading(title: str) -> None:
    print("\n" + "=" * 72)
    print(title)
    print("=" * 72)


async def discovery() -> None:
    heading("2. Discovery over stdio: MCPAdapter(Path('server.py'))")
    async with MCPAdapter(SERVER) as client:
        tools = await client.list_tools()
        print(f"tools ({len(tools)}):")
        for tool in tools:
            annotations = getattr(tool, "annotations", None)
            read_only = getattr(annotations, "readOnlyHint", None) if annotations else None
            print(f"  {tool.name:14} readOnly={read_only}  {tool.description.splitlines()[0]}")
        print("resources:", [str(item.uri) for item in await client.list_resources()])
        print("prompts:  ", [item.name for item in await client.list_prompts()])

        profiles = await client.read_resource("contentos://platform-profiles")
        print("profile ids:", sorted(profiles["profiles"]))
        prompt = await client.prompt_text(
            "campaign_brief",
            {
                "topic": "Documenting a repeatable content workflow",
                "audience": "small marketing teams",
                "objective": "save time",
                "platform": "linkedin",
            },
        )
        print("brief prompt:", prompt.splitlines()[0])


async def calls() -> None:
    heading("3. Researcher allowlist: search_topic and fetch_source")
    async with connect("researcher") as client:
        print("allowed:", client.allowlist)
        print("search without a key:", await client.ainvoke("search_topic", {"query": "content workflow"}))
        print("SSRF attempt:", await client.ainvoke("fetch_source", {"url": "http://127.0.0.1/admin"}))
        try:
            await client.ainvoke("read_metrics", {"campaign_id": "campaign-2026-01"})
        except MCPAllowlistError as exc:
            print("blocked call:", exc)

    heading("4. Analyst allowlist: read_metrics")
    async with connect("analyst") as client:
        payload = await client.ainvoke(
            "read_metrics", {"campaign_id": "campaign-2026-01", "limit": 4}
        )
        data = payload["data"]
        print("count:", data["count"], "empty:", data["empty"])
        print("first row:", data["rows"][0])
        print("provenance:", data["provenance"])
        missing = await client.ainvoke("read_metrics", {"campaign_id": "campaign-does-not-exist"})
        print("unknown campaign:", {"ok": missing["ok"], "empty": missing["data"]["empty"]})
        tools = await client.as_langchain_tools()
        print("LangChain bridge:", [(tool.name, sorted(tool.args_schema.model_json_schema()["properties"])) for tool in tools])
        via_tool = await tools[0].ainvoke({"campaign_id": "campaign-2026-01", "limit": 1})
        print("await tool.ainvoke:", via_tool["data"]["count"], "row")


async def permissions_and_write() -> None:
    heading("5. Other agents cannot connect; the database cannot be written")
    for agent in ("manager", "hook-writer", "script-writer", "designer", "publisher"):
        try:
            connect(agent)
        except MCPAllowlistError as exc:
            print(f"  {agent:13} refused: {exc}")

    connection = open_read_only(DEFAULT_DB_PATH)
    try:
        connection.execute(
            "INSERT INTO metrics (campaign_id, platform, metric, value, captured_at, source) "
            "VALUES ('x', 'linkedin', 'clicks', 1, '2026-12-11', 'demo')"
        )
        print("WRITE SUCCEEDED - this would be a bug")
    except sqlite3.OperationalError as exc:
        print("write attempt failed as required:", exc)
    finally:
        connection.close()


def config() -> None:
    heading("1. Multi-server config (remote docs server disabled by default)")
    raw = load_multi_server_config(DEFAULT_CONFIG_PATH)
    for name, entry in raw["mcpServers"].items():
        print(f"  {name:11} enabled={entry.get('enabled', True)!s:5} transport={entry.get('transport')}")
    print("connected by default:", build_multi_server_config()["mcpServers"].keys())
    print("with remote enabled: ", build_multi_server_config(include_remote=True)["mcpServers"].keys())


def audit() -> None:
    heading("6. Audit log: latency, error category, schema validity")
    records = read_audit(Path(ROOT / "data" / "logs" / "mcp_calls.jsonl"))
    print("categories:", summarize(records))
    for record in records[-4:]:
        print(
            f"  {record['tool']:14} agent={record['agent']!s:10} ok={record['ok']!s:5} "
            f"category={record['error_category']:22} latency={record['latency_ms']:7.2f}ms "
            f"schema_valid={record['schema_valid']}"
        )
    print("no arguments or returned text are stored in this log.")


def main() -> int:
    if not DEFAULT_DB_PATH.is_file():
        seed_metrics_db(DEFAULT_DB_PATH, sample_metrics_rows())
        print(f"seeded {DEFAULT_DB_PATH}")

    config()
    asyncio.run(discovery())
    asyncio.run(calls())
    asyncio.run(permissions_and_write())
    audit()
    print("\nDemo complete. No publish tool exists and no network call was made.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
