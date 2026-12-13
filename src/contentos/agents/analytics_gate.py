"""The Analyst gate: deterministic arithmetic checks first, then a judge.

``validate_analytics`` already proves the schema, the expected delta for each
metric within 0.01 percentage points, the arithmetic (``current - previous``)
and that every recommendation cites evidence.  B14 adds the rules a table of
numbers cannot express on its own:

* ``analytics.extra`` - no comparison for a metric that was not supplied;
* ``analytics.denominators`` - every rate uses the matching denominator;
* ``analytics.window`` - one stated window, equal to the supplied window;
* ``analytics.no_causal`` - a comparison is not a cause;
* ``analytics.recommendation_evidence`` - each recommendation points at a
  compared metric and proposes a test;
* ``analytics.limitations`` - a zero or missing denominator is named, not
  silently omitted.

The judge sees only a candidate that passed every code check.  A judge error
fails closed.  A retry is attributed to fields, and the merge restores every
field the gate did not name.
"""

from __future__ import annotations

import copy
import json
import re
from dataclasses import dataclass
from typing import Any, Callable, Mapping, Sequence

from contentos.contracts import AnalystResult, NeedsReview
from contentos.evals.gate import GateContext, GateResult, Rubric, run_gate
from contentos.evals.judges import criteria_for
from contentos.tools.metrics import METRIC_DENOMINATORS
from contentos.validators import CheckResult, validate_analytics

DEFAULT_TOLERANCE_PP = 0.01

#: Extra checks this step adds; the per-metric check names are dynamic.
EXTRA_CHECK_NAMES: tuple[str, ...] = (
    "analytics.extra",
    "analytics.denominators",
    "analytics.window",
    "analytics.no_causal",
    "analytics.recommendation_evidence",
    "analytics.limitations",
)

#: A strong causal claim is never supported by a two-window comparison.  The
#: bare noun "cause" is not matched on its own: "this is not a cause" is a
#: disclaimer.  A phrase such as "the cause of" is still a claim.
CAUSAL_RE = re.compile(
    r"(?<!\w)("
    r"caused|causes|causing|cause\s+of|"
    r"because|due\s+to|led\s+to|leads?\s+to|resulted\s+in|results?\s+in|"
    r"drove|drives|driven\s+by|proves?|proof"
    r")(?!\w)",
    re.IGNORECASE,
)

#: Which output fields a failed check lets the Analyst change.
CHECK_FIELDS: Mapping[str, tuple[str, ...]] = {
    "analytics.schema": (
        "metrics_summary",
        "comparisons",
        "recommendations",
        "limitations",
    ),
    "analytics.extra": ("comparisons",),
    "analytics.denominators": ("comparisons",),
    "analytics.window": ("metrics_summary",),
    "analytics.no_causal": ("recommendations", "limitations"),
    "analytics.recommendation_evidence": ("recommendations", "comparisons"),
    "analytics.limitations": ("limitations", "comparisons"),
}

#: Which fields a failed judge criterion lets the Analyst change.
FIELD_FOR_JUDGE: Mapping[str, str] = {
    "interpretation_accuracy": "metrics_summary, comparisons and recommendations",
    "evidence_linkage": "recommendations and comparisons",
    "actionability": "recommendations",
    "honesty_about_limitations": "limitations and comparisons",
}

CRITERION_FIELDS: Mapping[str, tuple[str, ...]] = {
    "interpretation_accuracy": (
        "metrics_summary",
        "comparisons",
        "recommendations",
    ),
    "evidence_linkage": ("recommendations", "comparisons"),
    "actionability": ("recommendations",),
    "honesty_about_limitations": ("limitations", "comparisons"),
}

ALL_FIELDS: tuple[str, ...] = (
    "metrics_summary",
    "comparisons",
    "recommendations",
    "limitations",
)

#: A comparison and its summary/limitations are written from the same numbers.
COUPLED_FIELDS: Mapping[str, tuple[str, ...]] = {
    "comparisons": ("metrics_summary", "limitations"),
    "metrics_summary": ("comparisons",),
    "limitations": ("comparisons",),
    "recommendations": ("comparisons",),
}


def _as_analyst(output: Any) -> AnalystResult | None:
    try:
        return AnalystResult.model_validate(output)
    except Exception:
        return None


def metric_check_names(
    expected_deltas: Mapping[str, float | None],
) -> tuple[str, ...]:
    names: list[str] = []
    for metric, expected in expected_deltas.items():
        if expected is None:
            names.append(f"analytics.{metric}.null")
        else:
            names.append(f"analytics.{metric}")
            names.append(f"analytics.{metric}.arithmetic")
    return tuple(names)


def all_check_names(expected_deltas: Mapping[str, float | None]) -> tuple[str, ...]:
    return (
        "analytics.schema",
        *metric_check_names(expected_deltas),
        "analytics.evidence",
        *EXTRA_CHECK_NAMES,
    )


def _one_check(
    name: str,
    expected_deltas: Mapping[str, float | None],
    tolerance_pp: float,
) -> Callable[[Any, GateContext], CheckResult]:
    def check(output: Any, context: GateContext) -> CheckResult:
        results = validate_analytics(
            output, expected_deltas, tolerance_pp=tolerance_pp
        )
        for result in results:
            if result.name == name:
                return result
        return CheckResult(name, False, "the expected analytics check did not run")

    check.__name__ = name
    return check


def _metrics_from(output: Any) -> AnalystResult | None:
    return _as_analyst(output)


def _extra_check(
    expected_deltas: Mapping[str, float | None],
) -> Callable[[Any, GateContext], CheckResult]:
    def check(output: Any, context: GateContext) -> CheckResult:
        parsed = _metrics_from(output)
        if parsed is None:
            return CheckResult(
                "analytics.extra", False, "the output is not an AnalystResult"
            )
        unexpected = sorted(
            {item.metric for item in parsed.comparisons}
            - set(expected_deltas)
        )
        if unexpected:
            return CheckResult(
                "analytics.extra",
                False,
                f"comparisons were added for unsupplied metrics: {unexpected}",
            )
        return CheckResult(
            "analytics.extra", True, "every comparison is for a supplied metric"
        )

    check.__name__ = "analytics.extra"
    return check


def _denominator_check(
    expected_denominators: Mapping[str, str] | None,
) -> Callable[[Any, GateContext], CheckResult]:
    expected = dict(METRIC_DENOMINATORS)
    expected.update(expected_denominators or {})

    def check(output: Any, context: GateContext) -> CheckResult:
        parsed = _metrics_from(output)
        if parsed is None:
            return CheckResult(
                "analytics.denominators", False, "the output is not an AnalystResult"
            )
        problems: list[str] = []
        for comparison in parsed.comparisons:
            denominator = comparison.denominator.strip()
            if not denominator:
                problems.append(f"{comparison.metric}: denominator is empty")
                continue
            if denominator.casefold() in {"0", "0.0"}:
                problems.append(f"{comparison.metric}: denominator is zero")
                continue
            wanted = expected.get(comparison.metric)
            if wanted and denominator.casefold() != wanted.casefold():
                problems.append(
                    f"{comparison.metric}: denominator {denominator!r} "
                    f"is not {wanted!r}"
                )
        if problems:
            return CheckResult(
                "analytics.denominators", False, "; ".join(problems[:5])
            )
        return CheckResult(
            "analytics.denominators",
            True,
            f"{len(parsed.comparisons)} comparison(s) use matching denominators",
        )

    check.__name__ = "analytics.denominators"
    return check


def _window_check(expected_window: str) -> Callable[[Any, GateContext], CheckResult]:
    def check(output: Any, context: GateContext) -> CheckResult:
        parsed = _metrics_from(output)
        if parsed is None:
            return CheckResult(
                "analytics.window", False, "the output is not an AnalystResult"
            )
        observed = str(parsed.metrics_summary.get("window") or "").strip()
        wanted = str(expected_window or context.inputs.get("window") or "").strip()
        if not observed:
            return CheckResult(
                "analytics.window", False, "metrics_summary.window is missing"
            )
        if wanted and observed.casefold() != wanted.casefold():
            return CheckResult(
                "analytics.window",
                False,
                f"window {observed!r} != supplied window {wanted!r}",
            )
        return CheckResult("analytics.window", True, f"window is {observed!r}")

    check.__name__ = "analytics.window"
    return check


def _no_causal_check() -> Callable[[Any, GateContext], CheckResult]:
    def check(output: Any, context: GateContext) -> CheckResult:
        parsed = _metrics_from(output)
        if parsed is None:
            return CheckResult(
                "analytics.no_causal", False, "the output is not an AnalystResult"
            )
        texts: list[str] = list(parsed.limitations)
        for item in parsed.recommendations:
            texts.extend((item.text, item.evidence, item.test))
        hits: list[str] = []
        for text in texts:
            for match in CAUSAL_RE.finditer(str(text)):
                hits.append(match.group(0))
        if hits:
            return CheckResult(
                "analytics.no_causal",
                False,
                "causal language is not supported by a two-window comparison: "
                + str(sorted({hit.casefold() for hit in hits})),
            )
        return CheckResult(
            "analytics.no_causal", True, "no causal claim appears in free text"
        )

    check.__name__ = "analytics.no_causal"
    return check


def _evidence_check() -> Callable[[Any, GateContext], CheckResult]:
    def check(output: Any, context: GateContext) -> CheckResult:
        parsed = _metrics_from(output)
        if parsed is None:
            return CheckResult(
                "analytics.recommendation_evidence",
                False,
                "the output is not an AnalystResult",
            )
        if not parsed.recommendations:
            return CheckResult(
                "analytics.recommendation_evidence",
                False,
                "at least one recommendation is required",
            )
        metrics = {item.metric.casefold() for item in parsed.comparisons}
        denominators = {item.denominator.casefold() for item in parsed.comparisons}
        tokens = metrics | denominators
        problems: list[str] = []
        for index, item in enumerate(parsed.recommendations, start=1):
            evidence = item.evidence.casefold()
            if not any(token and token in evidence for token in tokens):
                problems.append(
                    f"recommendation {index} cites no compared metric"
                )
            if not item.test.strip():
                problems.append(f"recommendation {index} has no test")
        if problems:
            return CheckResult(
                "analytics.recommendation_evidence", False, "; ".join(problems)
            )
        return CheckResult(
            "analytics.recommendation_evidence",
            True,
            f"{len(parsed.recommendations)} recommendation(s) cite a comparison",
        )

    check.__name__ = "analytics.recommendation_evidence"
    return check


def _limitations_check(
    expected_deltas: Mapping[str, float | None],
) -> Callable[[Any, GateContext], CheckResult]:
    undefined = {metric for metric, value in expected_deltas.items() if value is None}

    def check(output: Any, context: GateContext) -> CheckResult:
        parsed = _metrics_from(output)
        if parsed is None:
            return CheckResult(
                "analytics.limitations", False, "the output is not an AnalystResult"
            )
        if not parsed.limitations:
            return CheckResult(
                "analytics.limitations", False, "limitations must not be empty"
            )
        joined = " ".join(parsed.limitations).casefold()
        missing = sorted(metric for metric in undefined if metric.casefold() not in joined)
        if missing:
            return CheckResult(
                "analytics.limitations",
                False,
                f"undefined metrics are not named in limitations: {missing}",
            )
        return CheckResult(
            "analytics.limitations",
            True,
            f"{len(parsed.limitations)} limitation(s) are stated",
        )

    check.__name__ = "analytics.limitations"
    return check


def analytics_checks(
    expected_deltas: Mapping[str, float | None],
    *,
    expected_denominators: Mapping[str, str] | None = None,
    window: str = "",
    tolerance_pp: float = DEFAULT_TOLERANCE_PP,
) -> list[Callable[[Any, GateContext], CheckResult]]:
    """Deterministic checks, in a stable order, before the judge sees anything."""
    names = metric_check_names(expected_deltas)
    checks = [
        _one_check("analytics.schema", expected_deltas, tolerance_pp),
        *[_one_check(name, expected_deltas, tolerance_pp) for name in names],
        _one_check("analytics.evidence", expected_deltas, tolerance_pp),
        _extra_check(expected_deltas),
        _denominator_check(expected_denominators),
        _window_check(window),
        _no_causal_check(),
        _evidence_check(),
        _limitations_check(expected_deltas),
    ]
    return checks


def analytics_rubric(
    *,
    judge: Callable[..., Mapping[str, Any]] | None,
    brief: str = "",
    evidence: str = "",
    min_score: int = 4,
) -> Rubric:
    return Rubric(
        agent="analyst",
        criteria=criteria_for("analyst"),
        min_score=min_score,
        brief=brief,
        evidence=evidence,
        judge=judge,
    )


def evaluate_analytics(
    output: Any,
    *,
    expected_deltas: Mapping[str, float | None],
    expected_denominators: Mapping[str, str] | None = None,
    window: str = "",
    tolerance_pp: float = DEFAULT_TOLERANCE_PP,
    judge: Callable[..., Mapping[str, Any]] | None,
    inputs: Mapping[str, Any] | None = None,
    reference: Mapping[str, Any] | None = None,
    fixtures: Mapping[str, Any] | None = None,
    brief: str = "",
    evidence: str = "",
    min_score: int = 4,
) -> GateResult:
    """Run the deterministic analytics checks, then the separate judge."""
    context = GateContext(
        inputs=dict(inputs or {}),
        reference_outputs=dict(reference or {}),
        fixtures=dict(fixtures or {}),
    )
    return run_gate(
        output,
        analytics_checks(
            expected_deltas,
            expected_denominators=expected_denominators,
            window=window,
            tolerance_pp=tolerance_pp,
        ),
        analytics_rubric(
            judge=judge, brief=brief, evidence=evidence, min_score=min_score
        ),
        context=context,
    )


def failed_check_names(gate: GateResult) -> list[str]:
    return [result.name for result in gate.code_results if not result.passed]


def failed_criteria(gate: GateResult, *, min_score: int = 4) -> list[tuple[str, int]]:
    if gate.judge is None:
        return []
    return [
        (criterion, score)
        for criterion, score in gate.judge.scores.items()
        if score < min_score
    ]


def _expand_coupled(fields: tuple[str, ...]) -> tuple[str, ...]:
    expanded = list(fields)
    for field in fields:
        expanded.extend(COUPLED_FIELDS.get(field, ()))
    return tuple(dict.fromkeys(expanded))


@dataclass(frozen=True)
class AnalyticsAttribution:
    """Which constraints caused a gate failure, in reviewer-readable terms."""

    fields: tuple[str, ...] = ()
    failed_fields: tuple[str, ...] = ()
    checks: tuple[str, ...] = ()
    criteria: tuple[tuple[str, int], ...] = ()
    judge_error: bool = False
    reason: str = ""

    @property
    def failed(self) -> bool:
        return bool(self.fields or self.judge_error)


def _check_fields(name: str) -> tuple[str, ...]:
    if name in CHECK_FIELDS:
        return CHECK_FIELDS[name]
    if name.startswith("analytics.") and (
        name.endswith(".arithmetic") or name.endswith(".null")
    ):
        return ("comparisons", "limitations")
    if name.startswith("analytics.") and name != "analytics.schema":
        return ("comparisons", "metrics_summary", "limitations")
    return ALL_FIELDS


def failure_attribution(
    gate: GateResult, *, min_score: int = 4
) -> AnalyticsAttribution:
    """Turn a failed gate into the exact fields and checks to revise."""
    if gate.passed:
        return AnalyticsAttribution(reason="gate passed")

    if gate.failure_kind == "judge_error":
        return AnalyticsAttribution(
            judge_error=True,
            reason="; ".join(gate.feedback) or "the judge failed",
        )

    if gate.failure_kind == "judge":
        criteria = tuple(failed_criteria(gate, min_score=min_score))
        if not criteria:
            return AnalyticsAttribution(
                fields=("the whole AnalystResult",),
                failed_fields=ALL_FIELDS,
                criteria=(),
                reason="; ".join(gate.feedback) or "the judge returned pass=false",
            )
        fields = tuple(
            dict.fromkeys(
                FIELD_FOR_JUDGE.get(criterion, "the whole analysis")
                for criterion, _score in criteria
            )
        )
        exact = tuple(
            dict.fromkeys(
                field
                for criterion, _score in criteria
                for field in CRITERION_FIELDS.get(criterion, ALL_FIELDS)
            )
        )
        reason = "; ".join(
            f"{criterion} scored {score} (needs {min_score})"
            for criterion, score in criteria
        )
        return AnalyticsAttribution(
            fields=fields,
            failed_fields=_expand_coupled(exact),
            criteria=criteria,
            reason=reason,
        )

    checks = tuple(failed_check_names(gate))
    exact = tuple(
        dict.fromkeys(
            field for name in checks for field in _check_fields(name)
        )
    )
    # A failed check names the exact fields it owns, so the attribution and the
    # merge agree.  ``CHECK_FIELDS`` maps a check to a tuple of fields; a plain
    # ``dict.fromkeys`` over that mapping would keep the tuples instead of the
    # field names.
    fields = exact or ALL_FIELDS
    reason = "; ".join(gate.feedback) or "the deterministic analytics checks failed"
    return AnalyticsAttribution(
        fields=fields,
        failed_fields=_expand_coupled(exact),
        checks=checks,
        reason=reason,
    )


def merge_revision(
    previous: Mapping[str, Any] | None,
    revised: Mapping[str, Any] | None,
    failed_fields: Sequence[str],
) -> dict[str, Any] | None:
    """Restore every field the gate did not ask the model to change."""
    if not isinstance(previous, Mapping) or not isinstance(revised, Mapping):
        return None
    allowed = set(failed_fields) | {"status", "reason"}
    merged = dict(previous)
    for field, value in revised.items():
        if field in allowed or field not in merged:
            merged[field] = value
    return merged


def revision_instructions(gate: GateResult, *, min_score: int = 4) -> str:
    """A short instruction that names only the constraints that failed."""
    attribution = failure_attribution(gate, min_score=min_score)
    if not attribution.failed:
        return "No revision is needed."
    if attribution.judge_error:
        return f"The judge failed, so the gate fails closed. {attribution.reason}"

    lines = [
        "Revise only the failed constraints and keep every passing field unchanged.",
        f"Failed fields: {', '.join(attribution.fields)}.",
    ]
    if attribution.checks:
        failed = [
            result
            for result in gate.code_results
            if result.name in attribution.checks
        ]
        lines.append(
            "Failed code checks: "
            + "; ".join(f"{item.name}: {item.detail}" for item in failed)
            + "."
        )
    if attribution.criteria:
        lines.append(
            "Failed judge criteria: "
            + ", ".join(
                f"{criterion}={score}" for criterion, score in attribution.criteria
            )
            + "."
        )
    lines.append(f"Reason: {attribution.reason}.")
    return " ".join(lines)


def existing_review(output: Any) -> str | None:
    """Return the reason when the analyst itself asked for human review."""
    if not isinstance(output, Mapping):
        dump = getattr(output, "model_dump", None)
        if not callable(dump):
            return None
        output = dump()
    if output.get("status") != "needs_review":
        return None
    reason = str(output.get("reason") or "").strip()
    return reason or "the analyst requested human review"


def needs_review_payload(
    reason: str, *, stage: str = "analyst"
) -> dict[str, Any]:
    return NeedsReview(
        status="needs_review",
        reason=reason,
        stage=stage,
        safe_actions=[
            "stopped instead of reporting an unverified number",
            "named the failed metrics and denominators",
            "did not invent a comparison or a causal explanation",
        ],
    ).model_dump()


def analytics_summary(gate: GateResult) -> dict[str, Any]:
    """A compact, JSON-safe record for the eval report and the hand-off."""
    return {
        "passed": gate.passed,
        "failure_kind": gate.failure_kind,
        "checks": [result.as_dict() for result in gate.code_results],
        "feedback": list(gate.feedback),
        "scores": dict(gate.judge.scores) if gate.judge else {},
        "judge_passed": bool(gate.judge.passed) if gate.judge else None,
    }


def analytics_as_dict(output: Any) -> dict[str, Any] | None:
    if isinstance(output, Mapping):
        return copy.deepcopy(dict(output))
    dump = getattr(output, "model_dump", None)
    if callable(dump):
        return copy.deepcopy(dict(dump()))
    return None


def evidence_text(
    rows: Sequence[Mapping[str, Any]] | None,
    provenance: Mapping[str, Any] | None,
    *,
    topic: str,
    platform: str,
    window: str,
    expected_denominators: Mapping[str, str] | None = None,
) -> str:
    return json.dumps(
        {
            "topic": topic,
            "platform": platform,
            "window": window,
            "rows": list(rows or ()),
            "provenance": dict(provenance or {}),
            "expected_denominators": dict(
                expected_denominators or METRIC_DENOMINATORS
            ),
        },
        ensure_ascii=False,
        sort_keys=True,
        default=str,
    )


__all__ = [
    "ALL_FIELDS",
    "CAUSAL_RE",
    "CHECK_FIELDS",
    "COUPLED_FIELDS",
    "CRITERION_FIELDS",
    "DEFAULT_TOLERANCE_PP",
    "EXTRA_CHECK_NAMES",
    "AnalyticsAttribution",
    "all_check_names",
    "analytics_as_dict",
    "analytics_checks",
    "analytics_rubric",
    "analytics_summary",
    "evaluate_analytics",
    "evidence_text",
    "existing_review",
    "failed_check_names",
    "failed_criteria",
    "failure_attribution",
    "merge_revision",
    "metric_check_names",
    "needs_review_payload",
    "revision_instructions",
]
