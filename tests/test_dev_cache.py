from __future__ import annotations

from pathlib import Path

from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.outputs import ChatGeneration

from contentos.dev_cache import SQLiteCache


def make_generation() -> ChatGeneration:
    message = AIMessage(
        content="cached reply",
        usage_metadata={"input_tokens": 9, "output_tokens": 3, "total_tokens": 12},
        response_metadata={"cost": 0.00042, "model_name": "test/model"},
        tool_calls=[
            {"name": "count_words", "args": {"text": "hello world"}, "id": "call_1"}
        ],
    )
    return ChatGeneration(message=message)


def test_round_trip_preserves_text_usage_tool_calls_and_cost(tmp_path: Path) -> None:
    cache = SQLiteCache(tmp_path / "cache.sqlite3")
    cache.update("prompt", "model-config", [make_generation()])

    restored = cache.lookup("prompt", "model-config")
    assert restored is not None
    assert len(restored) == 1
    message = restored[0].message  # type: ignore[attr-defined]
    assert message.content == "cached reply"
    assert message.usage_metadata == {
        "input_tokens": 9,
        "output_tokens": 3,
        "total_tokens": 12,
    }
    assert message.response_metadata["cost"] == 0.00042
    assert message.tool_calls[0]["name"] == "count_words"


def test_cache_survives_a_new_instance(tmp_path: Path) -> None:
    path = tmp_path / "cache.sqlite3"
    SQLiteCache(path).update("prompt", "cfg", [make_generation()])
    assert SQLiteCache(path).lookup("prompt", "cfg") is not None


def test_lookup_misses_for_a_different_prompt_or_model(tmp_path: Path) -> None:
    cache = SQLiteCache(tmp_path / "cache.sqlite3")
    cache.update("prompt", "cfg", [make_generation()])
    assert cache.lookup("other prompt", "cfg") is None
    assert cache.lookup("prompt", "other cfg") is None


def test_clear_removes_entries(tmp_path: Path) -> None:
    cache = SQLiteCache(tmp_path / "cache.sqlite3")
    cache.update("prompt", "cfg", [make_generation()])
    assert len(cache) == 1
    cache.clear()
    assert len(cache) == 0
    assert cache.lookup("prompt", "cfg") is None


def test_replace_does_not_duplicate_the_key(tmp_path: Path) -> None:
    cache = SQLiteCache(tmp_path / "cache.sqlite3")
    cache.update("prompt", "cfg", [make_generation()])
    cache.update("prompt", "cfg", [make_generation()])
    assert len(cache) == 1


def test_corrupt_entry_is_a_miss_not_a_crash(tmp_path: Path) -> None:
    import sqlite3

    path = tmp_path / "cache.sqlite3"
    cache = SQLiteCache(path)
    cache.update("prompt", "cfg", [make_generation()])
    with sqlite3.connect(path) as connection:
        connection.execute("UPDATE llm_cache SET value_json = 'not json'")
    assert cache.lookup("prompt", "cfg") is None


def test_plain_generation_round_trip(tmp_path: Path) -> None:
    from langchain_core.outputs import Generation

    cache = SQLiteCache(tmp_path / "cache.sqlite3")
    cache.update("prompt", "cfg", [Generation(text="plain")])
    restored = cache.lookup("prompt", "cfg")
    assert restored is not None
    assert restored[0].text == "plain"


def test_langchain_uses_the_cache_for_a_repeated_call(tmp_path: Path) -> None:
    from langchain_core.messages import AIMessage

    from contentos.fake_llm import FakeChatModel

    model = FakeChatModel(
        responses=[AIMessage(content="cached reply")],
        cache=SQLiteCache(tmp_path / "cache.sqlite3"),
    )
    first = model.invoke("same prompt")
    second = model.invoke("same prompt")

    assert first.text == second.text == "cached reply"
    assert len(model.calls) == 1, "the second call should be served from cache"


def test_human_message_is_not_needed_but_imports_cleanly() -> None:
    # Keeps the test module honest about importing only message classes it uses.
    assert HumanMessage("x").type == "human"
