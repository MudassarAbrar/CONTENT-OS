"""The reusable gate subgraph: exact feedback, two revisions, then review."""

from __future__ import annotations

import pytest

from contentos.agents.gate_graph import build_gate_subgraph
from contentos.contracts import NeedsReview
from contentos.evals.gate import Rubric, ScriptedJudge
from contentos.validators import CheckResult


def exact_check(output, context):
    good = output.get("text") == "good"
    return CheckResult(
        name="text_rule",
        passed=good,
        detail="ok" if good else "text must be exactly 'good'",
    )


def passing_judge() -> ScriptedJudge:
    return ScriptedJudge(
        {
            "scores": {"quality": 5},
            "reasons": {"quality": "clear and grounded"},
            "pass": True,
            "fix_instructions": [],
        }
    )


def test_retry_receives_the_exact_feedback_and_can_pass() -> None:
    seen_feedback: list[list[str]] = []

    def generate(state):
        seen_feedback.append(list(state.get("feedback") or []))
        if state.get("feedback"):
            return {"text": "good"}
        return {"text": "bad"}

    rubric = Rubric(agent="hook-writer", criteria=("quality",), judge=passing_judge())
    graph = build_gate_subgraph(generate, [exact_check], rubric)

    result = graph.invoke({"retry_count": 0, "attempts": []})

    assert result["status"] == "passed"
    assert result["artifact"] == {"text": "good"}
    assert result["retry_count"] == 1
    assert len(result["attempts"]) == 2
    assert seen_feedback == [[], ["text_rule: text must be exactly 'good'"]]


def test_third_failure_returns_needs_review_instead_of_retrying() -> None:
    attempts: list[int] = []

    def generate(state):
        attempts.append(int(state.get("retry_count") or 0))
        return {"text": "bad"}

    rubric = Rubric(agent="script-writer", criteria=("quality",), judge=passing_judge())
    graph = build_gate_subgraph(generate, [exact_check], rubric, stage="caption")

    result = graph.invoke({"retry_count": 0, "attempts": []})

    assert result["status"] == "needs_review"
    assert result["retry_count"] == 2
    assert len(result["attempts"]) == 3
    assert attempts == [0, 1, 2]
    review = NeedsReview.model_validate(result["review"])
    assert review.status == "needs_review"
    assert review.stage == "caption"
    assert "text_rule" in review.reason


def test_a_judge_error_is_also_bounded_and_ends_in_needs_review() -> None:
    def generate(state):
        del state
        return {"text": "good"}

    rubric = Rubric(
        agent="analyst",
        criteria=("quality",),
        judge=ScriptedJudge(RuntimeError("judge unavailable")),
    )
    graph = build_gate_subgraph(generate, [exact_check], rubric)

    result = graph.invoke({"retry_count": 0, "attempts": []})

    assert result["status"] == "needs_review"
    assert result["gate"]["failure_kind"] == "judge_error"
    assert len(result["attempts"]) == 3


def test_zero_revisions_goes_straight_to_review_after_one_attempt() -> None:
    def generate(state):
        del state
        return {"text": "bad"}

    rubric = Rubric(agent="designer", criteria=("quality",), judge=passing_judge())
    graph = build_gate_subgraph(
        generate, [exact_check], rubric, max_revisions=0, stage="visual"
    )

    result = graph.invoke({"retry_count": 0, "attempts": []})

    assert result["status"] == "needs_review"
    assert len(result["attempts"]) == 1


def test_a_negative_revision_budget_is_rejected() -> None:
    with pytest.raises(ValueError, match="max_revisions"):
        build_gate_subgraph(
            lambda state: {"text": "bad"},
            [exact_check],
            Rubric(agent="hook-writer", criteria=("quality",)),
            max_revisions=-1,
        )
