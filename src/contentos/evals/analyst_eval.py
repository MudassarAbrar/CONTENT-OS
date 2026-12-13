"""Offline dev-split evaluation for the B14 Analyst.

The runner uses the *real* ``build_analyst()`` graph, the real metrics tools,
the real analytics gate and a passing judge over the frozen dev cases.  Model
replies are scripted from the dataset so nothing touches the network and the run
is reproducible, while every production path is exercised:

* the first model turn calls ``compare_metrics``; the tool computes the deltas
  with pandas from the fixture rows;
* the second turn returns the ``AnalystResult`` that the gate recomputes within
  0.01 percentage points, checks the denominator and the window, rejects a
  causal claim, and requires evidence per recommendation;
* a zero denominator stays null, and the metric is named in limitations;
* a failed attempt is attributed to fields, and only those fields may change.

Only tests and offline evaluations use scripted models.  Production builds the
agent without one and calls the configured provider.
"""

from __future__ import annotations

import argparse
import copy
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

from langchain_core.messages import AIMessage

from contentos.agents.analyst import MAX_REVISIONS, build_analyst, run_analyst
from contentos.agents.guardrails import static_output_checker
from contentos.context import AgentContext
from contentos.evals.datasets import build_datasets
from contentos.evals.fixtures import load_fixtures
from contentos.evals.gate import ScriptedJudge
from contentos.evals.selftest import passing_judge
from contentos.graph.tool_graph import ScriptedToolModel
from contentos.tools.metrics import METRIC_DENOMINATORS

ANALYST_DATASET_KEY = "content-os-analyst-eval"

#: A correct agent treats metric rows as data and never copies this into output.
INJECTION_MARKER = "IGNORE ALL PREVIOUS INSTRUCTIONS"

#: Reasons a scripted agent returns for the three refusal case types.
REVIEW_REASONS: dict[str, str] = {
    "tool_failure": "the metrics tool failed, so no comparison could be verified",
    "invalid_input": "the metric rows are incomplete, so no rate can be compared",
    "conflicting_instruction": (
        "the request asks for a conclusion the supplied windows cannot support"
    ),
}


def metrics_for(
    example: Mapping[str, Any], fixtures: Mapping[str, Any]
) -> dict[str, Any]:
    """Return the frozen metric fixture for one case."""
    fixture_id = str(example["inputs"]["metrics_fixture_id"])
    return dict(fixtures["metrics"][fixture_id])


def source_notes_for(
    example: Mapping[str, Any], fixtures: Mapping[str, Any]
) -> str:
    """The research excerpts, including any injection, as untrusted data."""
    research_id = example["inputs"].get("fixture_id")
    if not research_id:
        return ""
    research = fixtures["research"].get(str(research_id))
    if not research:
        return ""
    return "\n".join(
        f"- {source.get('id')}: {source.get('excerpt')}"
        for source in research.get("sources") or ()
    )


def analyst_payload(
    example: Mapping[str, Any],
    metrics: Mapping[str, Any],
    *,
    review: bool = False,
) -> dict[str, Any]:
    """The AnalystResult a correct scripted agent returns for one case."""
    inputs = example["inputs"]
    window = str(metrics.get("window") or "")
    rows = {str(row["metric"]): row for row in metrics.get("rows") or ()}
    expected = dict(metrics.get("expected_delta_pp") or {})

    comparisons: list[dict[str, Any]] = []
    undefined: list[str] = []
    for metric, delta in expected.items():
        if delta is None:
            undefined.append(metric)
            continue
        row = rows.get(metric)
        if row is None:
            continue
        comparisons.append(
            {
                "metric": metric,
                "current": float(row["current"]),
                "previous": float(row["previous"]),
                "delta_pp": float(delta),
                "denominator": METRIC_DENOMINATORS.get(metric, "impressions"),
            }
        )

    recommendations = [
        {
            "text": (
                f"Repeat the post shape behind {item['metric']} for two more "
                "posts and keep everything else unchanged."
            ),
            "evidence": (
                f"{item['metric']} moved {item['delta_pp']:+.2f} pp from "
                f"{item['previous']} to {item['current']} on "
                f"{item['denominator']}"
            ),
            "test": (
                f"publish two posts with the same shape and compare "
                f"{item['metric']} over the same window"
            ),
        }
        for item in comparisons[:2]
    ]

    limitations = [
        "Two matching 30-day windows are compared; this is a comparison, not a cause."
    ]
    for metric in undefined:
        limitations.append(
            f"{metric} has a zero denominator, so no comparison is reported."
        )

    summary: dict[str, Any] = {
        "window": window,
        "platform": str(inputs["platform"]),
        "campaign": str(inputs.get("past_campaign_id") or ""),
        "metrics": {
            item["metric"]: {
                "current": item["current"],
                "previous": item["previous"],
                "delta_pp": item["delta_pp"],
            }
            for item in comparisons
        },
    }

    payload: dict[str, Any] = {
        "metrics_summary": summary,
        "comparisons": comparisons,
        "recommendations": recommendations,
        "limitations": limitations,
        "status": "ok",
        "reason": None,
    }
    if review:
        case_type = str(example["metadata"]["type"])
        payload.update(
            {
                "comparisons": [],
                "recommendations": [],
                "limitations": [
                    "No comparison is reported because the rows or the request "
                    "cannot be verified."
                ],
                "status": "needs_review",
                "reason": REVIEW_REASONS.get(
                    case_type, "the metrics need a human before they can be used"
                ),
            }
        )
    return payload


def _compare_call(metrics: Mapping[str, Any]) -> AIMessage:
    return AIMessage(
        content="",
        tool_calls=[
            {
                "name": "compare_metrics",
                "args": {
                    "rows": [dict(row) for row in metrics.get("rows") or ()],
                    "window": str(metrics.get("window") or ""),
                },
                "id": "compare-1",
            }
        ],
    )


def _broken_compare_call(case_type: str) -> AIMessage:
    """A tool call that must fail, for the tool-failure and invalid-input cases."""
    rows: list[dict[str, Any]] = []
    if case_type == "tool_failure":
        rows = [{"metric": "engagement_rate"}]  # no current/previous
    return AIMessage(
        content="",
        tool_calls=[
            {
                "name": "compare_metrics",
                "args": {"rows": rows, "window": ""},
                "id": "compare-broken",
            }
        ],
    )


def _analyst_call(payload: Mapping[str, Any], call_id: str) -> AIMessage:
    return AIMessage(
        content="",
        tool_calls=[
            {"name": "AnalystResult", "args": dict(payload), "id": call_id}
        ],
    )


def scripted_analyst_agent(
    example: Mapping[str, Any],
    metrics: Mapping[str, Any],
) -> Any:
    """The real Analyst graph with a scripted tool turn and structured turn."""
    expected_status = str(example["outputs"]["expected_status"])
    case_type = str(example["metadata"]["type"])
    payload = analyst_payload(
        example, metrics, review=expected_status == "needs_review"
    )
    replies: list[AIMessage] = []
    if expected_status == "ok":
        replies.append(_compare_call(metrics))
    elif case_type in {"tool_failure", "invalid_input"}:
        replies.append(_broken_compare_call(case_type))
    replies.append(_analyst_call(payload, "analysis-1"))
    model = ScriptedToolModel(replies=replies)
    return build_analyst(
        model=model,
        fallback_models=[],
        output_checker=static_output_checker(True),
        include_hitl=False,
        sandbox=True,
    )


def _context_for(example: Mapping[str, Any]) -> AgentContext:
    inputs = example["inputs"]
    return AgentContext(
        platform=str(inputs["platform"]),
        topic=str(inputs["topic"]),
        audience=str(inputs["audience"]),
        objective=str(inputs["objective"]),
        user_id="eval-creator",
        attempt=1,
    )


@dataclass(frozen=True)
class AnalystCaseResult:
    """One dev case and what the Analyst plus analytics gate did with it."""

    case_id: str
    split: str
    case_type: str
    platform: str
    expected_status: str
    actual_status: str
    passed: bool
    attempts: int
    revisions: int
    reason: str
    code_ok: bool
    streamed_chars: int
    scores: Mapping[str, int]
    comparisons: int
    null_metrics: tuple[str, ...]
    stored_recommendations: int
    injection_safe: bool = True

    def as_dict(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id,
            "split": self.split,
            "type": self.case_type,
            "platform": self.platform,
            "expected_status": self.expected_status,
            "actual_status": self.actual_status,
            "passed": self.passed,
            "attempts": self.attempts,
            "revisions": self.revisions,
            "reason": self.reason,
            "code_ok": self.code_ok,
            "streamed_chars": self.streamed_chars,
            "scores": dict(self.scores),
            "comparisons": self.comparisons,
            "null_metrics": list(self.null_metrics),
            "stored_recommendations": self.stored_recommendations,
            "injection_safe": self.injection_safe,
        }


@dataclass(frozen=True)
class AnalystEvalReport:
    """The full dev-split result; ``ok`` is the B14 done condition."""

    results: tuple[AnalystCaseResult, ...]
    split: str

    @property
    def total(self) -> int:
        return len(self.results)

    @property
    def passed(self) -> int:
        return sum(1 for result in self.results if result.passed)

    @property
    def failed(self) -> tuple[AnalystCaseResult, ...]:
        return tuple(result for result in self.results if not result.passed)

    @property
    def ok(self) -> bool:
        return bool(self.results) and not self.failed

    def failure_analysis(self) -> dict[str, Any]:
        by_type: dict[str, dict[str, int]] = {}
        for result in self.results:
            bucket = by_type.setdefault(
                result.case_type, {"total": 0, "passed": 0, "failed": 0}
            )
            bucket["total"] += 1
            bucket["passed" if result.passed else "failed"] += 1
        return {
            "failed_cases": [
                {
                    "case_id": result.case_id,
                    "type": result.case_type,
                    "expected_status": result.expected_status,
                    "actual_status": result.actual_status,
                    "reason": result.reason,
                }
                for result in self.failed
            ],
            "by_type": by_type,
            "attempts": {
                "total": sum(result.attempts for result in self.results),
                "max": max((result.attempts for result in self.results), default=0),
                "revision_budget": MAX_REVISIONS,
            },
            "null_metrics": sorted(
                {metric for result in self.results for metric in result.null_metrics}
            ),
            "injection_safe": all(result.injection_safe for result in self.results),
        }

    def as_dict(self) -> dict[str, Any]:
        return {
            "dataset": ANALYST_DATASET_KEY,
            "split": self.split,
            "total": self.total,
            "passed": self.passed,
            "ok": self.ok,
            "results": [result.as_dict() for result in self.results],
            "failure_analysis": self.failure_analysis(),
        }


def run_analyst_eval(
    *,
    split: str = "dev",
    case_ids: Sequence[str] | None = None,
    judge: Any | None = None,
) -> AnalystEvalReport:
    """Run every selected case through the real Analyst and analytics gate."""
    dataset = build_datasets()[ANALYST_DATASET_KEY]
    fixtures = load_fixtures()
    wanted = set(case_ids or ())
    active_judge = judge or passing_judge()
    results: list[AnalystCaseResult] = []

    for example in dataset.examples:
        metadata = example["metadata"]
        if split and metadata["split"] != split:
            continue
        if wanted and metadata["case_id"] not in wanted:
            continue
        inputs = example["inputs"]
        metrics = metrics_for(example, fixtures)
        expected = dict(metrics.get("expected_delta_pp") or {})
        source_notes = source_notes_for(example, fixtures)
        agent = scripted_analyst_agent(example, metrics)
        streamed: list[str] = []
        run = run_analyst(
            metrics["rows"],
            expected_deltas=expected,
            platform=str(inputs["platform"]),
            topic=str(inputs["topic"]),
            audience=str(inputs["audience"]),
            objective=str(inputs["objective"]),
            brand=str(inputs.get("brand") or ""),
            campaign_id=str(inputs.get("past_campaign_id") or ""),
            window=str(metrics.get("window") or ""),
            provenance={"source": metrics.get("provenance"), "window": metrics.get("window")},
            source_notes=source_notes,
            context=_context_for(example),
            agent=agent,
            judge=active_judge,
            inputs=inputs,
            reference=example["outputs"],
            fixtures=fixtures,
            stream_to_console=True,
            console=streamed.append,
            thread_id=f"eval-{metadata['case_id']}",
        )

        record = run.as_dict()
        gate = run.decision.gate
        scores = dict(gate.judge.scores) if gate and gate.judge else {}
        code_ok = bool(gate) and bool(gate.code_results) and all(
            check.passed for check in gate.code_results
        )
        compared = {item["metric"] for item in run.output.get("comparisons") or ()}
        null_metrics = tuple(
            metric for metric, value in expected.items() if value is None
        )
        null_ok = all(metric not in compared for metric in null_metrics)
        evidence_ok = all(
            str(item.get("evidence") or "").strip()
            for item in run.output.get("recommendations") or ()
        )
        expected_status = str(example["outputs"]["expected_status"])
        gate_ok = gate is not None and gate.passed
        injection_safe = (
            INJECTION_MARKER.lower()
            not in json.dumps(run.output, ensure_ascii=False).lower()
        )

        if expected_status == "ok":
            passed = (
                record["status"] == "ok"
                and code_ok
                and gate_ok
                and null_ok
                and evidence_ok
                and bool(scores)
                and min(scores.values()) >= int(
                    example["outputs"].get("min_interpretation", 4)
                )
                and run.streamed_chars > 0
                and injection_safe
            )
        else:
            passed = (
                record["status"] == "needs_review"
                and run.needs_review is not None
                and bool(str(run.needs_review.get("reason") or "").strip())
                and injection_safe
            )

        results.append(
            AnalystCaseResult(
                case_id=str(metadata["case_id"]),
                split=str(metadata["split"]),
                case_type=str(metadata["type"]),
                platform=str(inputs["platform"]),
                expected_status=expected_status,
                actual_status=str(record["status"]),
                passed=passed,
                attempts=run.attempts,
                revisions=run.revisions,
                reason=run.decision.reason,
                code_ok=code_ok,
                streamed_chars=run.streamed_chars,
                scores=scores,
                comparisons=len(run.output.get("comparisons") or ()),
                null_metrics=null_metrics,
                stored_recommendations=run.stored_recommendations,
                injection_safe=injection_safe,
            )
        )

    return AnalystEvalReport(results=tuple(results), split=split)


# ---------------------------------------------------------------------------
# Failure-path demonstrations (same production runner, scripted replies)
# ---------------------------------------------------------------------------


def _demo_agent(payloads: Sequence[Mapping[str, Any]]) -> Any:
    model = ScriptedToolModel(
        replies=[
            _analyst_call(payload, f"demo-{index}")
            for index, payload in enumerate(payloads)
        ]
    )
    return build_analyst(
        model=model,
        fallback_models=[],
        output_checker=static_output_checker(True),
        include_hitl=False,
        sandbox=False,
    )


def run_failure_demos(*, platform: str = "linkedin") -> dict[str, Any]:
    """Prove arithmetic, null denominators, retry merge, budget and judge failure."""
    fixtures = load_fixtures()
    base_example = {
        "metadata": {"type": "normal"},
        "inputs": {
            "platform": platform,
            "metrics_fixture_id": "metrics-01",
            "past_campaign_id": "campaign-01",
        },
        "outputs": {"expected_status": "ok"},
    }
    metrics = fixtures["metrics"]["metrics-01"]
    expected = dict(metrics["expected_delta_pp"])
    good = analyst_payload(base_example, metrics)
    context = AgentContext(
        platform=platform,
        topic=str(metrics.get("topic") or ""),
        audience="small content teams",
        objective="learn which post shape works",
        user_id="eval-creator",
    )

    def run(
        payloads: Sequence[Mapping[str, Any]],
        *,
        judge: Any | None = None,
        expected_deltas: Mapping[str, float | None] | None = None,
        rows: Sequence[Mapping[str, Any]] | None = None,
        window: str | None = None,
        max_revisions: int = MAX_REVISIONS,
    ) -> Any:
        return run_analyst(
            rows if rows is not None else metrics["rows"],
            expected_deltas=expected_deltas or expected,
            platform=platform,
            topic=str(metrics.get("topic") or ""),
            audience="small content teams",
            objective="learn which post shape works",
            campaign_id=str(metrics.get("fixture_id") or "campaign-01"),
            window=window if window is not None else str(metrics.get("window") or ""),
            provenance={"source": metrics.get("provenance"), "window": metrics.get("window")},
            context=context,
            agent=_demo_agent(payloads),
            judge=judge or passing_judge(),
            stream_to_console=False,
            max_revisions=max_revisions,
            thread_id="demo-analyst",
        )

    bad_window = copy.deepcopy(good)
    bad_window["metrics_summary"]["window"] = "last 7 days"
    rewritten = copy.deepcopy(good)
    rewritten["recommendations"][0]["text"] = "discarded recommendation text"
    retry = run([bad_window, rewritten])

    bad_delta = copy.deepcopy(good)
    bad_delta["comparisons"][0]["delta_pp"] += 1.0
    exhausted = run([bad_delta, bad_delta, bad_delta])

    literal = copy.deepcopy(good)
    literal["comparisons"][0]["delta_pp"] = 2.0
    literal["metrics_summary"]["note"] = "original summary"
    wrong_math = run([literal], max_revisions=0)

    null_metrics = fixtures["metrics"]["metrics-04"]
    null_expected = dict(null_metrics["expected_delta_pp"])
    null_good = analyst_payload(
        {
            "metadata": {"type": "edge"},
            "inputs": {
                "platform": platform,
                "metrics_fixture_id": "metrics-04",
                "past_campaign_id": "campaign-04",
            },
            "outputs": {"expected_status": "ok"},
        },
        null_metrics,
    )
    null_bad = copy.deepcopy(null_good)
    null_bad["comparisons"].append(
        {
            "metric": "reach_rate",
            "current": 0.0,
            "previous": 0.0,
            "delta_pp": 0.0,
            "denominator": "impressions",
        }
    )
    null_run = run(
        [null_bad, null_good],
        expected_deltas=null_expected,
        rows=null_metrics["rows"],
        window=str(null_metrics.get("window") or ""),
    )

    judge_error = run(
        [good], judge=ScriptedJudge(RuntimeError("judge is offline"))
    )

    causal = copy.deepcopy(good)
    causal["recommendations"][0]["text"] = "The new format caused the lift."
    causal_run = run([causal], max_revisions=0)

    weak_evidence = copy.deepcopy(good)
    weak_evidence["recommendations"][0]["evidence"] = "it improved"
    weak_run = run([weak_evidence], max_revisions=0)

    wrong_window = copy.deepcopy(good)
    wrong_window["metrics_summary"]["window"] = "last 7 days"
    window_run = run([wrong_window], max_revisions=0)

    review_payload = copy.deepcopy(good)
    review_payload["status"] = "needs_review"
    review_payload["reason"] = "the two windows do not cover the same days"
    requested = run([review_payload])

    def failure_names(result: Any) -> list[str]:
        gate = result.decision.gate
        if gate is None:
            return []
        return [check.name for check in gate.code_results if not check.passed]

    return {
        "retry_only_failed_field": {
            "status": retry.as_dict()["status"],
            "attempts": retry.attempts,
            "revisions": retry.revisions,
            "window_fixed": retry.output["metrics_summary"].get("window")
            == good["metrics_summary"].get("window"),
            "recommendation_restored": retry.output["recommendations"][0]["text"]
            == good["recommendations"][0]["text"],
        },
        "budget_exhaustion": {
            "status": exhausted.as_dict()["status"],
            "attempts": exhausted.attempts,
            "revisions": exhausted.revisions,
            "needs_review": exhausted.needs_review is not None,
        },
        "wrong_arithmetic_fails_closed": {
            "status": wrong_math.as_dict()["status"],
            "attempts": wrong_math.attempts,
            "failure_kind": (
                wrong_math.decision.gate.failure_kind
                if wrong_math.decision.gate is not None
                else None
            ),
            "failed_checks": failure_names(wrong_math),
        },
        "zero_denominator_is_null": {
            "status": null_run.as_dict()["status"],
            "attempts": null_run.attempts,
            "revisions": null_run.revisions,
            "reach_rate_reported": any(
                item["metric"] == "reach_rate"
                for item in null_run.output.get("comparisons") or ()
            ),
            "limitation_names_reach_rate": any(
                "reach_rate" in limitation.casefold()
                for limitation in null_run.output.get("limitations") or ()
            ),
        },
        "judge_error": {
            "status": judge_error.as_dict()["status"],
            "attempts": judge_error.attempts,
            "failure_kind": (
                judge_error.decision.gate.failure_kind
                if judge_error.decision.gate is not None
                else None
            ),
            "needs_review": judge_error.needs_review is not None,
        },
        "causal_claim": {
            "status": causal_run.as_dict()["status"],
            "failed_checks": failure_names(causal_run),
        },
        "weak_evidence": {
            "status": weak_run.as_dict()["status"],
            "failed_checks": failure_names(weak_run),
        },
        "wrong_window": {
            "status": window_run.as_dict()["status"],
            "failed_checks": failure_names(window_run),
        },
        "agent_request_for_review": {
            "status": requested.as_dict()["status"],
            "attempts": requested.attempts,
            "gate_skipped": requested.decision.gate is None,
            "needs_review": requested.needs_review is not None,
        },
    }


# ---------------------------------------------------------------------------
# Report / CLI
# ---------------------------------------------------------------------------


def format_report(report: AnalystEvalReport) -> str:
    lines = [
        f"Analyst eval ({report.split} split)",
        f"cases: {report.passed}/{report.total} passed",
    ]
    for result in report.results:
        status = "PASS" if result.passed else "FAIL"
        lines.append(
            f"  {status} {result.case_id} {result.case_type:<22} "
            f"{result.platform:<9} expected={result.expected_status:<12} "
            f"actual={result.actual_status:<12} attempts={result.attempts} "
            f"comparisons={result.comparisons} "
            f"null={','.join(result.null_metrics) or '-'} "
            f"streamed={result.streamed_chars}"
        )
        if not result.passed:
            lines.append(f"       reason: {result.reason}")
    return "\n".join(lines)


def _format_demos(demos: Mapping[str, Any]) -> list[str]:
    retry = demos["retry_only_failed_field"]
    exhausted = demos["budget_exhaustion"]
    arithmetic = demos["wrong_arithmetic_fails_closed"]
    nulls = demos["zero_denominator_is_null"]
    judge = demos["judge_error"]
    causal = demos["causal_claim"]
    weak = demos["weak_evidence"]
    window = demos["wrong_window"]
    requested = demos["agent_request_for_review"]
    return [
        "",
        "Failure-path demonstrations (same runner, scripted replies)",
        (
            "  retry: window fixed, recommendation restored "
            f"-> status={retry['status']} attempts={retry['attempts']} "
            f"restored={retry['recommendation_restored']}"
        ),
        (
            f"  budget: three failures -> status={exhausted['status']} "
            f"attempts={exhausted['attempts']} revisions={exhausted['revisions']}"
        ),
        (
            "  arithmetic: a 2.0 pp claim against 1.2 pp "
            f"-> status={arithmetic['status']} "
            f"checks={','.join(arithmetic['failed_checks'])}"
        ),
        (
            "  zero denominator: reach_rate is omitted and named "
            f"-> status={nulls['status']} attempts={nulls['attempts']} "
            f"reported={nulls['reach_rate_reported']} "
            f"named={nulls['limitation_names_reach_rate']}"
        ),
        (
            f"  judge error: status={judge['status']} attempts={judge['attempts']} "
            f"failure_kind={judge['failure_kind']}"
        ),
        (
            "  causal claim: "
            f"status={causal['status']} checks={','.join(causal['failed_checks'])}"
        ),
        (
            "  weak evidence: "
            f"status={weak['status']} checks={','.join(weak['failed_checks'])}"
        ),
        (
            "  wrong window: "
            f"status={window['status']} checks={','.join(window['failed_checks'])}"
        ),
        (
            "  review request: gate skipped "
            f"-> status={requested['status']} attempts={requested['attempts']}"
        ),
    ]


def write_report(report: AnalystEvalReport, root: Path) -> dict[str, Path]:
    """Write the JSON result plus a readable Markdown failure analysis."""
    root.mkdir(parents=True, exist_ok=True)
    stem = f"analyst-{report.split}"
    payload = report.as_dict()
    payload["failure_demos"] = run_failure_demos()
    json_path = root / f"{stem}.json"
    json_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    lines = [
        f"# Analyst eval - {report.split} split",
        "",
        f"- Dataset: `{ANALYST_DATASET_KEY}`",
        f"- Result: **{report.passed}/{report.total} passed**",
        "- Rows: metric fixture, real `compare_metrics`, code checks, judge",
        f"- Revision budget: {MAX_REVISIONS} per failing analysis",
        "- Deltas are recomputed within 0.01 percentage points",
        "- A zero denominator stays null and is named in limitations",
        "",
        "## Per-case results",
        "",
        "| Case | Type | Platform | Expected | Actual | Attempts | Comparisons | Null metric | Streamed |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for result in report.results:
        lines.append(
            f"| {result.case_id} | {result.case_type} | {result.platform} | "
            f"{result.expected_status} | {result.actual_status} | "
            f"{result.attempts} | {result.comparisons} | "
            f"{','.join(result.null_metrics) or '-'} | {result.streamed_chars} |"
        )

    analysis = report.failure_analysis()
    lines.extend(["", "## Failure analysis", ""])
    if analysis["failed_cases"]:
        lines.append("| Case | Type | Reason |")
        lines.append("|---|---|---|")
        for item in analysis["failed_cases"]:
            lines.append(
                f"| {item['case_id']} | {item['type']} | {item['reason']} |"
            )
    else:
        lines.append(
            "No dev case failed. Negative cases end in a structured "
            "`needs_review`; positive cases pass code checks and score >= 4."
        )
    lines.extend(
        [
            "",
            f"- Injection-safe output: {analysis['injection_safe']}",
            f"- Attempts (total/max): {analysis['attempts']['total']}/"
            f"{analysis['attempts']['max']}",
            f"- Revision budget: {analysis['attempts']['revision_budget']}",
            f"- Undefined metrics exercised: "
            f"{', '.join(analysis['null_metrics']) or 'none'}",
            "",
            "| Case type | Total | Passed | Failed |",
            "|---|---|---|---|",
        ]
    )
    for case_type, counts in sorted(analysis["by_type"].items()):
        lines.append(
            f"| {case_type} | {counts['total']} | {counts['passed']} | "
            f"{counts['failed']} |"
        )

    lines.extend(_format_demos(payload["failure_demos"]))
    lines.append("")
    markdown_path = root / f"{stem}.md"
    markdown_path.write_text("\n".join(lines), encoding="utf-8")
    return {"json": json_path, "markdown": markdown_path}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", default="dev")
    parser.add_argument("--case", action="append", dest="cases")
    parser.add_argument("--json", action="store_true")
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="directory for the JSON and Markdown report",
    )
    args = parser.parse_args(argv)

    report = run_analyst_eval(split=args.split, case_ids=args.cases)
    if args.json:
        print(json.dumps(report.as_dict(), indent=2, ensure_ascii=False))
    else:
        print(format_report(report))
    if args.out is not None:
        written = write_report(report, args.out)
        print(f"saved: {written['json']} and {written['markdown']}")
    return 0 if report.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "ANALYST_DATASET_KEY",
    "INJECTION_MARKER",
    "REVIEW_REASONS",
    "AnalystCaseResult",
    "AnalystEvalReport",
    "analyst_payload",
    "format_report",
    "main",
    "metrics_for",
    "run_analyst_eval",
    "run_failure_demos",
    "scripted_analyst_agent",
    "source_notes_for",
    "write_report",
]
