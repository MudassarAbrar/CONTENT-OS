"""Checkpointers: state, history, crash resume and thread deletion.

The demo graph is deliberately small: one side-effecting node, one node that can
crash, and one final node.  A resumed run must show the first side effect only
once.
"""

from __future__ import annotations

import asyncio
import operator
from typing import Annotated, TypedDict

import pytest
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from contentos.memory.checkpoints import (
    CheckpointError,
    adelete_thread,
    aresume_interrupt,
    async_sqlite_checkpointer,
    campaign_thread_id,
    delete_thread,
    memory_checkpointer,
    postgres_checkpointer,
    resume_after_crash,
    resume_interrupt,
    sqlite_checkpointer,
    state_history,
    state_snapshot,
    thread_config,
)


class DemoState(TypedDict, total=False):
    steps: Annotated[list[str], operator.add]
    approved: bool


class AsyncDemoState(TypedDict, total=False):
    steps: Annotated[list[str], operator.add]
    approved: bool


def _campaign_graph(calls: dict[str, int]):
    def first(state: DemoState) -> dict:
        del state
        calls["first"] = calls.get("first", 0) + 1
        return {"steps": ["first"]}

    def flaky(state: DemoState) -> dict:
        del state
        calls["flaky"] = calls.get("flaky", 0) + 1
        if calls["flaky"] == 1:
            raise RuntimeError("simulated crash")
        return {"steps": ["flaky"]}

    def last(state: DemoState) -> dict:
        del state
        calls["last"] = calls.get("last", 0) + 1
        return {"steps": ["last"]}

    builder = StateGraph(DemoState)
    builder.add_node("first", first)
    builder.add_node("flaky", flaky)
    builder.add_node("last", last)
    builder.add_edge(START, "first")
    builder.add_edge("first", "flaky")
    builder.add_edge("flaky", "last")
    builder.add_edge("last", END)
    return builder


def _approval_graph(calls: dict[str, int]):
    def first(state: DemoState) -> dict:
        del state
        calls["first"] = calls.get("first", 0) + 1
        return {"steps": ["first"]}

    def wait(state: DemoState) -> dict:
        answer = interrupt({"ask": "approve?"})
        return {"approved": bool(answer)}

    def last(state: DemoState) -> dict:
        del state
        calls["last"] = calls.get("last", 0) + 1
        return {"steps": ["last"]}

    builder = StateGraph(DemoState)
    builder.add_node("first", first)
    builder.add_node("wait", wait)
    builder.add_node("last", last)
    builder.add_edge(START, "first")
    builder.add_edge("first", "wait")
    builder.add_edge("wait", "last")
    builder.add_edge("last", END)
    return builder


def test_campaign_thread_id_is_stable_and_user_scoped() -> None:
    assert campaign_thread_id("launch-1", user_id="alice") == "campaign:alice:launch-1"
    assert campaign_thread_id("launch-1", user_id="alice") == campaign_thread_id(
        "launch-1", user_id="alice"
    )
    assert campaign_thread_id("launch-1", user_id="alice") != campaign_thread_id(
        "launch-1", user_id="bob"
    )
    long_id = campaign_thread_id("x" * 400, user_id="alice")
    assert len(long_id) <= 200
    with pytest.raises(CheckpointError):
        campaign_thread_id("   ")


def test_thread_config_requires_an_id() -> None:
    assert thread_config("t1") == {"configurable": {"thread_id": "t1"}}
    with pytest.raises(CheckpointError):
        thread_config("  ")


def test_memory_saver_state_history_and_delete() -> None:
    calls: dict[str, int] = {}
    saver = memory_checkpointer()
    graph = _approval_graph(calls).compile(checkpointer=saver)
    thread_id = "campaign:alice:in-memory"

    graph.invoke({"steps": [], "approved": False}, thread_config(thread_id))
    snapshot = state_snapshot(graph, thread_id)

    assert snapshot.values["steps"] == ["first"]
    assert snapshot.next == ("wait",)
    assert snapshot.is_interrupted
    assert snapshot.checkpoint_id

    history = state_history(graph, thread_id)
    assert len(history) >= 3
    assert history[0].checkpoint_id == snapshot.checkpoint_id

    result = resume_interrupt(graph, thread_id, True)
    assert result["steps"] == ["first", "last"]
    assert calls["first"] == 1

    delete_thread(graph, thread_id)
    assert state_snapshot(graph, thread_id).values == {}
    assert state_history(graph, thread_id) == []


def test_sqlite_resume_after_crash_does_not_repeat_a_finished_side_effect(
    tmp_path,
) -> None:
    calls: dict[str, int] = {}
    path = tmp_path / "checkpoints.sqlite"
    thread_id = "campaign:alice:crash"

    with sqlite_checkpointer(path) as saver:
        graph = _campaign_graph(calls).compile(checkpointer=saver)
        with pytest.raises(RuntimeError, match="simulated crash"):
            graph.invoke({"steps": [], "approved": False}, thread_config(thread_id))
        crashed = state_snapshot(graph, thread_id)
        assert crashed.values["steps"] == ["first"]
        assert crashed.next == ("flaky",)

    # Simulate a process crash: close the connection, reopen the same file.
    with sqlite_checkpointer(path) as saver:
        graph = _campaign_graph(calls).compile(checkpointer=saver)
        history_before = state_history(graph, thread_id)
        result = resume_after_crash(graph, thread_id)
        history_after = state_history(graph, thread_id)

    assert result["steps"] == ["first", "flaky", "last"]
    assert calls["first"] == 1, "the finished side effect must not run twice"
    assert calls["flaky"] == 2, "the failed node is retried once"
    assert calls["last"] == 1
    assert len(history_after) > len(history_before)


def test_sqlite_interrupt_survives_a_reconnect(tmp_path) -> None:
    calls: dict[str, int] = {}
    path = tmp_path / "approval.sqlite"
    thread_id = "campaign:bob:approval"

    with sqlite_checkpointer(path) as saver:
        graph = _approval_graph(calls).compile(checkpointer=saver)
        first = graph.invoke(
            {"steps": [], "approved": False}, thread_config(thread_id)
        )
        assert "__interrupt__" in first
        assert calls["first"] == 1

    with sqlite_checkpointer(path) as saver:
        graph = _approval_graph(calls).compile(checkpointer=saver)
        result = resume_interrupt(graph, thread_id, True)

    assert result["approved"] is True
    assert result["steps"] == ["first", "last"]
    assert calls["first"] == 1


def test_async_sqlite_saver_can_resume_and_delete(tmp_path) -> None:
    calls: dict[str, int] = {}
    path = tmp_path / "async.sqlite"
    thread_id = "campaign:alice:async"

    async def run() -> None:
        async def first(state: AsyncDemoState) -> dict:
            del state
            calls["first"] = calls.get("first", 0) + 1
            return {"steps": ["first"]}

        async def wait(state: AsyncDemoState) -> dict:
            answer = interrupt({"ask": "approve?"})
            return {"approved": bool(answer)}

        async def last(state: AsyncDemoState) -> dict:
            del state
            calls["last"] = calls.get("last", 0) + 1
            return {"steps": ["last"]}

        builder = StateGraph(AsyncDemoState)
        builder.add_node("first", first)
        builder.add_node("wait", wait)
        builder.add_node("last", last)
        builder.add_edge(START, "first")
        builder.add_edge("first", "wait")
        builder.add_edge("wait", "last")
        builder.add_edge("last", END)

        async with async_sqlite_checkpointer(path) as saver:
            graph = builder.compile(checkpointer=saver)
            first_run = await graph.ainvoke(
                {"steps": [], "approved": False}, thread_config(thread_id)
            )
            assert "__interrupt__" in first_run
            result = await aresume_interrupt(graph, thread_id, True)
            assert result["steps"] == ["first", "last"]
            assert calls["first"] == 1
            await adelete_thread(graph, thread_id)
            assert (await graph.aget_state(thread_config(thread_id))).values == {}

    asyncio.run(run())


def test_postgres_factory_explains_the_optional_dependency() -> None:
    try:
        import langgraph.checkpoint.postgres  # noqa: F401
    except ImportError:
        with pytest.raises(CheckpointError, match="langgraph-checkpoint-postgres"):
            with postgres_checkpointer("postgresql://example"):
                pass
    else:  # pragma: no cover - only when the production extra is installed
        pytest.skip("langgraph-checkpoint-postgres is installed")
