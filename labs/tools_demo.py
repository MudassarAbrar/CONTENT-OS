"""Offline demonstration of the B05 tools (no network, no API key).

It prints the schema a model actually sees, then exercises the paths that
matter:

    1. a successful tool call through the graph,
    2. an expected failure with a readable typed error (missing key, SSRF),
    3. an unexpected crash converted to a readable result,
    4. a silently wrong answer caught by the output checks,
    5. oversized tool output truncated before it reaches the model.

Run: python labs/tools_demo.py
"""

from __future__ import annotations

import json

from langchain_core.messages import HumanMessage, ToolMessage

from contentos.graph.tool_graph import ScriptedToolModel, build_tool_graph
from contentos.tools import (
    AGENT_TOOL_NAMES,
    MODEL_TOOLS,
    calculate_rate,
    check_tool_output,
    fetch_source,
    render_template,
    search_topic,
    validate_image,
)


def show_tool_message(messages: list, label: str) -> None:
    message = next(item for item in messages if isinstance(item, ToolMessage))
    print(f"\n{label}")
    print(f"  status: {message.status}")
    print(f"  content: {message.content[:400]}")


def run_graph(model, tools, label: str) -> list:
    graph = build_tool_graph(model, tools)
    result = graph.invoke({"messages": [HumanMessage("run the tool")]})
    show_tool_message(result["messages"], label)
    return result["messages"]


def main() -> int:
    print("=" * 72)
    print("1. The schema the model sees (calculate_rate)")
    print("=" * 72)
    print(json.dumps(calculate_rate.tool_call_schema.model_json_schema(), indent=2))

    print("\n" + "=" * 72)
    print("2. Every model tool, and the per-agent allowlist")
    print("=" * 72)
    for tool in MODEL_TOOLS:
        print(f"  {tool.name:18} {tool.description.splitlines()[0]}")
    print()
    for agent, names in AGENT_TOOL_NAMES.items():
        print(f"  {agent:14} -> {', '.join(names) or '(no tools)'}")

    print("\n" + "=" * 72)
    print("3. Success through the real graph")
    print("=" * 72)
    run_graph(
        ScriptedToolModel.from_calls(
            [{"name": "calculate_rate", "args": {"numerator": 1, "denominator": 4}}],
            final_text="The click-through rate is 25 percent.",
        ),
        [calculate_rate],
        "calculate_rate(1, 4):",
    )
    rendered = render_template.invoke(
        {
            "headline": "A repeatable workflow",
            "subtext": "Write the steps once, then improve them together.",
            "platform": "linkedin",
        }
    )
    print("\nrender_template(linkedin):")
    print(f"  {json.dumps(rendered['data'], indent=2)[:400]}")
    image_report = validate_image.invoke(
        {"path": rendered["data"]["asset_path"], "platform": "linkedin"}
    )
    print(f"\nvalidate_image: passed={image_report['data']['passed']}")
    for check in image_report["data"]["checks"]:
        print(f"  [{'ok  ' if check['passed'] else 'FAIL'}] {check['name']}: {check['detail']}")

    print("\n" + "=" * 72)
    print("4. Expected failures are readable typed errors")
    print("=" * 72)
    print("\nsearch_topic without TAVILY_API_KEY:")
    print(f"  {search_topic.invoke({'query': 'content workflow'})}")
    print("\nfetch_source on a loopback address (SSRF attempt):")
    print(f"  {fetch_source.invoke({'url': 'http://127.0.0.1/admin'})}")

    print("\n" + "=" * 72)
    print("5. A crash becomes a readable result, not a dead graph")
    print("=" * 72)

    from langchain_core.tools import tool

    @tool(parse_docstring=True)
    def exploding_tool(value: int) -> dict:
        """Crash on purpose.

        Use when demonstrating crash handling.
        Do not use in a real agent.

        Args:
            value: Any number.
        """
        raise RuntimeError(f"simulated crash for {value}")

    run_graph(
        ScriptedToolModel.from_calls([{"name": "exploding_tool", "args": {"value": 7}}]),
        [exploding_tool],
        "exploding_tool(7):",
    )

    print("\n" + "=" * 72)
    print("6. A silent wrong answer is caught by the output checks")
    print("=" * 72)
    wrong = {
        "ok": True,
        "data": {
            "label": "rate",
            "numerator": 1,
            "denominator": 4,
            "value": 0.99,
            "percent": 99.0,
            "reason": None,
        },
    }
    failures = [
        check
        for check in check_tool_output(
            "calculate_rate", {"numerator": 1, "denominator": 4}, wrong
        )
        if not check.passed
    ]
    print("  claimed: value=0.99 for 1/4")
    for check in failures:
        print(f"  [FAIL] {check.name}: {check.detail}")

    print("\n" + "=" * 72)
    print("7. Oversized tool output is truncated")
    print("=" * 72)

    @tool(parse_docstring=True)
    def large_tool(text: str) -> dict:
        """Return a large payload.

        Use when demonstrating truncation.
        Do not use in a real agent.

        Args:
            text: The text to echo.
        """
        return {"ok": True, "data": {"text": text}}

    messages = run_graph(
        ScriptedToolModel.from_calls([{"name": "large_tool", "args": {"text": "x" * 50_000}}]),
        [large_tool],
        "large_tool(50,000 characters):",
    )
    message = next(item for item in messages if isinstance(item, ToolMessage))
    print(f"\n  delivered characters: {len(message.content)}")
    print(f"  truncated marker present: {'[truncated' in message.content}")

    print("\n" + "=" * 72)
    print("Demo complete. No network call was made.")
    print("=" * 72)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
