"""Self-RAG: the model checks its own retrieval, relevance, grounding and use.

The checks are bounded.  A retrieval that is not relevant is rewritten at most
``max_loops`` times, an ungrounded draft is revised at most ``max_loops`` times,
and a draft that is not useful gets at most ``max_loops`` revisions.  Failure is
reported as ``MISSING`` rather than papered over with an invented brand fact.
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from contentos.rag.core import (
    ModelLike,
    RagResult,
    RetrievalTrace,
    call_model,
    compose_answer,
    missing_detail,
    missing_result,
    retrieve,
    rewrite_query,
    self_check,
)
from contentos.rag.prompts import render_rag_prompt


def _context(chunks: Sequence[Any]) -> str:
    return "\n\n".join(chunk.as_context() for chunk in chunks)


def self_rag_answer(
    question: str,
    index: Any,
    model: ModelLike,
    *,
    k: int = 4,
    max_loops: int = 2,
    steps: Sequence[Mapping[str, Any]] = (),
) -> RagResult:
    """Run Self-RAG with bounded retrieve/ground/useful loops."""
    trace = RetrievalTrace(list(steps))
    should_retrieve, evidence, _ = self_check(
        model,
        "retrieve",
        task=question,
        default=True,
    )
    trace.add(
        "self_check",
        check="retrieve",
        decision=should_retrieve,
        evidence=evidence,
    )
    if not should_retrieve:
        answer = call_model(
            model,
            render_rag_prompt("direct-answer", question=question),
        ).strip()
        detail = missing_detail(answer)
        trace.add("direct_answer", model_called=True, missing=detail is not None)
        if detail is not None:
            return missing_result(
                question, detail, strategy="self-rag", steps=trace.as_tuple()
            )
        return RagResult(
            answer=answer,
            missing=False,
            strategy="self-rag",
            steps=trace.as_tuple(),
        )

    query = question
    chunks = retrieve(index, query, k=k)
    trace.add("retrieve", query=query, count=len(chunks), strategy="self-rag")

    relevant_loops = 0
    while True:
        relevant, evidence, missing_text = self_check(
            model,
            "relevant",
            task=question,
            chunks=_context(chunks),
            default=False,
        )
        trace.add(
            "self_check",
            check="relevant",
            decision=relevant,
            evidence=evidence,
        )
        if relevant:
            break
        if relevant_loops >= max_loops:
            return missing_result(
                question,
                missing_text or "no retrieved brand-book passage was relevant",
                strategy="self-rag",
                steps=trace.as_tuple(),
                contexts=tuple(chunks),
            )
        relevant_loops += 1
        query = rewrite_query(model, question)
        trace.add("rewrite", query=query, reason="not relevant")
        chunks = retrieve(index, query, k=k)
        trace.add("retrieve", query=query, count=len(chunks), strategy="self-rag")

    answer, missing = compose_answer(model, question, chunks)
    trace.add("draft", model_called=True, missing=missing)
    if missing:
        return missing_result(
            question,
            answer.split(":", 1)[-1].strip(),
            strategy="self-rag",
            steps=trace.as_tuple(),
            contexts=tuple(chunks),
        )

    grounded_loops = 0
    while True:
        grounded, evidence, missing_text = self_check(
            model,
            "grounded",
            task=question,
            chunks=_context(chunks),
            draft=answer,
            default=False,
        )
        trace.add(
            "self_check",
            check="grounded",
            decision=grounded,
            evidence=evidence,
        )
        if grounded:
            break
        if grounded_loops >= max_loops:
            return missing_result(
                question,
                missing_text or "the draft could not be grounded in the brand book",
                strategy="self-rag",
                steps=trace.as_tuple(),
                contexts=tuple(chunks),
            )
        grounded_loops += 1
        answer, missing = compose_answer(model, question, chunks)
        trace.add("revise", reason="not grounded", missing=missing)
        if missing:
            return missing_result(
                question,
                answer.split(":", 1)[-1].strip(),
                strategy="self-rag",
                steps=trace.as_tuple(),
                contexts=tuple(chunks),
            )

    useful, evidence, _ = self_check(
        model,
        "useful",
        task=question,
        chunks=_context(chunks),
        draft=answer,
        default=True,
    )
    trace.add("self_check", check="useful", decision=useful, evidence=evidence)
    useful_loops = 0
    while not useful and useful_loops < max_loops:
        useful_loops += 1
        answer, missing = compose_answer(model, question, chunks)
        trace.add("revise", reason="not useful", missing=missing)
        if missing:
            return missing_result(
                question,
                answer.split(":", 1)[-1].strip(),
                strategy="self-rag",
                steps=trace.as_tuple(),
                contexts=tuple(chunks),
            )
        useful, evidence, _ = self_check(
            model,
            "useful",
            task=question,
            chunks=_context(chunks),
            draft=answer,
            default=True,
        )
        trace.add("self_check", check="useful", decision=useful, evidence=evidence)

    return RagResult(
        answer=answer,
        contexts=tuple(chunks),
        missing=False,
        strategy="self-rag",
        steps=trace.as_tuple(),
        rewritten_query=query if query != question else None,
    )


__all__ = ["self_rag_answer"]
