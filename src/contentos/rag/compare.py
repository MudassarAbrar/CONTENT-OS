"""Compare naive, CRAG, Self-RAG and agentic retrieval on one question.

Each strategy is scored by the four evaluators that already live in
``contentos.evals.rag``: correctness, relevance, groundedness and retrieval
relevance.  The winning strategy, the per-criterion scores and the trace are
written to ``data/rag/strategy-choice.json`` so the choice is reviewable.

The hosted alternative is the provider's file-search/vector-store feature
(OpenAI Responses ``file_search`` or an equivalent managed store).  It removes
the local index, but the brand book then leaves the machine and the provider's
retrieval cannot be inspected chunk by chunk.  The local CRAG path is the
default here for that reason.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable, Mapping

from contentos.evals.rag import RagCase, evaluate_rag
from contentos.rag.agentic import agentic_answer
from contentos.rag.core import ModelLike, RagResult, missing_result
from contentos.rag.crag import WebSearch, crag_answer
from contentos.rag.naive import naive_answer
from contentos.rag.self_rag import self_rag_answer
from contentos.settings import resolve_project_path

DEFAULT_STRATEGY = "crag"
RECORD_PATH = "data/rag/strategy-choice.json"
TIE_ORDER: tuple[str, ...] = ("crag", "agentic", "self-rag", "naive")
HOSTED_ALTERNATIVE = (
    "A managed file-search/vector store (for example OpenAI Responses file_search) "
    "replaces the local index. It is simpler to operate but sends the brand book "
    "off-machine and hides the chunk-level retrieval that CRAG grades."
)


def _run(
    name: str,
    runner: Callable[[], RagResult],
) -> tuple[RagResult, str | None]:
    try:
        return runner(), None
    except Exception as exc:  # one bad strategy must not hide the others
        return (
            missing_result(
                "",
                f"{name} strategy failed ({type(exc).__name__})",
                strategy=name,
            ),
            f"{type(exc).__name__}: {exc}",
        )


def compare_strategies(
    question: str,
    index: Any,
    model: ModelLike,
    *,
    reference: str,
    judges: Mapping[str, Callable[..., Mapping[str, Any]]],
    k: int = 4,
    max_rewrites: int = 1,
    max_loops: int = 2,
    web_search: WebSearch | None = None,
    allow_web_search: bool = False,
    include_self_rag: bool = True,
) -> dict[str, Any]:
    """Run every strategy, score it four ways, and pick a winner."""
    runners: list[tuple[str, Callable[[], RagResult]]] = [
        ("naive", lambda: naive_answer(question, index, model, k=k)),
        (
            "crag",
            lambda: crag_answer(
                question,
                index,
                model,
                k=k,
                max_rewrites=max_rewrites,
                web_search=web_search,
                allow_web_search=allow_web_search,
            ),
        ),
        ("agentic", lambda: agentic_answer(question, index, model, k=k)),
    ]
    if include_self_rag:
        runners.insert(
            2,
            (
                "self-rag",
                lambda: self_rag_answer(
                    question, index, model, k=k, max_loops=max_loops
                ),
            ),
        )

    results: dict[str, dict[str, Any]] = {}
    for name, runner in runners:
        result, error = _run(name, runner)
        case = RagCase(
            question=question,
            answer=result.answer,
            context=result.context_text(),
            reference=reference,
            case_id=name,
        )
        evaluation = evaluate_rag(case, judges)
        criteria = evaluation["criteria"]
        scores = [
            int(item["score"]) if item.get("score") is not None else 0
            for item in criteria.values()
        ]
        results[name] = {
            "answer": result.answer,
            "missing": result.missing,
            "strategy": result.strategy,
            "steps": [dict(step) for step in result.steps],
            "passed": evaluation["passed"],
            "criteria_passed": sum(1 for item in criteria.values() if item["passed"]),
            "total_score": sum(scores),
            "criteria": criteria,
            "error": error,
        }

    def rank(name: str) -> tuple[int, int, int]:
        item = results[name]
        return (
            int(item["passed"]),
            int(item["criteria_passed"]),
            int(item["total_score"]),
        )

    ordered = sorted(
        results,
        key=lambda name: (
            tuple(-value for value in rank(name)),
            TIE_ORDER.index(name) if name in TIE_ORDER else 99,
        ),
    )
    chosen = ordered[0]
    return {
        "question": question,
        "reference": reference,
        "chosen": chosen,
        "default_strategy": DEFAULT_STRATEGY,
        "rationale": (
            f"{chosen} won on passed criteria, then total score; ties prefer "
            f"{', '.join(TIE_ORDER)}."
        ),
        "hosted_alternative": HOSTED_ALTERNATIVE,
        "results": results,
    }


def record_strategy_choice(
    comparison: Mapping[str, Any],
    path: str | Path | None = None,
) -> Path:
    """Write the chosen strategy and its scores for the hand-off record."""
    target = resolve_project_path(path or RECORD_PATH)
    target.parent.mkdir(parents=True, exist_ok=True)
    summary = {
        "question": comparison.get("question"),
        "chosen": comparison.get("chosen"),
        "default_strategy": comparison.get("default_strategy"),
        "rationale": comparison.get("rationale"),
        "hosted_alternative": comparison.get("hosted_alternative"),
        "results": {
            name: {
                "passed": item.get("passed"),
                "criteria_passed": item.get("criteria_passed"),
                "total_score": item.get("total_score"),
                "missing": item.get("missing"),
                "error": item.get("error"),
            }
            for name, item in (comparison.get("results") or {}).items()
        },
    }
    target.write_text(
        json.dumps(summary, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return target


__all__ = [
    "DEFAULT_STRATEGY",
    "HOSTED_ALTERNATIVE",
    "RECORD_PATH",
    "TIE_ORDER",
    "compare_strategies",
    "record_strategy_choice",
]
