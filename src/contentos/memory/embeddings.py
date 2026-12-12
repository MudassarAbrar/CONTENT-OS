"""Embedding selection for long-term memory.

Production uses the model named by ``EMBEDDING_MODEL`` (for example
``ollama:nomic-embed-text``).  ``HashEmbeddings`` is a deterministic, offline
stand-in for tests and demos: it hashes word tokens into a fixed-size vector, so
a query such as "coffee" ranks a saved sentence containing "coffee" first.

``HashEmbeddings`` is **not** a semantic model.  It is only used where a real
provider must not be contacted; the configured embedding model is still what a
deployment uses.
"""

from __future__ import annotations

import hashlib
import math
import re

from langchain_core.embeddings import Embeddings

from contentos.settings import env_int, env_str

DEFAULT_EMBEDDING_MODEL = "ollama:nomic-embed-text"
DEFAULT_EMBEDDING_DIMS = 768

_TOKEN_RE = re.compile(r"[a-z0-9']+")


class HashEmbeddings(Embeddings):
    """Deterministic token-hash embeddings for offline tests and demos."""

    def __init__(self, dimensions: int = 256) -> None:
        if dimensions < 8:
            msg = "HashEmbeddings needs at least 8 dimensions"
            raise ValueError(msg)
        self.dimensions = dimensions

    def _embed(self, text: str) -> list[float]:
        vector = [0.0] * self.dimensions
        for token in _TOKEN_RE.findall(text.casefold()):
            digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
            index = int.from_bytes(digest[:4], "big") % self.dimensions
            sign = 1.0 if digest[4] % 2 == 0 else -1.0
            vector[index] += sign
        norm = math.sqrt(sum(value * value for value in vector))
        if norm:
            return [value / norm for value in vector]
        return vector

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._embed(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._embed(text)


def get_embeddings(model: str | None = None) -> Embeddings:
    """Create the configured embedding model without contacting it yet."""
    from langchain.embeddings import init_embeddings

    selected = model or env_str("EMBEDDING_MODEL", DEFAULT_EMBEDDING_MODEL)
    if not selected:
        msg = "EMBEDDING_MODEL is empty; set it in .env"
        raise ValueError(msg)
    return init_embeddings(selected)


def embedding_dims() -> int:
    """Return the vector width expected by the configured model."""
    return env_int("EMBEDDING_DIMS", DEFAULT_EMBEDDING_DIMS)


__all__ = [
    "DEFAULT_EMBEDDING_DIMS",
    "DEFAULT_EMBEDDING_MODEL",
    "HashEmbeddings",
    "embedding_dims",
    "get_embeddings",
]
