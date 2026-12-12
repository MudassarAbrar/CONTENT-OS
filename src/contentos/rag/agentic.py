"""Agentic retrieval: the model plans the queries, then answers from them.

Unlike naive RAG, the question is not always the best search string.  The model
turns it into one or two specific brand-book queries, the retriever runs each,
and the passages are de-duplicated before the answer.  ``rag_tool`` exposes the
same retrieval step to the four roles that need brand voice.
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from contentos.rag.core import (
    ModelLike,
    RagResult,
    RetrievalTrace,
    RetrievedChunk,
    call_model,
    compose_answer,
    missing_detail,
    missing_result,
    parse_json_object,
    retrieve,
)
from contentos.rag.prompts import render_rag_prompt


def plan_retrieval(
    model: ModelLike,
    question: str,
    *,
    max_queries: int = 2,
) -> tuple[list[str], bool]:
    """Return planned queries and whether the brand book is needed."""
    limit = max(1, min(int(max_queries), 5))
    raw = call_model(
        model,
        render_rag_prompt("agentic-plan", question=question, max_queries=limit),
    )
    parsed = parse_json_object(raw) or {}
    raw_queries = parsed.get("queries")
    queries: list[str] = []
    if isinstance(raw_queries, list):
        for item in raw_queries:
            text = str(item).strip()
            if text and text not in queries:
                queries.append(text[:300])
    if not queries:
        queries = [question]
    queries = queries[:limit]

    needs = parsed.get("needs_brand_book", True)
    if isinstance(needs, str):
        needs = needs.strip().casefold() in {"true", "yes", "1"}
    if not isinstance(needs, bool):
        needs = True
    return queries, needs


def agentic_search(
    index: Any,
    queries: Sequence[str],
    *,
    k: int = 4,
) -> tuple[RetrievedChunk, ...]:
    """Run each planned query and de-duplicate the passages."""
    found: list[RetrievedChunk] = []
    seen: set[tuple[str, int | None, str]] = set()
    for query in queries:
        for chunk in retrieve(index, query, k=k):
            key = (chunk.source, chunk.page, chunk.text[:160])
            if key in seen:
                continue
            seen.add(key)
            found.append(chunk)
    return tuple(found)


def agentic_answer(
    question: str,
    index: Any,
    model: ModelLike,
    *,
    k: int = 4,
    max_queries: int = 2,
    steps: Sequence[Mapping[str, Any]] = (),
) -> RagResult:
    """Plan queries, retrieve, and answer from the de-duplicated passages."""
    trace = RetrievalTrace(list(steps))
    queries, needs_brand_book = plan_retrieval(
        model, question, max_queries=max_queries
    )
    trace.add(
        "plan",
        queries=queries,
        needs_brand_book=needs_brand_book,
    )
    if not needs_brand_book:
        answer = call_model(
            model,
            render_rag_prompt("direct-answer", question=question),
        ).strip()
        detail = missing_detail(answer)
        trace.add("direct_answer", model_called=True, missing=detail is not None)
        if detail is not None:
            return missing_result(
                question, detail, strategy="agentic", steps=trace.as_tuple()
            )
        return RagResult(
            answer=answer,
            missing=False,
            strategy="agentic",
            steps=trace.as_tuple(),
        )

    chunks = agentic_search(index, queries, k=k)
    trace.add("retrieve", queries=queries, count=len(chunks), strategy="agentic")
    if not chunks:
        return missing_result(
            question,
            "the brand book has no passages for the planned queries",
            strategy="agentic",
            steps=trace.as_tuple(),
        )

    answer, missing = compose_answer(model, question, chunks)
    trace.add("answer", model_called=True, contexts=len(chunks), missing=missing)
    if missing:
        return missing_result(
            question,
            answer.split(":", 1)[-1].strip(),
            strategy="agentic",
            steps=trace.as_tuple(),
            contexts=chunks,
        )
    return RagResult(
        answer=answer,
        contexts=chunks,
        missing=False,
        strategy="agentic",
        steps=trace.as_tuple(),
        rewritten_query=None,
    )


__all__ = ["agentic_answer", "agentic_search", "plan_retrieval"]
