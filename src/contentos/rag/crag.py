"""Corrective RAG (CRAG) for brand books.

Flow: retrieve -> grade every chunk yes/partly/no -> if nothing usable, rewrite
the query once and retrieve again -> if still nothing, fall back to the creator.
Web search is allowed only for a clearly public question, never to fill a missing
brand rule.  That last rule is what keeps a competitor's public page from
becoming the creator's brand voice.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any, Callable, Mapping, Sequence

from contentos.rag.core import (
    Grade,
    ModelLike,
    RagResult,
    RetrievalTrace,
    RetrievedChunk,
    compose_answer,
    grade_chunk,
    is_public_fact_question,
    missing_result,
    retrieve,
    rewrite_query,
)

WebSearch = Callable[[str], Sequence[Mapping[str, Any]] | str]

CREATOR_FALLBACK_TEMPLATE = (
    "the brand book does not contain an answer to {question!r}. "
    "Ask the creator to upload the relevant page or confirm the detail."
)


def _web_chunks(results: Sequence[Mapping[str, Any]] | str) -> tuple[RetrievedChunk, ...]:
    if isinstance(results, str):
        text = results.strip()
        return (RetrievedChunk(text=text, source="web search", kind="web"),) if text else ()
    chunks: list[RetrievedChunk] = []
    for item in results[:4]:
        if not isinstance(item, Mapping):
            continue
        text = str(
            item.get("snippet")
            or item.get("content")
            or item.get("text")
            or item.get("excerpt")
            or ""
        ).strip()
        if not text:
            continue
        title = str(item.get("title") or item.get("url") or "web result")
        chunks.append(
            RetrievedChunk(
                text=text,
                source=str(item.get("url") or title),
                kind="web",
            )
        )
    return tuple(chunks)


def crag_answer(
    question: str,
    index: Any,
    model: ModelLike,
    *,
    k: int = 4,
    max_rewrites: int = 1,
    web_search: WebSearch | None = None,
    allow_web_search: bool = False,
    steps: Sequence[Mapping[str, Any]] = (),
) -> RagResult:
    """Grade, correct once, and answer — or report the missing brand rule."""
    trace = RetrievalTrace(list(steps))
    query = question
    rewrites = 0
    chunks = retrieve(index, query, k=k)
    trace.add("retrieve", query=query, count=len(chunks), strategy="crag")

    while True:
        grades: list[tuple[RetrievedChunk, Grade]] = [
            (chunk, grade_chunk(model, question, chunk)) for chunk in chunks
        ]
        usable = [chunk for chunk, grade in grades if grade.usable]
        trace.add(
            "grade",
            yes=sum(1 for _, grade in grades if grade.grade == "yes"),
            partly=sum(1 for _, grade in grades if grade.grade == "partly"),
            no=sum(1 for _, grade in grades if grade.grade == "no"),
            usable=len(usable),
        )
        if usable:
            break
        if rewrites >= max_rewrites:
            break
        rewrites += 1
        query = rewrite_query(model, question)
        trace.add("rewrite", query=query)
        chunks = retrieve(index, query, k=k)
        trace.add("retrieve", query=query, count=len(chunks), strategy="crag")

    if usable:
        answer, missing = compose_answer(model, question, usable)
        trace.add("answer", model_called=True, contexts=len(usable), missing=missing)
        if missing:
            detail = answer.split(":", 1)[-1].strip()
            result = missing_result(
                question,
                detail,
                strategy="crag",
                steps=trace.as_tuple(),
                contexts=tuple(usable),
            )
        else:
            result = RagResult(
                answer=answer,
                contexts=tuple(usable),
                missing=False,
                strategy="crag",
                steps=trace.as_tuple(),
            )
        return replace(
            result,
            rewritten_query=query if query != question else None,
        )

    if (
        allow_web_search
        and web_search is not None
        and is_public_fact_question(question)
    ):
        try:
            web = _web_chunks(web_search(question))
        except Exception as exc:  # a failed search falls through to the creator
            trace.add("web_search", count=0, error=type(exc).__name__)
            web = ()
        else:
            trace.add("web_search", count=len(web))
        if web:
            answer, missing = compose_answer(model, question, web)
            trace.add("answer", model_called=True, contexts=len(web), missing=missing)
            if not missing:
                return RagResult(
                    answer=answer,
                    contexts=web,
                    missing=False,
                    strategy="crag+web",
                    steps=trace.as_tuple(),
                )

    trace.add(
        "creator_fallback",
        reason="no graded chunk answered the question",
        web_allowed=allow_web_search,
    )
    return replace(
        missing_result(
            question,
            CREATOR_FALLBACK_TEMPLATE.format(question=question),
            strategy="crag",
            steps=trace.as_tuple(),
            contexts=tuple(chunks),
        ),
        rewritten_query=query if query != question else None,
    )


__all__ = ["CREATOR_FALLBACK_TEMPLATE", "WebSearch", "crag_answer"]
