"""The four retrieval-augmented evaluators.

Correctness, relevance, groundedness and retrieval relevance each get their own
judge call, own score and own reason.  One blended number hides which part of a
RAG answer failed: a fluent answer can be relevant but ungrounded, or grounded
in a passage that does not answer the question.

The judge callable is injected, so the whole module is testable offline and a
judge exception or a malformed reply fails closed.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Mapping, Sequence

from contentos.evals.fixtures import load_fixtures
from contentos.evals.judges import RAG_CRITERIA, make_rag_judge

RAG_MIN_SCORE = 4


@dataclass(frozen=True)
class RagCase:
    question: str
    answer: str
    context: str
    reference: str
    case_id: str = ""

    @classmethod
    def from_fixture(cls, fixture: Mapping[str, Any]) -> "RagCase":
        return cls(
            question=fixture["question"],
            answer=fixture["answer"],
            context=fixture["context"],
            reference=fixture["reference"],
            case_id=fixture["fixture_id"],
        )


def load_rag_cases() -> list[RagCase]:
    return [
        RagCase.from_fixture(item)
        for item in load_fixtures()["rag"].values()
    ]


def scripted_rag_judge(
    score: int = 4, reason: str = "the answer is supported by the context"
) -> Callable[..., Mapping[str, Any]]:
    """A deterministic judge for tests and the offline demonstration."""

    def judge(**kwargs: Any) -> Mapping[str, Any]:
        return {"score": score, "reason": reason}

    return judge


def _validate_reply(raw: Any) -> tuple[int, str] | None:
    if not isinstance(raw, Mapping):
        return None
    score = raw.get("score")
    reason = raw.get("reason")
    if isinstance(score, bool) or not isinstance(score, int) or not 1 <= score <= 5:
        return None
    if not isinstance(reason, str) or not reason.strip():
        return None
    return score, reason.strip()


def evaluate_rag(
    case: RagCase,
    judges: Mapping[str, Callable[..., Mapping[str, Any]]],
    *,
    min_score: int = RAG_MIN_SCORE,
    criteria: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Run the requested RAG criteria; an error or bad reply is a failure."""
    selected = tuple(criteria) if criteria is not None else RAG_CRITERIA
    unknown = [criterion for criterion in selected if criterion not in RAG_CRITERIA]
    if unknown:
        raise ValueError(f"unknown RAG criterion(s): {unknown}")
    missing = [criterion for criterion in selected if criterion not in judges]
    if missing:
        raise ValueError(f"missing RAG judge(s): {missing}")

    criteria_results: dict[str, dict[str, Any]] = {}
    for criterion in selected:
        try:
            raw = judges[criterion](
                question=case.question,
                reference=case.reference,
                context=case.context,
                answer=case.answer,
            )
        except Exception as exc:  # a raising judge is a failed criterion
            criteria_results[criterion] = {
                "score": None,
                "reason": f"judge error: {exc}",
                "passed": False,
            }
            continue
        validated = _validate_reply(raw)
        if validated is None:
            criteria_results[criterion] = {
                "score": None,
                "reason": f"invalid judge reply: {raw!r}",
                "passed": False,
            }
            continue
        score, reason = validated
        criteria_results[criterion] = {
            "score": score,
            "reason": reason,
            "passed": score >= min_score,
        }

    return {
        "case_id": case.case_id,
        "passed": all(item["passed"] for item in criteria_results.values()),
        "criteria": criteria_results,
    }


def build_rag_judges(*, judge_model: Any | None = None) -> dict[str, Any]:
    """Build one live judge per criterion.  Requires an OpenRouter key."""
    return {
        criterion: make_rag_judge(criterion, judge_model=judge_model)
        for criterion in RAG_CRITERIA
    }


def rag_evaluator(
    criterion: str, judge: Callable[..., Mapping[str, Any]]
) -> Callable[..., dict[str, Any]]:
    """LangSmith-compatible evaluator for one RAG criterion.

    The example's ``inputs`` holds ``question`` and ``context``;
    ``reference_outputs`` holds the reference answer; ``outputs`` is the answer.
    """
    if criterion not in RAG_CRITERIA:
        raise ValueError(f"unknown RAG criterion {criterion!r}")

    def evaluate(
        inputs: Any,
        outputs: Any,
        reference_outputs: Any = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        inputs = inputs or {}
        reference = reference_outputs or {}
        case = RagCase(
            question=str(inputs.get("question", "")),
            answer=outputs if isinstance(outputs, str) else str(outputs),
            context=str(inputs.get("context", "")),
            reference=str(
                reference.get("answer", reference)
                if isinstance(reference, Mapping)
                else reference
            ),
            case_id=str(inputs.get("case_id", "")),
        )
        result = evaluate_rag(case, {criterion: judge}, criteria=[criterion])
        item = result["criteria"][criterion]
        return {
            "key": criterion,
            "score": item["score"] if item["score"] is not None else 0,
            "comment": item["reason"],
        }

    evaluate.__name__ = f"rag_{criterion}"
    return evaluate


def rag_evaluators(
    *, judge_model: Any | None = None
) -> list[Callable[..., dict[str, Any]]]:
    judges = build_rag_judges(judge_model=judge_model)
    return [rag_evaluator(criterion, judges[criterion]) for criterion in RAG_CRITERIA]
