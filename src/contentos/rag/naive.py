"""Naive two-step RAG: retrieve top-k, then answer from those chunks only.

This is the baseline.  It has no grading, no rewrite and no check loop, so it is
cheap and predictable, and it fails in exactly the expected way: a fluent answer
built from an irrelevant passage, or an invented answer when retrieval is empty.
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from contentos.rag.core import (
    ModelLike,
    RagResult,
    RetrievalTrace,
    compose_answer,
    missing_result,
    retrieve,
)


def naive_answer(
    question: str,
    index: Any,
    model: ModelLike,
    *,
    k: int = 4,
    steps: Sequence[Mapping[str, Any]] = (),
) -> RagResult:
    """Retrieve once and answer once; report MISSING when there is no context."""
    trace = RetrievalTrace(list(steps))
    chunks = retrieve(index, question, k=k)
    trace.add("retrieve", query=question, count=len(chunks), strategy="naive")
    if not chunks:
        return missing_result(
            question,
            "the brand book has no passages to answer this question",
            strategy="naive",
            steps=trace.as_tuple(),
        )

    answer, missing = compose_answer(model, question, chunks)
    trace.add(
        "answer",
        model_called=True,
        missing=missing,
        contexts=len(chunks),
    )
    if missing:
        return missing_result(
            question,
            answer.split(":", 1)[-1].strip(),
            strategy="naive",
            steps=trace.as_tuple(),
            contexts=chunks,
        )
    return RagResult(
        answer=answer,
        contexts=chunks,
        missing=False,
        strategy="naive",
        steps=trace.as_tuple(),
    )


__all__ = ["naive_answer"]
