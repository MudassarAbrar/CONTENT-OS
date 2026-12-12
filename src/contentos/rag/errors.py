"""Typed errors for the brand-book RAG package."""

from __future__ import annotations


class RagError(RuntimeError):
    """Base class for expected RAG failures."""


class RagDependencyError(RagError):
    """An optional backend or loader is not installed."""


class LoaderError(RagError):
    """A supplied brand-book file could not be read."""


class VectorStoreError(RagError):
    """A vector store could not be created or persisted."""


__all__ = [
    "LoaderError",
    "RagDependencyError",
    "RagError",
    "VectorStoreError",
]
