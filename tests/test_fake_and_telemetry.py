from __future__ import annotations

import asyncio
import json
from pathlib import Path

from contentos.fake_llm import FakeChatModel, FakeModelExhausted, fake_ai
from contentos.telemetry import JsonlUsageLogger, read_usage_log


def test_fake_model_returns_scripted_replies_and_records_calls() -> None:
    model = FakeChatModel.from_texts("first", "second")
    assert model.invoke("one").text == "first"
    assert model.invoke("two").text == "second"
    assert [call[0].content for call in model.calls] == ["one", "two"]


def test_fake_model_raises_when_script_is_exhausted() -> None:
    model = FakeChatModel.from_texts("only")
    model.invoke("one")
    try:
        model.invoke("two")
    except FakeModelExhausted as exc:
        assert "script exhausted" in str(exc)
    else:  # pragma: no cover - explicit failure path
        raise AssertionError("expected FakeModelExhausted")


def test_fake_model_can_loop_when_asked() -> None:
    model = FakeChatModel(responses=[fake_ai("same")], loop=True)
    assert model.invoke("one").text == "same"
    assert model.invoke("two").text == "same"


def test_fake_model_supports_async_invoke() -> None:
    model = FakeChatModel.from_texts("async reply")
    reply = asyncio.run(model.ainvoke("hello"))
    assert reply.text == "async reply"


def test_fake_ai_builds_usage_cost_and_tool_calls() -> None:
    message = fake_ai(
        "using a tool",
        tool_calls=[{"name": "add", "args": {"a": 1, "b": 2}, "id": "call_1"}],
        input_tokens=4,
        output_tokens=2,
        cost=0.0001,
        model_name="fake/model",
    )
    assert message.usage_metadata == {
        "input_tokens": 4,
        "output_tokens": 2,
        "total_tokens": 6,
    }
    assert message.response_metadata == {"cost": 0.0001, "model_name": "fake/model"}
    assert message.tool_calls[0]["id"] == "call_1"


def test_usage_logger_writes_metadata_only(tmp_path: Path) -> None:
    log_path = tmp_path / "logs" / "usage.jsonl"
    logger = JsonlUsageLogger(role="judge", model_id="test/judge", path=log_path)
    model = FakeChatModel(
        responses=[fake_ai("SECRET COMPLETION", input_tokens=11, output_tokens=5, cost=0.00123, model_name="test/judge")]
    )

    reply = model.invoke(
        "SECRET PROMPT sk-or-v1-should-not-appear",
        config={"callbacks": [logger]},
    )
    assert reply.text == "SECRET COMPLETION"

    records = read_usage_log(log_path)
    assert len(records) == 1
    record = records[0]
    assert record["role"] == "judge"
    assert record["model"] == "test/judge"
    assert record["input_tokens"] == 11
    assert record["output_tokens"] == 5
    assert record["total_tokens"] == 16
    assert record["cost_usd"] == 0.00123
    assert record["cost_source"] == "openrouter"
    assert record["duration_ms"] is not None

    raw = log_path.read_text(encoding="utf-8")
    assert "SECRET PROMPT" not in raw
    assert "SECRET COMPLETION" not in raw
    assert "sk-or" not in raw


def test_usage_logger_reports_unknown_cost_honestly(tmp_path: Path) -> None:
    log_path = tmp_path / "usage.jsonl"
    logger = JsonlUsageLogger(role="cheap", model_id="test/cheap", path=log_path)
    model = FakeChatModel(responses=[fake_ai("no cost field")])
    model.invoke("hello", config={"callbacks": [logger]})

    record = read_usage_log(log_path)[0]
    assert record["cost_usd"] is None
    assert record["cost_source"] == "not_reported"


def test_usage_logger_deduplicates_double_end_events(tmp_path: Path) -> None:
    log_path = tmp_path / "usage.jsonl"
    logger = JsonlUsageLogger(role="cheap", model_id="test/cheap", path=log_path)
    model = FakeChatModel(responses=[fake_ai("once")])
    model.invoke("hello", config={"callbacks": [logger]})

    lines = log_path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    assert json.loads(lines[0])["role"] == "cheap"


def test_read_usage_log_skips_bad_lines(tmp_path: Path) -> None:
    path = tmp_path / "usage.jsonl"
    path.write_text('{"role": "cheap"}\nnot json\n', encoding="utf-8")
    assert [record["role"] for record in read_usage_log(path)] == ["cheap"]
