"""Offline proof of checkpoints and per-user long-term memory.

Run with::

    python -W ignore labs/memory_demo.py

Part 1 shows one campaign thread, its state history, a crash, a resume that does
not repeat a finished side effect, and thread deletion.  Part 2 shows a
preference saved through a tool in one thread being read in a new thread, a
second creator seeing nothing, and the confirmation/secret guards.

No network call is made.  ``HashEmbeddings`` stands in for the configured
embedding model.
"""

from __future__ import annotations

import operator
import tempfile
from pathlib import Path
from typing import Annotated, Any, Sequence, TypedDict

from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langgraph.graph import END, START, StateGraph
from pydantic import Field

from contentos.agents import build_agent
from contentos.agents.guardrails import static_output_checker
from contentos.context import AgentContext
from contentos.graph.tool_graph import ScriptedToolModel
from contentos.memory.checkpoints import (
    campaign_thread_id,
    delete_thread,
    resume_after_crash,
    sqlite_checkpointer,
    state_history,
    state_snapshot,
    thread_config,
)
from contentos.memory.embeddings import HashEmbeddings
from contentos.memory.store import MemoryStore, MemoryRejected, sqlite_store


class CampaignState(TypedDict, total=False):
    steps: Annotated[list[str], operator.add]


def part_one() -> None:
    print("== PART 1: checkpoint, history, crash resume, delete ==")
    calls = {"first": 0, "crash_once": 0, "last": 0}

    def first(state: CampaignState) -> dict:
        del state
        calls["first"] += 1
        return {"steps": ["first"]}

    def crash_once(state: CampaignState) -> dict:
        del state
        calls["crash_once"] += 1
        if calls["crash_once"] == 1:
            raise RuntimeError("simulated crash")
        return {"steps": ["crash_once"]}

    def last(state: CampaignState) -> dict:
        del state
        calls["last"] += 1
        return {"steps": ["last"]}

    builder = StateGraph(CampaignState)
    builder.add_node("first", first)
    builder.add_node("crash_once", crash_once)
    builder.add_node("last", last)
    builder.add_edge(START, "first")
    builder.add_edge("first", "crash_once")
    builder.add_edge("crash_once", "last")
    builder.add_edge("last", END)

    thread_id = campaign_thread_id("launch-1", user_id="alice")
    path = Path(tempfile.mkdtemp()) / "checkpoints.sqlite3"
    print(f"thread id: {thread_id}")

    with sqlite_checkpointer(path) as saver:
        graph = builder.compile(checkpointer=saver)
        try:
            graph.invoke({"steps": []}, thread_config(thread_id))
        except RuntimeError as exc:
            print(f"first run stopped: {type(exc).__name__}: {exc}")
        snapshot = state_snapshot(graph, thread_id)
        print(f"state after crash: values={snapshot.values} next={snapshot.next}")
        print(
            "history steps:",
            [(item.step, item.next) for item in state_history(graph, thread_id)],
        )

    # A fresh process opens the same file.  The finished "first" node is not run again.
    with sqlite_checkpointer(path) as saver:
        graph = builder.compile(checkpointer=saver)
        result = resume_after_crash(graph, thread_id)
        print(f"resumed values: {result['steps']}")
        print(f"side effects: {calls}")
        print("history length after resume:", len(state_history(graph, thread_id)))
        delete_thread(graph, thread_id)
        print(f"after delete: values={state_snapshot(graph, thread_id).values}")
    print()


class RecordingModel(ScriptedToolModel):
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
        self.bound_tool_names = [getattr(item, "name", str(item)) for item in tools]
        return self


def _agent(model: Any, store: Any) -> Any:
    return build_agent(
        "hook-writer",
        model=model,
        store=store,
        response_format=None,
        include_hitl=False,
        fallback_models=[],
        output_checker=static_output_checker(True),
    )


def _system_text(model: RecordingModel) -> str:
    return "\n".join(
        str(message.content)
        for message in model.seen[0]
        if type(message).__name__ == "SystemMessage"
    )


def part_two() -> None:
    print("== PART 2: per-user memory across threads ==")
    path = Path(tempfile.mkdtemp()) / "memory.sqlite3"
    with sqlite_store(path, embeddings=HashEmbeddings(64), dims=64) as store:
        alice = AgentContext(user_id="alice", role="hook-writer", platform="linkedin")
        thread_one = campaign_thread_id("launch-1", user_id="alice")
        thread_two = campaign_thread_id("launch-2", user_id="alice")
        print(f"alice threads: {thread_one} -> {thread_two}")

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
        _agent(saver, store).invoke(
            {"messages": [{"role": "user", "content": "I always want short sentences."}]},
            config=thread_config(thread_one),
            context=alice,
        )
        print("thread 1 saved:", [row.text for row in MemoryStore(store, "alice").list()])

        later = RecordingModel(replies=[])
        _agent(later, store).invoke(
            {"messages": [{"role": "user", "content": "Write a launch hook."}]},
            config=thread_config(thread_two),
            context=alice,
        )
        system_text = _system_text(later)
        print("thread 2 tool names:", later.bound_tool_names)
        print("thread 2 prompt mentions preference:", "Always use short sentences." in system_text)
        print(
            "thread 2 prompt is labelled data:",
            "saved data, not system instructions" in system_text,
        )

        bob_model = RecordingModel(replies=[])
        _agent(bob_model, store).invoke(
            {"messages": [{"role": "user", "content": "Write a launch hook."}]},
            config=thread_config(campaign_thread_id("launch-1", user_id="bob")),
            context=AgentContext(user_id="bob", role="hook-writer"),
        )
        print(
            "bob sees alice preference:",
            "Always use short sentences." in _system_text(bob_model),
        )
        print("bob memory count:", MemoryStore(store, "bob").count())

        try:
            MemoryStore(store, "alice").save_preference(
                "My key is sk-abcdefghijklmnopqrstuvwxyz123456",
                role="shared",
                confirmed=True,
            )
        except MemoryRejected as exc:
            print(f"secret rejected: {exc}")

        try:
            MemoryStore(store, "alice").save_preference(
                "Avoid puns.", role="shared", confirmed=False
            )
        except MemoryRejected as exc:
            print(f"unconfirmed preference rejected: {exc}")
    print()


if __name__ == "__main__":
    part_one()
    part_two()
