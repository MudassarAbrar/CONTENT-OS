#!/usr/bin/env python
"""Show LangChain messages and the difference between .text, .content_blocks, .content.

Run a real call:
    python scripts/smoke_messages.py

Run without an API key:
    python scripts/smoke_messages.py --offline

The real call asks the cheap model for one short sentence.  No API key, prompt
or completion is written to a log by this script.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from contentos.fake_llm import FakeChatModel, fake_ai  # noqa: E402
from contentos.llm import (  # noqa: E402
    ConfigurationError,
    get_model,
    provider_api_key_env,
    provider_credentials_available,
    validate_model_config,
)
from langchain_core.messages import (  # noqa: E402
    AIMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)


def _print_section(title: str) -> None:
    print()
    print(f"== {title} ==")


def show_message_types() -> list:
    """Build one message of each core type and show its role and content."""
    tool_call_id = "call_smoke_1"
    messages = [
        SystemMessage("You are the CONTENT OS smoke test. Follow instructions exactly."),
        HumanMessage("What is 2 + 2?"),
        AIMessage(
            content="",
            tool_calls=[
                {
                    "name": "add",
                    "args": {"a": 2, "b": 2},
                    "id": tool_call_id,
                    "type": "tool_call",
                }
            ],
        ),
        ToolMessage(content="4", tool_call_id=tool_call_id, name="add"),
        HumanMessage("Thanks. Reply with exactly: SMOKE OK"),
    ]

    for message in messages:
        print(f"{type(message).__name__:15} role={message.type:9} content={message.content!r}")
    return messages


def show_three_views(message: AIMessage) -> None:
    """Explain the three ways to read an AI message."""
    print(f"  .text          -> {message.text!r}")
    print(f"  .content       -> {message.content!r}")
    print(f"  .content_blocks-> {message.content_blocks!r}")
    print("  .text is plain text; .content is the raw provider payload;")
    print("  .content_blocks is LangChain's normalized, typed view.")


def show_multimodal_difference() -> None:
    """Use a message with an image block so the three views clearly differ."""
    message = AIMessage(
        content=[
            {"type": "text", "text": "A square image about content planning."},
            {"type": "image_url", "image_url": {"url": "https://example.com/plan.png"}},
        ]
    )
    show_three_views(message)


def run_real_call(role: str) -> int:
    _print_section(f"Real call using the {role!r} role")
    validate_model_config()
    model = get_model(role)
    reply = model.invoke(
        [
            SystemMessage("You are a terse smoke test. Obey the user exactly."),
            HumanMessage("Reply with exactly: SMOKE OK"),
        ]
    )
    show_three_views(reply)
    print(f"  usage_metadata -> {reply.usage_metadata!r}")
    print(f"  response cost  -> {reply.response_metadata.get('cost', 'not reported')!r}")
    if not reply.text.strip():
        print("FAIL: the model returned no text", file=sys.stderr)
        return 1
    print("PASS: one real reply received")
    return 0


def run_offline() -> int:
    _print_section("Offline call using the fake model")
    model = FakeChatModel(
        responses=[
            fake_ai(
                "SMOKE OK (offline)",
                input_tokens=12,
                output_tokens=3,
                cost=0.0,
                model_name="fake/offline",
            )
        ]
    )
    reply = model.invoke(
        [
            SystemMessage("Offline smoke test."),
            HumanMessage("Reply with exactly: SMOKE OK"),
        ]
    )
    show_three_views(reply)
    print(f"  usage_metadata -> {reply.usage_metadata!r}")
    print("PASS: offline reply received without a network call")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="use a fake model")
    parser.add_argument(
        "--role",
        default="cheap",
        choices=["strong", "cheap", "judge", "fallback", "vision"],
    )
    args = parser.parse_args(argv)

    _print_section("Message types")
    show_message_types()

    _print_section(".text vs .content vs .content_blocks")
    print("Locally built multimodal message:")
    show_multimodal_difference()

    if args.offline:
        return run_offline()

    try:
        credentials_available = provider_credentials_available()
        key_name = provider_api_key_env()
    except ConfigurationError as exc:
        print(f"CONFIG ERROR: {exc}", file=sys.stderr)
        return 2

    if not credentials_available:
        print()
        print(
            f"Cannot run the real call: {key_name} is empty.\n"
            "Fill it in .env (and set the MODEL_* roles), or run with --offline.",
            file=sys.stderr,
        )
        return 2

    try:
        return run_real_call(args.role)
    except ConfigurationError as exc:
        print(f"CONFIG ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
