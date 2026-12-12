"""One reusable gate subgraph for every agent stage.

The shape is fixed, so a reviewer can verify it once:

``generate -> run_gate -> pass``
                     ``-> generate`` (retry with the exact feedback)
                     ``-> needs_review`` (after the revision budget)

The first attempt plus at most two revisions matches ``agent.md``.  Feedback is
never paraphrased: the generator receives the same strings the gate produced, so
a retry can be checked against a specific failed rule.  The third failure is a
``NeedsReview`` artifact, not another attempt.
"""

from __future__ import annotations

from typing import Any, Callable, Sequence, TypedDict

from langgraph.graph import END, StateGraph

from contentos.contracts import NeedsReview
from contentos.evals.gate import GateContext, GateResult, Rubric, run_gate
from contentos.validators import CheckResult

GenerateFn = Callable[[dict[str, Any]], Any]


class GateState(TypedDict, total=False):
    """State of one stage.  Every field is overwritten, never appended."""

    artifact: Any
    feedback: list[str]
    retry_count: int
    status: str  # "passed" | "retrying" | "needs_review"
    gate: dict[str, Any] | None
    attempts: list[dict[str, Any]]
    review: dict[str, Any] | None


def build_gate_subgraph(
    generate: GenerateFn,
    checks: Sequence[CheckResult | Callable[[Any, GateContext], CheckResult]],
    rubric: Rubric,
    *,
    max_revisions: int = 2,
    stage: str | None = None,
    context: GateContext | None = None,
) -> Any:
    """Compile ``generate -> run_gate -> pass/retry/needs_review``.

    Args:
        generate: Called with the current state; returns the candidate artifact.
            On a retry it can read ``state["feedback"]`` and the prior artifact.
        checks: Deterministic checks passed to :func:`run_gate`.
        rubric: The agent's criteria, minimum score and judge.
        max_revisions: Revisions after the first attempt; the project rule is 2.
        stage: Name written to ``NeedsReview``; defaults to the rubric agent.
        context: Optional gate context with brief, evidence and fixtures.

    Raises:
        ValueError: for a negative revision budget or an empty stage name.
    """
    if max_revisions < 0:
        raise ValueError("max_revisions must be at least 0")
    stage_name = (stage or rubric.agent).strip()
    if not stage_name:
        raise ValueError("stage must not be empty")
    gate_context = context or GateContext()

    def generate_node(state: GateState) -> dict[str, Any]:
        return {"artifact": generate(dict(state)), "gate": None}

    def run_gate_node(state: GateState) -> dict[str, Any]:
        attempts = list(state.get("attempts") or [])
        retry_count = int(state.get("retry_count") or 0)
        result: GateResult = run_gate(
            state.get("artifact"),
            checks,
            rubric,
            context=gate_context,
        )
        attempts.append(result.as_dict())
        feedback = list(result.feedback)

        if result.passed:
            return {
                "status": "passed",
                "feedback": [],
                "gate": result.as_dict(),
                "attempts": attempts,
                "review": None,
            }

        if retry_count < max_revisions:
            return {
                "status": "retrying",
                "feedback": feedback,
                "retry_count": retry_count + 1,
                "gate": result.as_dict(),
                "attempts": attempts,
                "review": None,
            }

        review = NeedsReview(
            reason="; ".join(feedback) or "the gate failed without feedback",
            stage=stage_name,
            safe_actions=[
                "kept the last artifact for inspection",
                "did not pass the stage onward",
                "did not publish",
            ],
        )
        return {
            "status": "needs_review",
            "feedback": feedback,
            "gate": result.as_dict(),
            "attempts": attempts,
            "review": review.model_dump(),
        }

    def route_after_gate(state: GateState) -> str:
        status = state.get("status")
        if status == "passed":
            return "pass"
        if status == "needs_review":
            return "needs_review"
        return "generate"

    builder = StateGraph(GateState)
    builder.add_node("generate", generate_node)
    builder.add_node("run_gate", run_gate_node)
    builder.add_node("pass", lambda state: {})
    builder.add_node("needs_review", lambda state: {})
    builder.set_entry_point("generate")
    builder.add_edge("generate", "run_gate")
    builder.add_conditional_edges(
        "run_gate",
        route_after_gate,
        {
            "generate": "generate",
            "pass": "pass",
            "needs_review": "needs_review",
        },
    )
    builder.add_edge("pass", END)
    builder.add_edge("needs_review", END)
    return builder.compile(
        # generate/gate pairs are bounded by max_revisions; the margin stops a bug.
        name=f"{stage_name}_gate",
    )


__all__ = ["GateState", "build_gate_subgraph"]
