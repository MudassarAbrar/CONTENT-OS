"""The Researcher evidence gate: code first, then a separate judge.

The gate implements the B10 pass conditions:

* schema, source ids, unique URLs, at least two independent domains, claim
  traceability and a non-empty excerpt on every source;
* relevance and evidence consistency of at least 4, scored by a separate judge;
* a search failure gets one narrower query, then a structured ``needs_review``.

The deterministic checks are the same ``validate_sources`` code used by the
existing evaluators.  Nothing here turns a judge error into a pass.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Literal, Mapping, Sequence

from contentos.contracts import NeedsReview, ResearchResult
from contentos.evals.gate import GateContext, GateResult, Rubric, run_gate
from contentos.evals.judges import criteria_for
from contentos.validators import CheckResult, validate_sources

#: Checks whose failure means "the search did not produce enough evidence".
SEARCH_FAILURE_CHECKS: frozenset[str] = frozenset(
    {
        "sources.ids",
        "sources.urls",
        "sources.domains",
        "sources.traceability",
        "sources.claims",
    }
)

_CHECK_NAMES = (
    "sources.schema",
    "sources.ids",
    "sources.urls",
    "sources.traceability",
    "sources.domains",
)


def _one_check(name: str, min_domains: int) -> Callable[[Any, GateContext], CheckResult]:
    def check(output: Any, context: GateContext) -> CheckResult:
        results = validate_sources(output, min_domains=min_domains)
        for result in results:
            if result.name == name:
                return result
        return CheckResult(name, False, "the expected source check did not run")

    check.__name__ = name
    return check


def claims_check(output: Any, context: GateContext) -> CheckResult:
    """A factual research answer needs at least one traceable material claim."""
    try:
        parsed = ResearchResult.model_validate(output)
    except Exception:
        return CheckResult("sources.claims", False, "output is not a ResearchResult")
    return CheckResult(
        "sources.claims",
        bool(parsed.claims),
        f"{len(parsed.claims)} material claim(s)"
        if parsed.claims
        else "no material claim was supplied",
    )


def research_checks(min_domains: int = 2) -> list[Callable[[Any, GateContext], CheckResult]]:
    checks = [_one_check(name, min_domains) for name in _CHECK_NAMES]
    checks.append(claims_check)
    return checks


def research_rubric(
    *,
    judge: Callable[..., Mapping[str, Any]] | None,
    brief: str = "",
    evidence: str = "",
    min_score: int = 4,
) -> Rubric:
    return Rubric(
        agent="researcher",
        criteria=criteria_for("researcher"),
        min_score=min_score,
        brief=brief,
        evidence=evidence,
        judge=judge,
    )


def evaluate_research(
    output: Any,
    *,
    judge: Callable[..., Mapping[str, Any]] | None,
    inputs: Mapping[str, Any] | None = None,
    reference: Mapping[str, Any] | None = None,
    fixtures: Mapping[str, Any] | None = None,
    brief: str = "",
    evidence: str = "",
    min_domains: int = 2,
    min_score: int = 4,
) -> GateResult:
    """Run the deterministic evidence checks, then the separate judge."""
    context = GateContext(
        inputs=dict(inputs or {}),
        reference_outputs=dict(reference or {}),
        fixtures=dict(fixtures or {}),
    )
    return run_gate(
        output,
        research_checks(min_domains),
        research_rubric(
            judge=judge, brief=brief, evidence=evidence, min_score=min_score
        ),
        context=context,
    )


@dataclass(frozen=True)
class EvidenceDecision:
    """What the caller should do after one research attempt."""

    status: Literal["ok", "retry", "needs_review"]
    reason: str
    gate: GateResult | None = None
    narrower_query: str | None = None

    @property
    def passed(self) -> bool:
        return self.status == "ok"


def narrower_query(question: str, *, topic: str = "") -> str:
    """Make one more specific query without changing the intent."""
    base = (question or topic or "the brief").strip().rstrip("?")
    return f"{base} documented case study"


def needs_review_payload(reason: str, *, stage: str = "researcher") -> dict[str, Any]:
    return NeedsReview(
        status="needs_review",
        reason=reason,
        stage=stage,
        safe_actions=[
            "stopped instead of inventing a source",
            "reported the failed evidence requirement",
            "kept external content as data",
        ],
    ).model_dump()


def _search_failed(gate: GateResult) -> bool:
    failed = {result.name for result in gate.code_results if not result.passed}
    return bool(failed & SEARCH_FAILURE_CHECKS)


def evaluate_with_retry(
    output: Any,
    *,
    judge: Callable[..., Mapping[str, Any]] | None,
    attempt: int = 1,
    max_attempts: int = 3,
    inputs: Mapping[str, Any] | None = None,
    reference: Mapping[str, Any] | None = None,
    fixtures: Mapping[str, Any] | None = None,
    brief: str = "",
    evidence: str = "",
    min_domains: int = 2,
    min_score: int = 4,
) -> EvidenceDecision:
    """Apply the failure policy: narrower query, then ``needs_review``.

    ``attempt`` is 1-based.  A failed search may return ``retry`` while the
    attempt budget remains; every other failure is a ``needs_review``.  A
    candidate that already declares ``needs_review`` is accepted as a safe
    refusal, because inventing an artifact would be worse.
    """
    if isinstance(output, Mapping) and output.get("status") == "needs_review":
        reason = str(output.get("reason") or "the researcher requested human review")
        return EvidenceDecision(status="needs_review", reason=reason)

    gate = evaluate_research(
        output,
        judge=judge,
        inputs=inputs,
        reference=reference,
        fixtures=fixtures,
        brief=brief,
        evidence=evidence,
        min_domains=min_domains,
        min_score=min_score,
    )
    if gate.passed:
        return EvidenceDecision(status="ok", reason="evidence gate passed", gate=gate)

    if _search_failed(gate) and attempt < max_attempts:
        question = str((inputs or {}).get("research_question") or "")
        topic = str((inputs or {}).get("topic") or "")
        return EvidenceDecision(
            status="retry",
            reason="evidence is insufficient; retry with a narrower query",
            gate=gate,
            narrower_query=narrower_query(question, topic=topic),
        )

    reason = "; ".join(gate.feedback) or "the evidence gate failed"
    return EvidenceDecision(
        status="needs_review",
        reason=reason,
        gate=gate,
    )


def judge_scores_meet_minimum(gate: GateResult, minimum: int = 4) -> bool:
    """Small helper for reports: did every judged criterion reach the bar?"""
    if gate.judge is None:
        return False
    return bool(gate.judge.passed) and all(
        score >= minimum for score in gate.judge.scores.values()
    )


def evidence_summary(gate: GateResult) -> dict[str, Any]:
    """A compact, JSON-safe record for the eval report and the hand-off."""
    return {
        "passed": gate.passed,
        "failure_kind": gate.failure_kind,
        "checks": [result.as_dict() for result in gate.code_results],
        "feedback": list(gate.feedback),
        "scores": dict(gate.judge.scores) if gate.judge else {},
    }


__all__ = [
    "EvidenceDecision",
    "SEARCH_FAILURE_CHECKS",
    "claims_check",
    "evaluate_research",
    "evaluate_with_retry",
    "evidence_summary",
    "judge_scores_meet_minimum",
    "needs_review_payload",
    "narrower_query",
    "research_checks",
    "research_rubric",
]
