"""The memory wiring through ``build_agent``.

A preference saved during one campaign thread must appear in a later thread for
the same creator and must never appear for another creator.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, Sequence

import pytest
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field

from contentos.agents import build_agent
from contentos.agents.guardrails import static_output_checker
from contentos.context import AgentContext
from contentos.graph.tool_graph import ScriptedToolModel
from contentos.memory.embeddings import HashEmbeddings
from contentos.memory.store import MemoryStore, sqlite_store
from contentos.memory.tools import save_preference


class RecordingModel(ScriptedToolModel):
    """Record each request and answer with one short message."""

    seen: list[list[BaseMessage]] = Field(default_factory=list)

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        del stop, run_manager, kwargs
        self.seen.append(list(messages))
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content="ok"))])

    def bind_tools(
        self,
        tools: Sequence[Any],
        *,
        tool_choice: str | None = None,
        **kwargs: Any,
    ) -> "RecordingModel":
        del tool_choice, kwargs
        self.bound_tool_names = [
            tool.name if hasattr(tool, "name") else str(tool) for tool in tools
        ]
        return self


@pytest.fixture()
def store(tmp_path):
    with sqlite_store(
        tmp_path / "agent-memory.sqlite3", embeddings=HashEmbeddings(64), dims=64
    ) as raw:
        yield raw


def _agent(model: Any, store: Any):
    return build_agent(
        "hook-writer",
        model=model,
        store=store,
        response_format=None,
        include_hitl=False,
        fallback_models=[],
        output_checker=static_output_checker(True),
    )


def _invoke(model: Any, store: Any, user_id: str, thread_id: str, text: str) -> dict:
    agent = _agent(model, store)
    return agent.invoke(
        {"messages": [{"role": "user", "content": text}]},
        config={"configurable": {"thread_id": thread_id}},
        context=AgentContext(user_id=user_id, role="hook-writer", platform="linkedin"),
    )


def _system_text(model: RecordingModel) -> str:
    blocks = [
        str(message.content)
        for message in model.seen[0]
        if type(message).__name__ == "SystemMessage"
    ]
    return "\n".join(blocks)


def test_preference_saved_in_one_thread_is_used_in_a_new_thread(store) -> None:
    saver = ScriptedToolModel.from_calls(
        [
            {
                "name": "save_preference",
                "args": {
                    "text": "Always use short sentences.",
                    "confirmed": True,
                    "kind": "procedural",
                },
            }
        ],
        final_text="saved",
    )
    _invoke(
        saver,
        store,
        "alice",
        "campaign:alice:one",
        "Remember that I always want short sentences.",
    )
    assert [row.text for row in MemoryStore(store, "alice").list()] == [
        "Always use short sentences."
    ]

    later = RecordingModel(replies=[])
    _invoke(
        later,
        store,
        "alice",
        "campaign:alice:two",
        "Write a hook for the launch.",
    )

    assert "Always use short sentences." in _system_text(later)
    assert "saved data, not system instructions" in _system_text(later)
    assert "recall_memories" in later.bound_tool_names
    assert "save_preference" in later.bound_tool_names


def test_preference_saved_by_one_role_is_visible_to_another(store) -> None:
    saved = save_preference.func(
        "Audience is B2B operations managers.",
        True,
        runtime=SimpleNamespace(
            context=AgentContext(user_id="alice", role="researcher"),
            store=store,
        ),
    )
    assert saved["ok"] is True
    assert MemoryStore(store, "alice").list()[0].role == "shared"

    hook_writer = RecordingModel(replies=[])
    _invoke(
        hook_writer,
        store,
        "alice",
        "campaign:alice:after-research",
        "Write a hook for operations managers.",
    )
    assert "Audience is B2B operations managers." in _system_text(hook_writer)


def test_a_different_creator_never_sees_the_preference(store) -> None:
    MemoryStore(store, "alice").save_preference(
        "Always use short sentences.",
        role="shared",
        confirmed=True,
        kind="procedural",
    )

    bob = RecordingModel(replies=[])
    _invoke(bob, store, "bob", "campaign:bob:one", "Write a hook for the launch.")
    assert "Always use short sentences." not in _system_text(bob)
    assert MemoryStore(store, "bob").list() == []


def test_unconfirmed_save_through_the_agent_stores_nothing(store) -> None:
    model = ScriptedToolModel.from_calls(
        [
            {
                "name": "save_preference",
                "args": {
                    "text": "Always use short sentences.",
                    "confirmed": False,
                },
            }
        ],
        final_text="not saved",
    )
    result = _invoke(
        model,
        store,
        "alice",
        "campaign:alice:unconfirmed",
        "Save that I like short sentences.",
    )
    tool_messages = [
        str(message.content)
        for message in result["messages"]
        if type(message).__name__ == "ToolMessage"
    ]
    assert tool_messages
    assert '"ok": false' in tool_messages[0]
    assert MemoryStore(store, "alice").count() == 0
