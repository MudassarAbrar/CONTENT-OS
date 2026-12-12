"""MCP server contracts: exactly three read-only tools, and a database that cannot be written."""

from __future__ import annotations

import asyncio
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from contentos.mcp import metrics
from contentos.mcp.client import MCPAdapter

EXPECTED_TOOLS = {"search_topic", "fetch_source", "read_metrics"}


@pytest.fixture()
def metrics_db(tmp_path: Path) -> Path:
    path = tmp_path / "metrics.db"
    metrics.seed_metrics_db(path, metrics.sample_metrics_rows())
    return path


def _adapter(**kwargs: Any) -> MCPAdapter:
    return MCPAdapter(Path("server.py"), **kwargs)


def test_discovery_lists_exactly_three_read_only_tools(tmp_path: Path) -> None:
    async def scenario() -> None:
        async with _adapter(audit_log=tmp_path / "audit.jsonl") as client:
            tools = await client.list_tools()
            names = {tool.name for tool in tools}
            assert names == EXPECTED_TOOLS
            for tool in tools:
                assert tool.annotations is not None
                assert tool.annotations.readOnlyHint is True
            assert not {name for name in names if "publish" in name or "write" in name}

    asyncio.run(scenario())


def test_resource_and_prompt_are_available(tmp_path: Path) -> None:
    async def scenario() -> None:
        async with _adapter(audit_log=tmp_path / "audit.jsonl") as client:
            resources = [str(item.uri) for item in await client.list_resources()]
            assert resources == ["contentos://platform-profiles"]
            profiles = await client.read_resource("contentos://platform-profiles")
            assert set(profiles["profiles"]) == {"linkedin-v1", "instagram-v1"}
            assert profiles["provenance"]["read_only"] is True

            prompts = [item.name for item in await client.list_prompts()]
            assert prompts == ["campaign_brief"]
            text = await client.prompt_text(
                "campaign_brief",
                {
                    "topic": "A repeatable content workflow",
                    "audience": "small marketing teams",
                    "objective": "save time",
                    "platform": "linkedin",
                },
            )
            assert "A repeatable content workflow" in text
            assert "do not invent facts" in text

    asyncio.run(scenario())


def test_read_metrics_returns_rows_and_provenance(
    metrics_db: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CONTENTOS_METRICS_DB", str(metrics_db))

    async def scenario() -> None:
        async with MCPAdapter(
            Path("server.py"), agent="analyst", audit_log=tmp_path / "audit.jsonl"
        ) as client:
            payload = await client.ainvoke(
                "read_metrics", {"campaign_id": "campaign-2026-01", "limit": 4}
            )
            data = payload["data"]
            assert payload["ok"] is True
            assert data["count"] == 4
            assert data["empty"] is False
            assert data["provenance"]["read_only"] is True
            assert data["provenance"]["row_count"] == 4
            assert all(row["campaign_id"] == "campaign-2026-01" for row in data["rows"])

            unknown = await client.ainvoke(
                "read_metrics", {"campaign_id": "campaign-does-not-exist"}
            )
            assert unknown["ok"] is True
            assert unknown["data"]["empty"] is True
            assert unknown["data"]["count"] == 0

    asyncio.run(scenario())


def test_missing_database_is_a_typed_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    missing = tmp_path / "absent.db"
    monkeypatch.setenv("CONTENTOS_METRICS_DB", str(missing))

    async def scenario() -> None:
        async with MCPAdapter(
            Path("server.py"), agent="analyst", audit_log=tmp_path / "audit.jsonl"
        ) as client:
            payload = await client.ainvoke("read_metrics", {"campaign_id": "anything"})
            assert payload["ok"] is False
            assert payload["error"]["code"] == "not_found"
            assert payload["error"]["retryable"] is False

    asyncio.run(scenario())


def test_database_write_fails_when_opened_read_only(metrics_db: Path) -> None:
    connection = metrics.open_read_only(metrics_db)
    try:
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            connection.execute(
                "INSERT INTO metrics "
                "(campaign_id, platform, metric, value, captured_at, source) "
                "VALUES ('x', 'linkedin', 'clicks', 1, '2026-12-11', 'test')"
            )
    finally:
        connection.close()

    # The row must not exist afterwards either.
    connection = metrics.open_read_only(metrics_db)
    try:
        count = connection.execute(
            "SELECT COUNT(*) FROM metrics WHERE campaign_id = 'x'"
        ).fetchone()[0]
    finally:
        connection.close()
    assert count == 0


def test_empty_campaign_and_limit_validation(metrics_db: Path) -> None:
    assert metrics.read_metrics("nobody", db_path=metrics_db)["data"]["empty"] is True
    bad_limit = metrics.read_metrics("campaign-2026-01", 0, db_path=metrics_db)
    assert bad_limit["ok"] is False
    assert bad_limit["error"]["code"] == "invalid_input"
    blank = metrics.read_metrics("   ", db_path=metrics_db)
    assert blank["ok"] is False
    assert blank["error"]["code"] == "invalid_input"
