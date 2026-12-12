"""A per-user brand-book index, in memory by default and Chroma on demand.

The vector store begins as ``InMemoryVectorStore`` because it needs no service
and is enough for one creator's brand book.  ``Chroma`` is the persistence path
when the optional extra is installed; the collection is keyed by the creator id,
so one user's passages cannot appear in another user's results.

The registry is process-wide and keyed by ``user_id``.  The host registers an
index after an upload; ``rag_tool`` reads it through the runtime context's
``user_id``, never through a model argument.
"""

from __future__ import annotations

import hashlib
import re
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_core.vectorstores import InMemoryVectorStore

from contentos.rag.errors import RagDependencyError, VectorStoreError
from contentos.rag.loaders import (
    LoadReport,
    VisionCallable,
    load_brand_files,
)
from contentos.settings import env_int, env_str, resolve_project_path
from contentos.rag.splitter import (
    DEFAULT_CHUNK_OVERLAP,
    DEFAULT_CHUNK_SIZE,
    split_documents,
)

DEFAULT_BACKEND = "memory"
DEFAULT_PERSIST_DIR = "data/rag"


def _default_embeddings() -> Embeddings:
    from contentos.memory.embeddings import get_embeddings

    return get_embeddings()


def _collection_name(user_id: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9_-]", "-", user_id)[:32].strip("-") or "user"
    digest = hashlib.sha256(user_id.encode("utf-8")).hexdigest()[:8]
    return f"brand-{safe}-{digest}"


class BrandIndex:
    """One creator's chunks and the vector store that holds them."""

    def __init__(
        self,
        user_id: str,
        store: Any,
        *,
        embeddings: Embeddings | None = None,
        backend: str = DEFAULT_BACKEND,
    ) -> None:
        self.user_id = user_id
        self.store = store
        self.embeddings = embeddings
        self.backend = backend
        self._added = 0

    @classmethod
    def from_documents(
        cls,
        user_id: str,
        documents: Sequence[Document],
        *,
        embeddings: Embeddings | None = None,
        store: Any | None = None,
        backend: str = DEFAULT_BACKEND,
    ) -> "BrandIndex":
        if not user_id:
            raise ValueError("user_id is required for a brand index")
        active_embeddings = embeddings or _default_embeddings()
        vector_store = store if store is not None else InMemoryVectorStore(active_embeddings)
        index = cls(
            user_id,
            vector_store,
            embeddings=active_embeddings,
            backend=backend,
        )
        if documents:
            index.add_documents(documents)
        return index

    @property
    def count(self) -> int:
        store = self.store
        collection = getattr(store, "_collection", None)
        if collection is not None and hasattr(collection, "count"):
            try:
                return int(collection.count())
            except Exception:  # pragma: no cover - backend detail
                pass
        data = getattr(store, "store", None)
        if isinstance(data, dict):
            return len(data)
        return self._added

    def _tag(self, documents: Sequence[Document]) -> list[Document]:
        tagged: list[Document] = []
        for document in documents:
            metadata = dict(document.metadata or {})
            metadata["user_id"] = self.user_id
            tagged.append(Document(page_content=document.page_content, metadata=metadata))
        return tagged

    def add_documents(self, documents: Sequence[Document]) -> None:
        tagged = self._tag(documents)
        if not tagged:
            return
        try:
            self.store.add_documents(tagged)
        except Exception as exc:  # pragma: no cover - provider failure
            raise VectorStoreError(
                f"could not add documents for {self.user_id}: {type(exc).__name__}"
            ) from exc
        self._added += len(tagged)

    def search(self, query: str, k: int = 4) -> list[tuple[Document, float]]:
        """Return top-k passages, defensively filtered to this creator."""
        if not query.strip() or self.count == 0:
            return []
        limit = max(1, min(int(k), 20))
        try:
            found = self.store.similarity_search_with_score(query, k=limit)
        except Exception as exc:  # pragma: no cover - provider failure
            raise VectorStoreError(
                f"brand-book search failed ({type(exc).__name__})"
            ) from exc
        return [
            (document, score)
            for document, score in found
            if str((document.metadata or {}).get("user_id")) == self.user_id
        ]

    def as_retriever(self, k: int = 4) -> Any:
        """The LangChain retriever form, as requested by the lab brief."""
        return self.store.as_retriever(
            search_kwargs={"k": max(1, min(int(k), 20))}
        )

    def persist(self, path: str | Path | None = None) -> Path:
        """Persist a Chroma-backed index; an in-memory store cannot persist."""
        if self.backend != "chroma":
            raise VectorStoreError(
                "InMemoryVectorStore is not persistent; build the index with "
                "backend='chroma' (optional extra) to save it"
            )
        target = resolve_project_path(path or env_str("RAG_PERSIST_DIR", DEFAULT_PERSIST_DIR))
        target.mkdir(parents=True, exist_ok=True)
        persist = getattr(self.store, "persist", None)
        if callable(persist):
            try:
                persist()
            except Exception as exc:  # pragma: no cover - optional backend
                raise VectorStoreError(f"Chroma persist failed: {exc}") from exc
        return target


class IndexRegistry:
    """A process-wide map of ``user_id -> BrandIndex``."""

    def __init__(
        self,
        *,
        embeddings: Embeddings | None = None,
        backend: str = DEFAULT_BACKEND,
        persist_dir: str | Path | None = None,
    ) -> None:
        self.embeddings = embeddings
        self.backend = backend
        self.persist_dir = persist_dir
        self._indices: dict[str, BrandIndex] = {}
        self._lock = threading.Lock()

    def _embeddings_for(self) -> Embeddings:
        return self.embeddings or _default_embeddings()

    def _store_for(self, user_id: str, embeddings: Embeddings) -> tuple[Any, str]:
        if self.backend == "memory":
            return InMemoryVectorStore(embeddings), "memory"
        if self.backend != "chroma":
            raise VectorStoreError(
                f"unknown RAG vector backend {self.backend!r}; choose memory or chroma"
            )
        try:
            from langchain_chroma import Chroma
        except ImportError as exc:
            raise RagDependencyError(
                "Chroma needs the optional extra: pip install "
                "'contentos[chroma]' (langchain-chroma + chromadb)"
            ) from exc
        directory = resolve_project_path(
            self.persist_dir or env_str("RAG_PERSIST_DIR", DEFAULT_PERSIST_DIR)
        )
        directory.mkdir(parents=True, exist_ok=True)
        store = Chroma(
            collection_name=_collection_name(user_id),
            embedding_function=embeddings,
            persist_directory=str(directory),
        )
        return store, "chroma"

    def register(self, user_id: str, documents: Sequence[Document]) -> BrandIndex:
        """Create or replace one creator's index."""
        if not user_id:
            raise ValueError("user_id is required for a brand index")
        embeddings = self._embeddings_for()
        store, backend = self._store_for(user_id, embeddings)
        index = BrandIndex.from_documents(
            user_id,
            documents,
            embeddings=embeddings,
            store=store,
            backend=backend,
        )
        with self._lock:
            self._indices[user_id] = index
        return index

    def get(self, user_id: str) -> BrandIndex | None:
        with self._lock:
            return self._indices.get(user_id)

    def require(self, user_id: str) -> BrandIndex:
        index = self.get(user_id)
        if index is None:
            raise KeyError(user_id)
        return index

    def drop(self, user_id: str) -> bool:
        with self._lock:
            return self._indices.pop(user_id, None) is not None

    def clear(self) -> None:
        with self._lock:
            self._indices.clear()

    def __len__(self) -> int:
        with self._lock:
            return len(self._indices)

    def __contains__(self, user_id: object) -> bool:
        return self.get(str(user_id)) is not None


@dataclass(frozen=True)
class IngestResult:
    """The outcome of one upload: indexed, skipped, or partially failed."""

    user_id: str
    index: BrandIndex | None
    documents: tuple[Document, ...] = ()
    chunks: tuple[Document, ...] = ()
    errors: tuple[dict[str, str], ...] = ()
    skipped_reason: str = ""

    @property
    def skipped(self) -> bool:
        return self.index is None

    @property
    def chunk_count(self) -> int:
        return len(self.chunks)

    def as_dict(self) -> dict[str, Any]:
        return {
            "user_id": self.user_id,
            "indexed": not self.skipped,
            "documents": len(self.documents),
            "chunks": self.chunk_count,
            "errors": list(self.errors),
            "skipped_reason": self.skipped_reason,
        }


def build_user_index(
    user_id: str,
    paths: Sequence[str | Path],
    *,
    embeddings: Embeddings | None = None,
    vision: VisionCallable | None = None,
    use_docling: bool = False,
    registry: IndexRegistry | None = None,
    chunk_size: int | None = None,
    chunk_overlap: int | None = None,
) -> IngestResult:
    """Load, split and index one creator's uploaded brand files.

    No files means no work and no error: the caller sees ``skipped=True`` and can
    continue without RAG.  File-level failures are collected in ``errors``.
    """
    active_registry = registry if registry is not None else get_index_registry()
    report: LoadReport = load_brand_files(
        paths, vision=vision, use_docling=use_docling
    )
    if report.skipped:
        return IngestResult(
            user_id=user_id,
            index=None,
            errors=report.errors,
            skipped_reason=report.skipped_reason,
        )

    size = chunk_size if chunk_size is not None else env_int(
        "RAG_CHUNK_SIZE", DEFAULT_CHUNK_SIZE
    )
    overlap = chunk_overlap if chunk_overlap is not None else env_int(
        "RAG_CHUNK_OVERLAP", DEFAULT_CHUNK_OVERLAP
    )
    chunks = split_documents(
        report.documents, chunk_size=size, chunk_overlap=overlap
    )
    if not chunks:
        return IngestResult(
            user_id=user_id,
            index=None,
            documents=report.documents,
            errors=report.errors,
            skipped_reason="the uploaded files produced no text chunks",
        )
    index = active_registry.register(user_id, chunks)
    return IngestResult(
        user_id=user_id,
        index=index,
        documents=report.documents,
        chunks=tuple(chunks),
        errors=report.errors,
    )


_registry_lock = threading.Lock()
_default_registry: IndexRegistry | None = None


def configure_index_registry(registry: IndexRegistry | None) -> None:
    """Install the process-wide registry (tests call this with a fresh one)."""
    global _default_registry
    with _registry_lock:
        _default_registry = registry


def get_index_registry() -> IndexRegistry:
    """Return the configured registry, creating an in-memory one lazily."""
    global _default_registry
    with _registry_lock:
        if _default_registry is None:
            backend = env_str("RAG_VECTOR_BACKEND", DEFAULT_BACKEND) or DEFAULT_BACKEND
            _default_registry = IndexRegistry(
                backend=backend,
                persist_dir=env_str("RAG_PERSIST_DIR", DEFAULT_PERSIST_DIR),
            )
        return _default_registry


def reset_index_registry() -> None:
    """Drop every in-process index; used by tests and a creator logout."""
    global _default_registry
    with _registry_lock:
        if _default_registry is not None:
            _default_registry.clear()
        _default_registry = None


__all__ = [
    "BrandIndex",
    "DEFAULT_BACKEND",
    "DEFAULT_PERSIST_DIR",
    "IndexRegistry",
    "IngestResult",
    "build_user_index",
    "configure_index_registry",
    "get_index_registry",
    "reset_index_registry",
]
