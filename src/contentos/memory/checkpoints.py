"""Checkpointers and small helpers for inspecting one campaign thread.

The app uses ``SqliteSaver`` for a durable local thread; tests use
``InMemorySaver``; ``AsyncSqliteSaver`` is provided for async graphs.  Production
is documented against ``PostgresSaver`` because SQLite is a single-process file.

One campaign owns one ``thread_id``:

    thread_id = campaign_thread_id(campaign_id, user_id="alice")

That single id is what makes ``get_state``, ``get_state_history`` and a resume
after a crash refer to the same campaign.
"""

from __future__ import annotations

import hashlib
import re
import sqlite3
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, AsyncIterator, Iterator

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.types import Command

from contentos.settings import env_str, resolve_project_path

DEFAULT_CHECKPOINT_PATH = "data/checkpoints/langgraph.sqlite"
MAX_THREAD_ID_LENGTH = 200

_SLUG_RE = re.compile(r"[^A-Za-z0-9_.:-]+")


class CheckpointError(RuntimeError):
    """A thread id or checkpointer configuration is not usable."""


def _slug(value: str) -> str:
    slug = _SLUG_RE.sub("-", value.strip()).strip("-")
    if not slug:
        raise CheckpointError("campaign_id and user_id must contain a letter or digit")
    return slug


def campaign_thread_id(campaign_id: str, *, user_id: str | None = None) -> str:
    """Return the one thread id for a campaign.

    The user id is included so two creators with the same campaign label cannot
    read each other's thread.  Very long ids are shortened with a stable hash,
    because Postgres stores thread ids in a bounded column.
    """
    if not str(campaign_id).strip():
        raise CheckpointError("campaign_id is required")
    parts = ["campaign"]
    if user_id:
        parts.append(_slug(str(user_id)))
    parts.append(_slug(str(campaign_id)))
    thread_id = ":".join(parts)
    if len(thread_id) > MAX_THREAD_ID_LENGTH:
        digest = hashlib.sha256(thread_id.encode("utf-8")).hexdigest()[:16]
        thread_id = thread_id[: MAX_THREAD_ID_LENGTH - 17] + ":" + digest
    return thread_id


def thread_config(thread_id: str) -> dict[str, dict[str, str]]:
    """Build the LangGraph config for a thread."""
    if not str(thread_id).strip():
        raise CheckpointError("thread_id is required")
    return {"configurable": {"thread_id": str(thread_id)}}


def memory_checkpointer() -> InMemorySaver:
    """Return the in-memory saver used by tests."""
    return InMemorySaver()


@contextmanager
def sqlite_checkpointer(
    path: str | Path = DEFAULT_CHECKPOINT_PATH,
) -> Iterator[SqliteSaver]:
    """Open a durable local checkpointer and create its tables.

    The connection stays open for the ``with`` block.  Closing it and opening a
    new one against the same file is the crash-recovery path exercised by the
    tests and the demo.
    """
    resolved = resolve_project_path(path)
    resolved.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(resolved), check_same_thread=False)
    try:
        saver = SqliteSaver(conn)
        saver.setup()
        yield saver
    finally:
        conn.close()


@asynccontextmanager
async def async_sqlite_checkpointer(
    path: str | Path = DEFAULT_CHECKPOINT_PATH,
) -> AsyncIterator[AsyncSqliteSaver]:
    """Async SQLite saver, for graphs driven with ``ainvoke``/``astream``."""
    resolved = resolve_project_path(path)
    resolved.parent.mkdir(parents=True, exist_ok=True)
    async with AsyncSqliteSaver.from_conn_string(str(resolved)) as saver:
        await saver.setup()
        yield saver


@contextmanager
def postgres_checkpointer(dsn: str) -> Iterator[Any]:
    """Production checkpointer.

    Install the extra first::

        pip install "langgraph-checkpoint-postgres>=3" "psycopg[binary]>=3.2"

    ``PostgresSaver`` is the sync class; use ``AsyncPostgresSaver`` for async
    graphs.  PostgreSQL is the production choice because several app processes
    can share one database and it survives a machine restart.  The DSN must come
    from an environment variable, never from source code or a log.
    """
    try:
        from langgraph.checkpoint.postgres import PostgresSaver
    except ImportError as exc:  # pragma: no cover - optional dependency
        raise CheckpointError(
            "PostgresSaver is not installed. Install "
            "'langgraph-checkpoint-postgres>=3' and 'psycopg[binary]>=3.2'."
        ) from exc
    if not dsn.strip():
        raise CheckpointError("A Postgres DSN is required")
    with PostgresSaver.from_conn_string(dsn) as saver:
        saver.setup()
        yield saver


@dataclass(frozen=True)
class ThreadSnapshot:
    """A small, printable view of one ``StateSnapshot``."""

    values: dict[str, Any]
    next: tuple[str, ...]
    step: int | None
    checkpoint_id: str | None
    created_at: str | None
    interrupts: tuple[Any, ...] = ()

    @property
    def is_interrupted(self) -> bool:
        return bool(self.interrupts)


def _to_view(snapshot: Any) -> ThreadSnapshot:
    configurable = (getattr(snapshot, "config", None) or {}).get("configurable", {})
    metadata = getattr(snapshot, "metadata", None) or {}
    interrupts: list[Any] = []
    for task in getattr(snapshot, "tasks", ()) or ():
        interrupts.extend(getattr(task, "interrupts", ()) or ())
    return ThreadSnapshot(
        values=dict(getattr(snapshot, "values", {}) or {}),
        next=tuple(getattr(snapshot, "next", ()) or ()),
        step=metadata.get("step"),
        checkpoint_id=configurable.get("checkpoint_id"),
        created_at=getattr(snapshot, "created_at", None),
        interrupts=tuple(interrupts),
    )


def state_snapshot(graph: Any, thread_id: str) -> ThreadSnapshot:
    """Read the latest checkpoint for one campaign thread."""
    return _to_view(graph.get_state(thread_config(thread_id)))


def state_history(
    graph: Any, thread_id: str, *, limit: int | None = None
) -> list[ThreadSnapshot]:
    """Read newest-first history for one campaign thread."""
    return [
        _to_view(snapshot)
        for snapshot in graph.get_state_history(thread_config(thread_id), limit=limit)
    ]


def resume_after_crash(graph: Any, thread_id: str) -> dict[str, Any]:
    """Continue from the latest checkpoint without repeating finished nodes.

    ``invoke(None, config)`` is LangGraph's resume form.  It loads the latest
    checkpoint and runs only the unfinished work; a node that already completed
    its side effect is not called again.
    """
    return graph.invoke(None, thread_config(thread_id))


async def aresume_after_crash(graph: Any, thread_id: str) -> dict[str, Any]:
    """Async twin of :func:`resume_after_crash`."""
    return await graph.ainvoke(None, thread_config(thread_id))


def resume_interrupt(graph: Any, thread_id: str, value: Any) -> dict[str, Any]:
    """Answer an ``interrupt()`` and continue the same thread."""
    return graph.invoke(Command(resume=value), thread_config(thread_id))


async def aresume_interrupt(graph: Any, thread_id: str, value: Any) -> dict[str, Any]:
    """Async twin of :func:`resume_interrupt`."""
    return await graph.ainvoke(Command(resume=value), thread_config(thread_id))


def _saver(graph_or_saver: Any) -> Any:
    saver = getattr(graph_or_saver, "checkpointer", None)
    return saver if saver is not None else graph_or_saver


def delete_thread(graph_or_saver: Any, thread_id: str) -> None:
    """Delete every checkpoint and pending write for one thread."""
    saver = _saver(graph_or_saver)
    deleter = getattr(saver, "delete_thread", None)
    if deleter is None:
        raise CheckpointError("this object has no delete_thread method")
    deleter(thread_id)


async def adelete_thread(graph_or_saver: Any, thread_id: str) -> None:
    """Async twin of :func:`delete_thread`."""
    saver = _saver(graph_or_saver)
    deleter = getattr(saver, "adelete_thread", None)
    if deleter is None:
        raise CheckpointError("this object has no adelete_thread method")
    await deleter(thread_id)


def configured_checkpoint_path() -> str:
    """Return the checkpoint path configured for the app."""
    return env_str("CHECKPOINT_PATH", DEFAULT_CHECKPOINT_PATH) or DEFAULT_CHECKPOINT_PATH


__all__ = [
    "CheckpointError",
    "DEFAULT_CHECKPOINT_PATH",
    "ThreadSnapshot",
    "adelete_thread",
    "aresume_after_crash",
    "aresume_interrupt",
    "async_sqlite_checkpointer",
    "campaign_thread_id",
    "configured_checkpoint_path",
    "delete_thread",
    "memory_checkpointer",
    "postgres_checkpointer",
    "resume_after_crash",
    "resume_interrupt",
    "sqlite_checkpointer",
    "state_history",
    "state_snapshot",
    "thread_config",
]
