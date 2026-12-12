"""Shared types and helpers for the four retrieval strategies.

A "model" here is deliberately small: a callable ``prompt -> text`` or any
LangChain chat model with ``invoke``.  Tests pass scripted callables, so every
branch is exercised without a network call.  Production passes models built by
``contentos.llm.get_model``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from typing import Any, Mapping, Sequence

from contentos.rag.prompts import render_rag_prompt

MISSING_PREFIX = "MISSING:"

#: A callable prompt -> text, or a LangChain chat model.
ModelLike = Any

_MISSING_RE = re.compile(r"^MISSING\s*:?\s*(.*)$", re.IGNORECASE | re.DOTALL)
_PUBLIC_FACT_HINTS: tuple[str, ...] = (
    "capital of",
    "current president",
    "population",
    "what year",
    "when was",
    "who is the president",
    "latest news",
    "stock price",
    "weather",
    "release date",
    "public record",
)


@dataclass(frozen=True)
class RetrievedChunk:
    """One passage returned by a vector store."""

    text: str
    source: str = ""
    page: int | None = None
    score: float | None = None
    kind: str = "text"

    @classmethod
    def from_document(cls, document: Any, score: float | None = None) -> "RetrievedChunk":
        metadata = dict(getattr(document, "metadata", {}) or {})
        page = metadata.get("page")
        return cls(
            text=str(getattr(document, "page_content", "")),
            source=str(metadata.get("source", "")),
            page=int(page) if isinstance(page, int) else None,
            score=float(score) if score is not None else None,
            kind=str(metadata.get("kind", "text")),
        )

    def as_context(self) -> str:
        where = self.source or "brand book"
        if self.page is not None:
            where = f"{where} p.{self.page}"
        return f"[{where}]\n{self.text.strip()}"

    def as_dict(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "source": self.source,
            "page": self.page,
            "score": self.score,
            "kind": self.kind,
        }


@dataclass(frozen=True)
class RagResult:
    """The answer plus enough trace to explain how it was produced."""

    answer: str
    contexts: tuple[RetrievedChunk, ...] = ()
    missing: bool = False
    strategy: str = ""
    steps: tuple[Mapping[str, Any], ...] = ()
    rewritten_query: str | None = None

    def context_text(self) -> str:
        return "\n\n".join(chunk.as_context() for chunk in self.contexts)

    def as_dict(self) -> dict[str, Any]:
        return {
            "strategy": self.strategy,
            "answer": self.answer,
            "missing": self.missing,
            "rewritten_query": self.rewritten_query,
            "steps": [dict(step) for step in self.steps],
            "contexts": [chunk.as_dict() for chunk in self.contexts],
        }


@dataclass(frozen=True)
class Grade:
    grade: str
    reason: str = ""

    @property
    def usable(self) -> bool:
        return self.grade in {"yes", "partly"}


@dataclass
class RetrievalTrace:
    """A tiny append-only trace used by the strategies and the demo."""

    steps: list[Mapping[str, Any]] = field(default_factory=list)

    def add(self, step: str, **values: Any) -> None:
        self.steps.append({"step": step, **values})

    def as_tuple(self) -> tuple[Mapping[str, Any], ...]:
        return tuple(self.steps)


def model_text(value: Any) -> str:
    """Extract plain text from a chat message, block list or raw value."""
    content = getattr(value, "content", value)
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, Mapping):
                text = block.get("text")
                if text:
                    parts.append(str(text))
        return "\n".join(parts)
    return str(content)


def call_model(model: ModelLike, prompt: str) -> str:
    """Call a scripted callable or a LangChain chat model with one prompt."""
    if isinstance(model, str):
        raise TypeError("a model name string was passed; build a model first")
    if callable(model) and not hasattr(model, "invoke"):
        return str(model(prompt))
    invoke = getattr(model, "invoke", None)
    if invoke is None:
        raise TypeError("model must be callable or expose invoke(prompt)")
    return model_text(invoke(prompt))


def parse_json_object(raw: str) -> dict[str, Any] | None:
    """Parse the first JSON object in a model reply; return None on failure."""
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z0-9_-]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        return None
    import json

    try:
        value = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return None
    return value if isinstance(value, dict) else None


def missing_detail(answer: str) -> str | None:
    """Return the detail after ``MISSING:`` or None for a normal answer."""
    match = _MISSING_RE.match(answer.strip())
    if not match:
        return None
    return match.group(1).strip() or "the requested detail is not in the brand book"


def missing_result(
    question: str,
    detail: str,
    *,
    strategy: str,
    steps: Sequence[Mapping[str, Any]] = (),
    contexts: Sequence[RetrievedChunk] = (),
) -> RagResult:
    text = detail.strip() or f"the brand book does not answer {question!r}"
    return RagResult(
        answer=f"{MISSING_PREFIX} {text}",
        contexts=tuple(contexts),
        missing=True,
        strategy=strategy,
        steps=tuple(steps),
    )


def retrieve(index: Any, query: str, k: int = 4) -> tuple[RetrievedChunk, ...]:
    """Ask a ``BrandIndex`` for chunks; tolerate an empty index."""
    found = index.search(query, k=k)
    return tuple(
        chunk if isinstance(chunk, RetrievedChunk) else RetrievedChunk.from_document(*chunk)
        for chunk in found
    )


def compose_answer(
    model: ModelLike,
    question: str,
    chunks: Sequence[RetrievedChunk],
) -> tuple[str, bool]:
    """Answer from supplied chunks only; return ``(answer, missing)``."""
    context = "\n\n".join(chunk.as_context() for chunk in chunks)
    prompt = render_rag_prompt("answer", question=question, context=context)
    answer = call_model(model, prompt).strip()
    detail = missing_detail(answer)
    if detail is not None:
        return f"{MISSING_PREFIX} {detail}", True
    if not answer:
        return f"{MISSING_PREFIX} the model returned no answer", True
    return answer, False


def grade_chunk(
    model: ModelLike,
    question: str,
    chunk: RetrievedChunk,
) -> Grade:
    """Grade one chunk yes/partly/no.  A malformed reply fails closed to no."""
    prompt = render_rag_prompt(
        "crag-grader", question=question, chunk=chunk.as_context()
    )
    raw = call_model(model, prompt)
    parsed = parse_json_object(raw) or {}
    grade = str(parsed.get("grade", "")).strip().casefold()
    if grade not in {"yes", "partly", "no"}:
        lowered = raw.strip().casefold()
        grade = lowered if lowered in {"yes", "partly", "no"} else "no"
    reason = str(parsed.get("reason", "")).strip() or "malformed or empty grader reply"
    return Grade(grade=grade, reason=reason)


def rewrite_query(model: ModelLike, question: str) -> str:
    """Rewrite the query once; the caller bounds how often this is used."""
    prompt = render_rag_prompt("query-rewriter", question=question)
    raw = call_model(model, prompt).strip()
    first = raw.splitlines()[0].strip().strip('"').strip("'")
    return first[:300] or question


def self_check(
    model: ModelLike,
    check: str,
    *,
    task: str,
    chunks: str = "",
    draft: str = "",
    default: bool = False,
) -> tuple[bool, str, str]:
    """Run one Self-RAG check.  A malformed reply uses the fail-safe default."""
    if check not in {"retrieve", "relevant", "grounded", "useful"}:
        raise ValueError(f"unknown Self-RAG check {check!r}")
    prompt = render_rag_prompt(
        "self-check",
        task=task,
        chunks=chunks,
        draft=draft,
        check=check,
    )
    raw = call_model(model, prompt)
    parsed = parse_json_object(raw)
    if parsed is None:
        return default, "malformed self-check reply", ""
    decision = parsed.get("decision")
    if isinstance(decision, str):
        decision = decision.strip().casefold() in {"true", "yes", "1"}
    if not isinstance(decision, bool):
        return default, "self-check has no boolean decision", ""
    evidence = str(parsed.get("evidence", "")).strip()
    missing = str(parsed.get("missing", "")).strip()
    return decision, evidence, missing


def is_public_fact_question(question: str) -> bool:
    """Conservative gate: only a clearly public question may use web search."""
    text = question.casefold()
    return any(hint in text for hint in _PUBLIC_FACT_HINTS)


def with_strategy(
    result: RagResult,
    *,
    strategy: str,
    steps: Sequence[Mapping[str, Any]] = (),
    rewritten_query: str | None = None,
) -> RagResult:
    """Return a copy with the strategy label and merged trace."""
    merged = tuple(steps) + result.steps
    return replace(
        result,
        strategy=strategy,
        steps=merged,
        rewritten_query=rewritten_query,
    )


__all__ = [
    "Grade",
    "MISSING_PREFIX",
    "ModelLike",
    "RagResult",
    "RetrievalTrace",
    "RetrievedChunk",
    "call_model",
    "compose_answer",
    "grade_chunk",
    "is_public_fact_question",
    "missing_detail",
    "missing_result",
    "model_text",
    "parse_json_object",
    "retrieve",
    "rewrite_query",
    "self_check",
    "with_strategy",
]
