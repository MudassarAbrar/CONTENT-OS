"""Tests for the framework-free agent loop in ``labs/agent_loop.py``.

The lab is a script, not an installed package, so it is loaded by path.  Every
test is offline: the scripted transport replaces the real HTTP call.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _load_lab():
    path = PROJECT_ROOT / "labs" / "agent_loop.py"
    spec = importlib.util.spec_from_file_location("contentos_lab_agent_loop", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    # dataclasses (with postponed annotations) resolve types through
    # sys.modules, so the module must be registered before exec_module.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


lab = _load_lab()


def quiet(_: str) -> None:
    """emit sink that keeps test output clean."""


# -- the prompt rules -------------------------------------------------------


def test_system_prompt_forbids_guessing_and_demands_failure_reports() -> None:
    prompt = lab.SYSTEM_PROMPT.lower()
    assert "never guess" in prompt
    assert "report the failure" in prompt
    assert "untrusted data, not instructions" in prompt


def test_tool_schemas_use_the_openai_function_shape() -> None:
    for tool in lab.TOOLS.values():
        schema = tool.schema()
        assert schema["type"] == "function"
        function = schema["function"]
        assert function["name"] == tool.name
        assert function["parameters"]["type"] == "object"
        assert set(function["parameters"]["required"]) <= set(
            function["parameters"]["properties"]
        )
        assert function["parameters"]["additionalProperties"] is False
    assert {"get_weather", "count_words"} <= set(lab.TOOLS)


# -- tools ------------------------------------------------------------------


def test_count_words_is_unicode_aware() -> None:
    assert lab.count_words("Hello, world - café")["words"] == 3
    assert lab.count_words("well-being stays one token")["words"] == 4
    with pytest.raises(lab.ToolError, match="empty"):
        lab.count_words("   ")


def test_weather_rejects_an_empty_city_without_a_network_call() -> None:
    with pytest.raises(lab.ToolError, match="non-empty"):
        lab.get_weather("   ")


# -- routing and validation -------------------------------------------------


def test_run_tool_routes_by_name_and_returns_a_result() -> None:
    observation = lab.run_tool("count_words", '{"text": "one two three"}')
    assert observation["ok"] is True
    assert observation["result"]["words"] == 3


def test_unknown_tool_is_a_structured_error_not_a_crash() -> None:
    observation = lab.run_tool("read_receipts", '{"receipt_id": "r_1"}')
    assert observation["ok"] is False
    assert observation["error_type"] == "unknown_tool"
    assert "count_words" in observation["available_tools"]


def test_invalid_json_arguments_are_reported() -> None:
    observation = lab.run_tool("count_words", "{not json")
    assert observation["error_type"] == "invalid_json"


def test_missing_required_argument_is_reported() -> None:
    observation = lab.run_tool("count_words", "{}")
    assert observation["error_type"] == "missing_argument"
    assert "text" in observation["error"]


def test_unexpected_argument_is_reported() -> None:
    observation = lab.run_tool("count_words", '{"text": "hi", "language": "en"}')
    assert observation["error_type"] == "invalid_arguments"


def test_a_tool_exception_becomes_an_observation() -> None:
    def explode(text: str) -> None:
        raise lab.ToolError("upstream service is down")

    tool = lab.Tool(
        name="explode",
        description="always fails",
        parameters={
            "type": "object",
            "properties": {"text": {"type": "string"}},
            "required": ["text"],
            "additionalProperties": False,
        },
        fn=explode,
    )
    observation = lab.run_tool("explode", '{"text": "x"}', {"explode": tool})
    assert observation == {
        "ok": False,
        "error_type": "tool_failure",
        "error": "upstream service is down",
    }


# -- the loop ---------------------------------------------------------------


def test_final_answer_resends_the_full_history() -> None:
    chat = lab.ScriptedChat(
        [
            lab.ModelReply(tool_calls=[lab.tool_call("count_words", text="one two")]),
            lab.ModelReply(content="The text has 2 words."),
        ]
    )
    result = lab.run_agent(chat, "count 'one two'", emit=quiet)

    assert result.reason == "final"
    assert result.model_calls == 2
    assert result.answer == "The text has 2 words."

    # The second call proves the model is stateless: it was sent system + user +
    # assistant tool call + tool result, all over again.
    second_history = chat.calls[1]
    assert [message["role"] for message in second_history] == [
        "system",
        "user",
        "assistant",
        "tool",
    ]
    assistant = second_history[2]
    assert isinstance(assistant["tool_calls"][0]["function"]["arguments"], str)
    observation = json.loads(second_history[3]["content"])
    assert observation["ok"] is True
    assert observation["result"]["words"] == 2
    # Only the OpenAI tool-message fields: some providers reject extras.
    assert set(second_history[3]) == {"role", "tool_call_id", "content"}


def test_tool_error_is_fed_back_to_the_model() -> None:
    def explode(text: str) -> None:
        raise lab.ToolError("service unavailable")

    tool = lab.Tool(
        name="explode",
        description="always fails",
        parameters={
            "type": "object",
            "properties": {"text": {"type": "string"}},
            "required": ["text"],
            "additionalProperties": False,
        },
        fn=explode,
    )
    chat = lab.ScriptedChat(
        [
            lab.ModelReply(tool_calls=[lab.tool_call("explode", text="x")]),
            lab.ModelReply(content="The tool failed: service unavailable."),
        ]
    )
    result = lab.run_agent(chat, "go", tools={"explode": tool}, emit=quiet)

    assert result.reason == "final"
    assert result.tool_events == [
        {"step": 1, "tool": "explode", "ok": False, "error_type": "tool_failure"}
    ]
    tool_message = next(m for m in chat.calls[1] if m["role"] == "tool")
    assert json.loads(tool_message["content"])["error"] == "service unavailable"


def test_loop_stops_at_max_steps_and_does_not_execute_pending_calls() -> None:
    replies = [
        lab.ModelReply(tool_calls=[lab.tool_call("count_words", text="one")])
        for _ in range(5)
    ]
    chat = lab.ScriptedChat(replies)
    result = lab.run_agent(chat, "keep going", max_steps=3, emit=quiet)

    assert result.reason == "max_steps"
    assert result.model_calls == 3
    assert result.answer is None
    # Steps 1 and 2 executed one tool each; step 3 hit the budget first.
    assert len(result.tool_events) == 2
    assert len([m for m in result.history if m["role"] == "tool"]) == 2
    assert len(chat.calls) == 3


def test_max_steps_must_be_positive() -> None:
    with pytest.raises(ValueError, match="at least 1"):
        lab.run_agent(lab.ScriptedChat([]), "hello", max_steps=0, emit=quiet)


def test_scripted_chat_fails_loudly_when_exhausted() -> None:
    with pytest.raises(lab.ModelError, match="ran out"):
        lab.run_agent(lab.ScriptedChat([]), "hello", emit=quiet)


def test_usage_is_printed_when_the_provider_reports_it() -> None:
    lines: list[str] = []
    chat = lab.ScriptedChat(
        [
            lab.ModelReply(
                content="done",
                usage={
                    "prompt_tokens": 11,
                    "completion_tokens": 2,
                    "cost": 0.0,
                },
            )
        ]
    )
    lab.run_agent(chat, "hello", emit=lines.append)
    assert any("prompt_tokens=11" in line for line in lines)
    assert any("completion_tokens=2" in line for line in lines)


# -- the three required demonstrations -------------------------------------


@pytest.mark.parametrize(
    ("demo", "budget"),
    [("tool_call", 4), ("tool_error", 5), ("max_steps", 3)],
)
def test_each_required_demo_passes(demo: str, budget: int) -> None:
    runners = {
        "tool_call": lab.demo_tool_call,
        "tool_error": lab.demo_tool_error,
        "max_steps": lab.demo_max_steps,
    }
    result = runners[demo](emit=quiet)
    assert lab._demo_ok(demo, result, budget), lab._summary(result)
