"""Small UI-facing functions to view, edit and delete one creator's memories.

These functions are framework-free so they can be unit-tested and reused by a
Streamlit page.  The Streamlit renderer is optional and imports Streamlit only
when it is called.

Every function takes a ``MemoryStore`` that was constructed with the signed-in
user's id.  The UI never accepts a user id from the browser for a read or write.
"""

from __future__ import annotations

from typing import Any, Literal

from contentos.memory.store import (
    MEMORY_KINDS,
    MemoryKind,
    MemoryRecord,
    MemoryStore,
    validate_memory_text,
)


def list_memories(
    store: MemoryStore,
    kind: MemoryKind | None = None,
    *,
    limit: int = 100,
) -> list[MemoryRecord]:
    """Return this user's memories, newest first when the backend supports it."""
    return store.list(kind, limit=limit)


def search_memories(
    store: MemoryStore,
    query: str,
    *,
    kind: MemoryKind | None = None,
    limit: int = 10,
) -> list[MemoryRecord]:
    """Search one kind, or all kinds, with the configured embedding model."""
    if kind is not None:
        return store.search(kind, query, limit=limit)
    seen: set[tuple[str, str]] = set()
    results: list[MemoryRecord] = []
    for current in MEMORY_KINDS:
        for record in store.search(current, query, limit=limit):
            marker = (record.kind, record.key)
            if marker not in seen:
                seen.add(marker)
                results.append(record)
    results.sort(
        key=lambda record: (
            record.score if record.score is not None else -1.0,
            record.updated_at or "",
        ),
        reverse=True,
    )
    return results[:limit]


def create_memory(
    store: MemoryStore,
    kind: MemoryKind,
    text: str,
    *,
    role: str = "shared",
    confirmed: bool = False,
    campaign_id: str | None = None,
) -> MemoryRecord:
    """Create a row after the creator pressed Save in the UI."""
    if kind not in MEMORY_KINDS:
        raise ValueError(f"unknown memory kind {kind!r}")
    if kind == "episodic":
        if not campaign_id:
            raise ValueError("an episodic memory needs a campaign_id")
        return store.save_episode(
            text,
            campaign_id=campaign_id,
            role=role,
            result=None,
        )
    return store.save(
        kind,
        text,
        role=role,
        source="creator_confirmed",
        confirmed=confirmed,
    )


def update_memory(
    store: MemoryStore,
    kind: MemoryKind,
    key: str,
    text: str,
    *,
    confirmed: bool = False,
) -> MemoryRecord:
    """Edit one row; the UI passes ``confirmed=True`` when the creator saves."""
    validate_memory_text(text, reject_web=kind != "episodic")
    return store.update(kind, key, text, confirmed=confirmed)


def delete_memory(store: MemoryStore, kind: MemoryKind, key: str) -> None:
    """Delete one row after the UI asks for confirmation."""
    store.delete(kind, key)


def memory_rows(
    store: MemoryStore,
    kind: MemoryKind | None = None,
    *,
    limit: int = 100,
) -> list[dict[str, Any]]:
    """Return simple dictionaries for a table or JSON response."""
    return [record.as_dict() for record in list_memories(store, kind, limit=limit)]


def render_memory_manager(st: Any, store: MemoryStore) -> None:
    """Render a minimal Streamlit memory manager.

    The caller owns authentication and passes a store already scoped to the
    signed-in creator.  This function is intentionally small; the tested logic
    lives in the functions above.
    """
    st.subheader("Creator memories")
    kind: Literal["semantic", "episodic", "procedural"] = st.selectbox(
        "Memory type",
        MEMORY_KINDS,
        format_func=lambda value: {
            "semantic": "Brand, audience and preferences",
            "episodic": "Past campaigns and results",
            "procedural": "How you like work done",
        }[value],
    )
    rows = list_memories(store, kind)
    if not rows:
        st.info("No memories in this category yet.")
    for row in rows:
        with st.expander(row.text[:80] or "(empty)"):
            edited = st.text_area(
                "Text",
                value=row.text,
                key=f"memory-{kind}-{row.key}",
            )
            left, right = st.columns(2)
            if left.button("Save", key=f"save-{kind}-{row.key}"):
                update_memory(store, kind, row.key, edited, confirmed=True)
                st.success("Memory updated.")
                st.rerun()
            if right.button("Delete", key=f"delete-{kind}-{row.key}"):
                delete_memory(store, kind, row.key)
                st.warning("Memory deleted.")
                st.rerun()

    with st.form(f"new-{kind}-memory", clear_on_submit=True):
        new_text = st.text_area("Add a memory")
        submitted = st.form_submit_button("Save memory")
    if submitted and new_text.strip():
        create_memory(
            store,
            kind,
            new_text,
            confirmed=True,
            campaign_id="ui" if kind == "episodic" else None,
        )
        st.success("Memory saved.")
        st.rerun()


__all__ = [
    "create_memory",
    "delete_memory",
    "list_memories",
    "memory_rows",
    "render_memory_manager",
    "search_memories",
    "update_memory",
]
