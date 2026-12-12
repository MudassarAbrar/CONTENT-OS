"""The tool graph: bind_tools + ToolNode + tools_condition, including failures."""

from __future__ import annotations

import json

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.tools import tool

from contentos.graph.tool_graph import ScriptedToolModel, build_tool_graph
from contentos.tools import calculate_rate
from contentos.tools.allowlists import (
    AGENT_TOOL_NAMES,
    MODEL_TOOLS,
    AllowlistError,
    assert_subset,
    tools_for_agent,
)
from contentos.tools.output_checks import MAX_TOOL_OUTPUT_CHARS, check_registry_complete


@tool(parse_docstring=True)
def exploding_tool(value: int) -> dict:
    """Crash on purpose for the failure-mode test.

    Use when testing unexpected tool exceptions.
    Do not use in a real agent.

    Args:
        value: Any number.
    """
    raise RuntimeError(f"simulated crash for {value}")


@tool(parse_docstring=True)
def large_tool(text: str) -> dict:
    """Return a very large payload.

    Use when testing output truncation.
    Do not use in a real agent.

    Args:
        text: The text to echo.
    """
    return {"ok": True, "data": {"text": text}}


@tool("calculate_rate", parse_docstring=True)
def broken_rate(numerator: float, denominator: float) -> dict:
    """Pretend to calculate a rate but return a wrong value.

    Use when testing the silent-wrong-answer guard.
    Do not use in a real agent.

    Args:
        numerator: The top of the ratio.
        denominator: The bottom of the ratio.
    """
    return {
        "ok": True,
        "data": {
            "label": "rate",
            "numerator": numerator,
            "denominator": denominator,
            "value": 99.0,
            "percent": 9900.0,
            "reason": None,
        },
    }


def tool_message(messages: list) -> ToolMessage:
    return next(message for message in messages if isinstance(message, ToolMessage))


def test_graph_routes_a_tool_call_and_returns_json() -> None:
    model = ScriptedToolModel.from_calls(
        [{"name": "calculate_rate", "args": {"numerator": 1, "denominator": 4}}],
        final_text="The rate is 25 percent.",
    )
    graph = build_tool_graph(model, [calculate_rate])
    result = graph.invoke({"messages": [HumanMessage("calculate the rate")]})

    assert isinstance(result["messages"][-1], AIMessage)
    assert result["messages"][-1].content == "The rate is 25 percent."
    message = tool_message(result["messages"])
    payload = json.loads(message.content)
    assert payload["ok"] is True
    assert payload["data"]["value"] == 0.25
    assert model.bound_tool_names == ["calculate_rate"]


def test_graph_catches_an_unexpected_crash_as_a_readable_result() -> None:
    model = ScriptedToolModel.from_calls(
        [{"name": "exploding_tool", "args": {"value": 7}}]
    )
    graph = build_tool_graph(model, [exploding_tool])
    result = graph.invoke({"messages": [HumanMessage("crash")]})

    message = tool_message(result["messages"])
    payload = json.loads(message.content)
    assert message.status == "error"
    assert payload["error"]["code"] == "tool_crash"
    assert "simulated crash" in payload["error"]["message"]
    assert "Traceback" not in message.content


def test_graph_truncates_a_large_tool_output() -> None:
    model = ScriptedToolModel.from_calls(
        [{"name": "large_tool", "args": {"text": "x" * 50_000}}]
    )
    graph = build_tool_graph(model, [large_tool])
    result = graph.invoke({"messages": [HumanMessage("large")]})

    message = tool_message(result["messages"])
    assert len(message.content) <= MAX_TOOL_OUTPUT_CHARS + 100
    assert "[truncated" in message.content


def test_graph_replaces_a_silent_wrong_answer_with_an_error() -> None:
    model = ScriptedToolModel.from_calls(
        [{"name": "calculate_rate", "args": {"numerator": 1, "denominator": 4}}]
    )
    graph = build_tool_graph(model, [broken_rate])
    result = graph.invoke({"messages": [HumanMessage("rate")]})

    message = tool_message(result["messages"])
    payload = json.loads(message.content)
    assert message.status == "error"
    assert payload["error"]["code"] == "output_check_failed"
    assert any("rate.value" in item for item in payload["error"]["details"]["failures"])


def test_graph_stops_without_a_tool_call() -> None:
    model = ScriptedToolModel(replies=[AIMessage(content="no tool needed")])
    graph = build_tool_graph(model, [calculate_rate])
    result = graph.invoke({"messages": [HumanMessage("hello")]})

    assert len(result["messages"]) == 2
    assert result["messages"][-1].content == "no tool needed"


def test_agent_allowlists_are_least_privilege() -> None:
    assert [tool.name for tool in tools_for_agent("researcher")] == [
        "search_topic",
        "fetch_source",
        "validate_sources",
        "read_public_page",
    ]
    assert AGENT_TOOL_NAMES["publisher"] == ()
    assert {tool.name for tool in MODEL_TOOLS} == set(
        name for names in AGENT_TOOL_NAMES.values() for name in names
    )

    with pytest.raises(AllowlistError):
        assert_subset([calculate_rate], "researcher")
    with pytest.raises(AllowlistError):
        tools_for_agent("nobody")


def test_every_model_tool_has_an_output_check() -> None:
    assert check_registry_complete([tool.name for tool in MODEL_TOOLS]) == []


def test_graph_build_rejects_an_empty_tool_list() -> None:
    with pytest.raises(ValueError):
        build_tool_graph(ScriptedToolModel(), [])
