from __future__ import annotations

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage


def test_text_returns_only_readable_text() -> None:
    message = AIMessage(
        content=[
            {"type": "text", "text": "Hello"},
            {"type": "image_url", "image_url": {"url": "https://example.com/a.png"}},
        ]
    )
    assert message.text == "Hello"
    assert isinstance(message.content, list)
    assert message.content_blocks[0] == {"type": "text", "text": "Hello"}


def test_content_blocks_normalises_an_image_block() -> None:
    message = AIMessage(
        content=[
            {"type": "text", "text": "Caption"},
            {"type": "image_url", "image_url": {"url": "https://example.com/a.png"}},
        ]
    )
    blocks = message.content_blocks
    assert blocks[0]["type"] == "text"
    assert blocks[1]["type"] == "image"
    assert blocks[1]["url"] == "https://example.com/a.png"


def test_plain_string_content_is_the_common_case() -> None:
    message = AIMessage("plain")
    assert message.text == "plain"
    assert message.content == "plain"
    assert message.content_blocks == [{"type": "text", "text": "plain"}]


def test_message_roles_and_tool_message_link() -> None:
    assert SystemMessage("rules").type == "system"
    assert HumanMessage("question").type == "human"
    tool_message = ToolMessage(content="4", tool_call_id="call_1", name="add")
    assert tool_message.type == "tool"
    assert tool_message.tool_call_id == "call_1"
    assert tool_message.name == "add"
