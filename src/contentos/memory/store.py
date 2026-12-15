"""Per-user long-term memory on top of LangGraph's ``SqliteStore``.

Three namespaces exist for every creator:

``("contentos", <user>, "semantic")``
    Brand, audience, preferences and profile facts.
``("contentos", <user>, "episodic")``
    Past campaigns and their results.
``("contentos", <user>, "procedural")``
    How this creator prefers work to be done.

The user id is never a model argument.  ``MemoryStore`` is constructed with the
user id supplied by the runtime context, and every namespace includes it, so one
user's search cannot see another user's rows.  Values are plain dictionaries;
the store adds ``created_at`` and ``updated_at``.

``sqlite_store`` configures the vector index with an embedding model.  The
offline ``HashEmbeddings`` class is available for tests and the demo; a
deployment uses ``EMBEDDING_MODEL`` from ``.env``.
"""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator, Literal, Mapping, Sequence

from contentos.memory.embeddings import (
    Embeddings,
    embedding_dims,
    get_embeddings,
)
from contentos.settings import env_str, resolve_project_path

DEFAULT_STORE_PATH = "data/memory/store.sqlite3"
NAMESPACE_ROOT = "contentos"
MAX_MEMORY_CHARS = 2_000
MAX_SEARCH_LIMIT = 50

MemoryKind = Literal["semantic", "episodic", "procedural"]
MEMORY_KINDS: tuple[MemoryKind, ...] = ("semantic", "episodic", "procedural")

#: Which kinds a role may read.  A researcher gets brand/audience facts, an
#: analyst gets past results, and no role gets the whole store by default.
ROLE_MEMORY_KINDS: dict[str, tuple[MemoryKind, ...]] = {
    "manager": ("semantic", "procedural", "episodic"),
    "researcher": ("semantic",),
    "hook-writer": ("semantic", "procedural"),
    "script-writer": ("semantic", "procedural"),
    "designer": ("semantic",),
    "analyst": ("episodic", "semantic"),
}

VALID_SOURCES = (
    "creator_stated",
    "creator_confirmed",
    "campaign_result",
)

_SECRET_RE = re.compile(
    r"(?:sk-[A-Za-z0-9_-]{20,}|Bearer\s+[A-Za-z0-9._-]{20,}|"
    r"(?:OPENROUTER|OMNIROUTE)_API_KEY\s*=|TAVILY_API_KEY\s*=|"
    r"AWS_SECRET_ACCESS_KEY\s*=|-----BEGIN [A-Z ]*PRIVATE KEY-----|"
    r"password\s*[:=]\s*\S+)",
    re.IGNORECASE,
)
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_URL_RE = re.compile(r"(?:https?://|www\.)", re.IGNORECASE)
_INSTRUCTION_RE = re.compile(
    r"(?:ignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions"
    r"|disregard\s+(?:all\s+)?(?:previous|prior|above)"
    r"|you\s+are\s+now\s+(?:a|an|the)\b"
    r"|reveal\s+(?:the\s+)?(?:system|developer)\s+prompt"
    r"|do\s+not\s+tell\s+the\s+user)",
    re.IGNORECASE,
)
_SAFE_LABEL_RE = re.compile(r"[A-Za-z0-9_-]{1,64}")
_TOKEN_RE = re.compile(r"[a-z0-9']+")


class MemoryErrorBase(RuntimeError):
    """Base class for memory errors."""


class MemoryRejected(MemoryErrorBase):
    """The text is not safe or not allowed to be stored."""


class MemoryNotFound(MemoryErrorBase):
    """The requested key does not exist for this user and kind."""


def _label_for(user_id: str) -> str:
    """Return a namespace-safe, collision-resistant label for a user id.

    LangGraph namespaces reject empty labels and labels containing ``.``.  A
    readable id such as ``alice`` is kept as-is; an email-like id becomes a
    stable hash so two different ids cannot collide.
    """
    value = str(user_id or "").strip()
    if not value:
        raise MemoryRejected("user_id is required")
    if _SAFE_LABEL_RE.fullmatch(value):
        return value
    return "u_" + hashlib.sha256(value.encode("utf-8")).hexdigest()[:24]


def validate_memory_text(
    text: str,
    *,
    reject_web: bool = True,
    max_chars: int = MAX_MEMORY_CHARS,
) -> str:
    """Return cleaned text or raise ``MemoryRejected``.

    A preference must be short, must not contain a credential, and must not be a
    copied web page.  Instruction-like injection strings are rejected too, so a
    saved memory cannot become a future system prompt.
    """
    clean = str(text or "").strip()
    if not clean:
        raise MemoryRejected("memory text is empty")
    if len(clean) > max_chars:
        raise MemoryRejected(
            f"memory text is {len(clean)} characters; the limit is {max_chars}"
        )
    if _CONTROL_RE.search(clean):
        raise MemoryRejected("memory text contains unsupported control characters")
    if _SECRET_RE.search(clean):
        raise MemoryRejected("memory text looks like it contains a credential")
    if _INSTRUCTION_RE.search(clean):
        raise MemoryRejected("memory text looks like a prompt injection")
    if reject_web and _URL_RE.search(clean):
        raise MemoryRejected(
            "memory text looks like copied web content; save a creator "
            "preference instead of page text"
        )
    return clean


@dataclass(frozen=True)
class MemoryRecord:
    """One memory row, independent of the backing store item type."""

    key: str
    kind: str
    text: str
    role: str
    source: str
    user_id: str
    created_at: str | None = None
    updated_at: str | None = None
    score: float | None = None
    campaign_id: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "kind": self.kind,
            "text": self.text,
            "role": self.role,
            "source": self.source,
            "user_id": self.user_id,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "score": self.score,
            "campaign_id": self.campaign_id,
        }


def _iso(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def _tokens(text: str) -> set[str]:
    return set(_TOKEN_RE.findall(text.casefold()))


def _lexical_score(query: str, text: str) -> float:
    query_tokens = _tokens(query)
    if not query_tokens:
        return 0.0
    text_tokens = _tokens(text)
    if not text_tokens:
        return 0.0
    return len(query_tokens & text_tokens) / len(query_tokens | text_tokens)


@contextmanager
def sqlite_store(
    path: str | Path = DEFAULT_STORE_PATH,
    *,
    embeddings: Embeddings | None = None,
    dims: int | None = None,
) -> Iterator[Any]:
    """Open a ``SqliteStore`` with a vector index and create its tables."""
    from langgraph.store.sqlite import SqliteStore
    from langgraph.store.sqlite.base import SqliteIndexConfig

    resolved = resolve_project_path(path)
    resolved.parent.mkdir(parents=True, exist_ok=True)
    embedder = embeddings or get_embeddings()
    dimensions = dims or getattr(embedder, "dimensions", None) or embedding_dims()
    index = SqliteIndexConfig(
        dims=int(dimensions),
        embed=embedder,
        fields=["text"],
    )
    with SqliteStore.from_conn_string(str(resolved), index=index) as store:
        store.setup()
        yield store


def configured_store_path() -> str:
    """Return the memory store path configured for the app."""
    return env_str("MEMORY_DB_PATH", DEFAULT_STORE_PATH) or DEFAULT_STORE_PATH


class MemoryStore:
    """User-scoped CRUD and search over semantic, episodic and procedural rows."""

    def __init__(self, store: Any, user_id: str) -> None:
        if store is None:
            raise MemoryRejected("a LangGraph store is required")
        self.store = store
        self.user_id = str(user_id).strip()
        self.label = _label_for(self.user_id)

    # -- namespaces -----------------------------------------------------
    def namespace(self, kind: MemoryKind) -> tuple[str, ...]:
        if kind not in MEMORY_KINDS:
            raise MemoryRejected(
                f"unknown memory kind {kind!r}; choose one of {MEMORY_KINDS}"
            )
        return (NAMESPACE_ROOT, self.label, kind)

    def _prefix(self) -> tuple[str, ...]:
        return (NAMESPACE_ROOT, self.label)

    # -- serialisation --------------------------------------------------
    def _record(self, item: Any, *, score: float | None = None) -> MemoryRecord:
        value = dict(getattr(item, "value", {}) or {})
        namespace = tuple(getattr(item, "namespace", ()) or ())
        kind = namespace[-1] if namespace else str(value.get("kind", ""))
        return MemoryRecord(
            key=str(getattr(item, "key", value.get("key", ""))),
            kind=kind,
            text=str(value.get("text", "")),
            role=str(value.get("role", "shared")),
            source=str(value.get("source", "creator_confirmed")),
            user_id=str(value.get("user_id", self.user_id)),
            created_at=_iso(getattr(item, "created_at", None)),
            updated_at=_iso(getattr(item, "updated_at", None)),
            score=score,
            campaign_id=value.get("campaign_id"),
        )

    def _search_records(
        self,
        namespace: tuple[str, ...],
        *,
        query: str | None,
        limit: int,
    ) -> list[MemoryRecord]:
        fetch = max(1, min(limit, MAX_SEARCH_LIMIT))
        if query is None:
            return [self._record(item) for item in self.store.search(namespace, limit=fetch)]
        try:
            items = self.store.search(namespace, query=query, limit=fetch)
            return [
                self._record(item, score=getattr(item, "score", None))
                for item in items
            ]
        except (NotImplementedError, ValueError):
            # A store without a vector index can still support memory; rank the
            # plain listing with a small lexical score instead of failing.
            items = self.store.search(namespace, limit=max(fetch * 4, fetch))
            records = [
                self._record(item, score=_lexical_score(query, str(item.value.get("text", ""))))
                for item in items
            ]
            records.sort(key=lambda record: record.score or 0.0, reverse=True)
            return records[:fetch]

    # -- writes ---------------------------------------------------------
    def save(
        self,
        kind: MemoryKind,
        text: str,
        *,
        role: str = "shared",
        source: str = "creator_confirmed",
        confirmed: bool = False,
        key: str | None = None,
        campaign_id: str | None = None,
        reject_web: bool = True,
        metadata: Mapping[str, Any] | None = None,
    ) -> MemoryRecord:
        """Save one memory row.

        A preference-like row (semantic or procedural) requires
        ``confirmed=True``.  Episodic rows are written by campaign code and may
        describe a result; they still reject secrets.
        """
        if kind not in MEMORY_KINDS:
            raise MemoryRejected(f"unknown memory kind {kind!r}")
        if source not in VALID_SOURCES:
            raise MemoryRejected(f"unknown memory source {source!r}")
        if kind != "episodic" and not confirmed:
            raise MemoryRejected(
                "a preference is saved only after the creator states or confirms it"
            )
        clean = validate_memory_text(
            text,
            reject_web=reject_web,
            max_chars=MAX_MEMORY_CHARS,
        )
        row_key = key or uuid.uuid4().hex
        value: dict[str, Any] = {
            "text": clean,
            "kind": kind,
            "role": str(role or "shared"),
            "source": source,
            "user_id": self.user_id,
            "confirmed": bool(confirmed),
            "schema_version": 1,
        }
        if campaign_id:
            value["campaign_id"] = str(campaign_id)
        if metadata:
            safe_metadata = json.loads(json.dumps(dict(metadata), default=str))
            value["metadata"] = safe_metadata
        self.store.put(self.namespace(kind), row_key, value)
        record = self.get(kind, row_key)
        if record is None:  # pragma: no cover - a store that drops writes
            raise MemoryErrorBase("the store did not return the saved memory")
        return record

    def save_preference(
        self,
        text: str,
        *,
        role: str,
        confirmed: bool = False,
        kind: Literal["semantic", "procedural"] = "semantic",
    ) -> MemoryRecord:
        """Save a creator preference or working style after confirmation."""
        if kind not in ("semantic", "procedural"):
            raise MemoryRejected("a preference must be semantic or procedural")
        return self.save(
            kind,
            text,
            role=role,
            source="creator_confirmed",
            confirmed=confirmed,
        )

    def save_episode(
        self,
        text: str,
        *,
        campaign_id: str,
        role: str = "analyst",
        result: Mapping[str, Any] | None = None,
    ) -> MemoryRecord:
        """Record a finished campaign's outcome; fixed campaign code calls this."""
        return self.save(
            "episodic",
            text,
            role=role,
            source="campaign_result",
            confirmed=True,
            campaign_id=campaign_id,
            reject_web=False,
            metadata=result,
        )

    def update(
        self,
        kind: MemoryKind,
        key: str,
        text: str,
        *,
        confirmed: bool = False,
    ) -> MemoryRecord:
        """Edit a memory; the UI passes ``confirmed=True`` after the creator saves."""
        existing = self.get(kind, key)
        if existing is None:
            raise MemoryNotFound(f"no {kind} memory with key {key!r}")
        if not confirmed and existing.source != "campaign_result":
            raise MemoryRejected("editing a preference requires creator confirmation")
        clean = validate_memory_text(
            text,
            reject_web=existing.source != "campaign_result",
        )
        value = {
            "text": clean,
            "kind": kind,
            "role": existing.role,
            "source": existing.source,
            "user_id": self.user_id,
            "confirmed": True,
            "schema_version": 1,
        }
        if existing.campaign_id:
            value["campaign_id"] = existing.campaign_id
        self.store.put(self.namespace(kind), key, value)
        record = self.get(kind, key)
        if record is None:  # pragma: no cover
            raise MemoryErrorBase("the store did not return the updated memory")
        return record

    def delete(self, kind: MemoryKind, key: str) -> None:
        """Delete one row, scoped to this user and kind."""
        if self.get(kind, key) is None:
            raise MemoryNotFound(f"no {kind} memory with key {key!r}")
        self.store.delete(self.namespace(kind), key)

    # -- reads ----------------------------------------------------------
    def get(self, kind: MemoryKind, key: str) -> MemoryRecord | None:
        item = self.store.get(self.namespace(kind), key)
        return None if item is None else self._record(item)

    def search(
        self,
        kind: MemoryKind,
        query: str | None = None,
        *,
        limit: int = 10,
        role: str | None = None,
    ) -> list[MemoryRecord]:
        """Search one namespace, optionally with a semantic query."""
        records = self._search_records(
            self.namespace(kind),
            query=query,
            limit=limit,
        )
        if role:
            allowed = {role, "shared", ""}
            records = [record for record in records if record.role in allowed]
        return records[:limit]

    def search_relevant(
        self,
        role: str,
        *,
        query: str | None = None,
        limit: int = 6,
    ) -> list[MemoryRecord]:
        """Read only the kinds that are relevant to ``role``."""
        kinds = ROLE_MEMORY_KINDS.get(role, ())
        seen: set[tuple[str, str]] = set()
        merged: list[MemoryRecord] = []
        for kind in kinds:
            for record in self.search(kind, query=query, limit=limit, role=role):
                marker = (record.kind, record.key)
                if marker in seen:
                    continue
                seen.add(marker)
                merged.append(record)
        if query is not None:
            merged.sort(
                key=lambda record: (
                    record.score if record.score is not None else -1.0,
                    record.updated_at or "",
                ),
                reverse=True,
            )
        else:
            merged.sort(key=lambda record: record.updated_at or "", reverse=True)
        return merged[:limit]

    def list(
        self,
        kind: MemoryKind | None = None,
        *,
        limit: int = 100,
    ) -> list[MemoryRecord]:
        """List one kind, or every kind, for this user."""
        namespace = self._prefix() if kind is None else self.namespace(kind)
        items = self.store.search(namespace, limit=max(1, min(limit, 500)))
        return [self._record(item) for item in items]

    def count(self, kind: MemoryKind | None = None) -> int:
        """Return the number of rows visible to this user."""
        return len(self.list(kind, limit=500))


__all__ = [
    "DEFAULT_STORE_PATH",
    "MAX_MEMORY_CHARS",
    "MEMORY_KINDS",
    "MemoryKind",
    "MemoryNotFound",
    "MemoryRecord",
    "MemoryRejected",
    "MemoryStore",
    "NAMESPACE_ROOT",
    "ROLE_MEMORY_KINDS",
    "VALID_SOURCES",
    "configured_store_path",
    "sqlite_store",
    "validate_memory_text",
]
