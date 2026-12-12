"""MCP client adapter: allowlists, LangChain bridge, audit log, multi-server config."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from contentos.mcp.agents import MCPAllowlistError, MCPConnectionError
from contentos.mcp.audit import AuditRecord, append_audit, read_audit
from contentos.mcp.client import MCPAdapter, connect
from contentos.mcp.config import (
    DEFAULT_CONFIG_PATH,
    build_multi_server_config,
    enabled_server_names,
    load_multi_server_config,
)
from contentos.mcp.schemas import SchemaCheck, validate_tool_result


def test_only_researcher_and_analyst_can_connect(tmp_path: Path) -> None:
    for agent in ("manager", "hook-writer", "script-writer", "designer", "publisher", ""):
        with pytest.raises(MCPAllowlistError):
            connect(agent)

    assert connect("researcher", audit_log=tmp_path / "a.jsonl").allowlist == (
        "search_topic",
        "fetch_source",
    )
    assert connect("analyst", audit_log=tmp_path / "a.jsonl").allowlist == ("read_metrics",)


def test_allowlist_blocks_calls_and_records_them(tmp_path: Path) -> None:
    audit = tmp_path / "audit.jsonl"

    async def scenario() -> None:
        async with MCPAdapter(
            Path("server.py"), agent="researcher", audit_log=audit
        ) as client:
            with pytest.raises(MCPAllowlistError):
                await client.ainvoke("read_metrics", {"campaign_id": "campaign-2026-01"})

    asyncio.run(scenario())
    records = read_audit(audit)
    assert records and records[-1]["error_category"] == "allowlist"
    assert records[-1]["agent"] == "researcher"


def test_langchain_tools_use_ainvoke_and_validate_arguments(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contentos.mcp import metrics

    db = tmp_path / "metrics.db"
    metrics.seed_metrics_db(db, metrics.sample_metrics_rows())
    monkeypatch.setenv("CONTENTOS_METRICS_DB", str(db))

    async def scenario() -> None:
        async with connect("analyst", audit_log=tmp_path / "audit.jsonl") as client:
            tools = await client.as_langchain_tools()
            assert [tool.name for tool in tools] == ["read_metrics"]
            properties = tools[0].args_schema.model_json_schema()["properties"]
            assert set(properties) == {"campaign_id", "limit"}
            payload = await tools[0].ainvoke({"campaign_id": "campaign-2026-01", "limit": 2})
            assert payload["ok"] is True
            assert payload["data"]["count"] == 2

    asyncio.run(scenario())


def test_audit_log_records_latency_category_and_schema_without_text(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    audit = tmp_path / "audit.jsonl"

    async def scenario() -> None:
        async with MCPAdapter(
            Path("server.py"), agent="researcher", audit_log=audit
        ) as client:
            payload = await client.ainvoke("search_topic", {"query": "content workflow"})
            assert payload["ok"] is False
            assert payload["error"]["code"] == "missing_key"

    asyncio.run(scenario())
    record = read_audit(audit)[-1]
    assert record["tool"] == "search_topic"
    assert record["ok"] is False
    assert record["error_category"] == "tool_error:missing_key"
    assert record["schema_valid"] is True
    assert record["latency_ms"] >= 0
    raw = audit.read_text(encoding="utf-8")
    assert "content workflow" not in raw


def test_adapter_requires_async_context(tmp_path: Path) -> None:
    client = MCPAdapter(Path("server.py"), audit_log=tmp_path / "a.jsonl")
    with pytest.raises(MCPConnectionError):
        asyncio.run(client.list_tool_names())


def test_schema_check_rejects_a_broken_payload() -> None:
    good = {
        "ok": True,
        "data": {
            "campaign_id": "c1",
            "rows": [],
            "count": 0,
            "empty": True,
            "provenance": {
                "database": "data/metrics.db",
                "table": "metrics",
                "read_only": True,
                "row_count": 0,
            },
        },
    }
    assert validate_tool_result("read_metrics", {"campaign_id": "c1"}, good) == SchemaCheck(True)

    bad = dict(good)
    bad["data"] = dict(good["data"])
    bad["data"]["count"] = 5
    result = validate_tool_result("read_metrics", {"campaign_id": "c1"}, bad)
    assert result.valid is False
    assert any("count" in problem for problem in result.problems)

    assert validate_tool_result("unknown_tool", {}, good).valid is False


def test_audit_round_trip_and_summary(tmp_path: Path) -> None:
    audit = tmp_path / "audit.jsonl"
    append_audit(
        audit,
        AuditRecord(
            tool="read_metrics",
            agent="analyst",
            ok=True,
            error_category="ok",
            latency_ms=12.345,
            schema_valid=True,
            output_chars=100,
        ),
    )
    records = read_audit(audit)
    assert records[0]["latency_ms"] == 12.35
    assert records[0]["tool"] == "read_metrics"


def test_multi_server_config_keeps_remote_docs_off_by_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("MCP_DOCS_ENABLED", raising=False)
    raw = load_multi_server_config(DEFAULT_CONFIG_PATH)
    assert set(raw["mcpServers"]) == {"contentops", "docs"}
    assert enabled_server_names() == ["contentops"]

    config = build_multi_server_config()
    local = config["mcpServers"]["contentops"]
    assert local["args"] and Path(local["args"][0]).is_file()
    assert "docs" not in config["mcpServers"]

    enabled = build_multi_server_config(include_remote=True)
    assert set(enabled["mcpServers"]) == {"contentops", "docs"}
    assert enabled["mcpServers"]["docs"]["url"].startswith("http")


def test_config_rejects_a_malformed_file(tmp_path: Path) -> None:
    broken = tmp_path / "servers.json"
    broken.write_text(json.dumps({"mcpServers": {}}), encoding="utf-8")
    with pytest.raises(ValueError):
        load_multi_server_config(broken)

    broken.write_text("{not json", encoding="utf-8")
    with pytest.raises(ValueError):
        load_multi_server_config(broken)

    with pytest.raises(FileNotFoundError):
        load_multi_server_config(tmp_path / "absent.json")
