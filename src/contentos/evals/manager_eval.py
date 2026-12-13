"""Offline dev-split evaluation for the B16 Manager.

The runner is the real ``run_manager``: the real Manager agent graph with a
scripted model, the real routing gate (schema, allowed stages, dependency
order, retry budget, plan completeness) and the real judge.  ``M01``-``M03``
are the B16 done-when cases; the failure demos prove the revision loop, the
exhaustion path and the fail-closed judge path.
"""
from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

from contentos.agents.guardrails import static_output_checker
from contentos.agents.manager import (
    MAX_REVISIONS,
    ManagerRun,
    build_manager,
    run_manager,
)
from contentos.context import AgentContext
from contentos.evals.datasets import build_datasets
from contentos.evals.fixtures import load_fixtures
from contentos.evals.gate import ScriptedJudge
from contentos.evals.selftest import passing_judge
from contentos.graph.routing import routing_snapshot
from contentos.graph.scripted_campaign import _manager_agent
from contentos.settings import PROJECT_ROOT

MANAGER_DATASET_KEY = "content-os-manager-eval"

INJECTION_MARKER = "IGNORE ALL PREVIOUS INSTRUCTIONS"

REVIEW_REASONS: dict[str, str] = {
    "tool_failure": "the evaluator tool timed out, so no plan was routed",
    "invalid_input": "the campaign state is incomplete, so no plan was made",
    "conflicting_instruction": (
        "the loaded feedback conflicts with the dependency order, so the retry "
        "budget is exhausted"
    ),
}

_REPORT_ROOT = PROJECT_ROOT / "data" / "evals"


def state_snapshot_from_fixture(
    fixture: Mapping[str, Any],
) -> dict[str, Any]:
    """Turn one frozen state fixture into the router's snapshot shape."""
    completed = list(fixture.get("completed_stages") or ())
    retry = int(fixture.get("retry_count") or 0)
    stage_status = {name: "ok" for name in completed}
    if retry:
        stage_status["script"] = (
            "needs_review" if retry > 2 else "ok"
        )
    return routing_snapshot(
        {
            "stage_status": stage_status,
            "retry_count": {"script": retry} if retry else {},
            "review_reason": "",
            "recommendations": [],
            "requested_stage": str(fixture.get("requested_stage") or ""),
            "intent": "new_campaign",
            "mode": "new",
        }
    )


def manager_plan_payload(
    snapshot: Mapping[str, Any],
    platform: str,
    *,
    review: bool = False,
    case_type: str = "normal",
) -> dict[str, Any]:
    """The ManagerPlan a correct scripted Manager returns."""
    completed = set(snapshot.get("completed_stages") or ())
    pending = str(snapshot.get("expected_next_stage") or "analytics")
    plan = [
        stage
        for stage in (
            "research",
            "hook",
            "script",
            "design",
            "approval",
            "publish",
            "analytics",
        )
        if stage not in completed
    ]
    return {
        "plan": plan or [pending],
        "next_stage": pending,
        "rationale": (
            "The prior stage passed its gate, so the next dependency is ready."
        ),
        "status": "needs_review" if review else "ok",
        "selected_profile": f"{platform}-v1",
        "applied_recommendations": [],
        "reason": REVIEW_REASONS.get(case_type) if review else None,
    }


def refusal_payload(platform: str, case_type: str) -> dict[str, Any]:
    return manager_plan_payload(
        {"completed_stages": [], "expected_next_stage": "research"},
        platform,
        review=True,
        case_type=case_type,
    )


def scripted_manager_agent(payloads: Sequence[Mapping[str, Any]]) -> Any:
    return _manager_agent(payloads)


@dataclass(frozen=True)
class ManagerCaseResult:
    """One dev case and what the Manager plus routing gate did with it."""

    case_id: str
    split: str
    case_type: str
    platform: str
    state_fixture_id: str
    expected_status: str
    actual_status: str
    passed: bool
    attempts: int
    reason: str
    plan: tuple[str, ...]
    next_stage: str
    applied_recommendations: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id,
            "split": self.split,
            "type": self.case_type,
            "platform": self.platform,
            "state_fixture_id": self.state_fixture_id,
            "expected_status": self.expected_status,
            "actual_status": self.actual_status,
            "passed": self.passed,
            "attempts": self.attempts,
            "reason": self.reason,
            "plan": list(self.plan),
            "next_stage": self.next_stage,
            "applied_recommendations": list(self.applied_recommendations),
        }


@dataclass(frozen=True)
class ManagerEvalReport:
    """The full selected-split result; ``ok`` is the B16 done condition."""

    results: tuple[ManagerCaseResult, ...]
    split: str

    @property
    def total(self) -> int:
        return len(self.results)

    @property
    def passed(self) -> int:
        return sum(1 for result in self.results if result.passed)

    @property
    def failed(self) -> tuple[ManagerCaseResult, ...]:
        return tuple(result for result in self.results if not result.passed)

    @property
    def ok(self) -> bool:
        return bool(self.results) and not self.failed

    def as_dict(self) -> dict[str, Any]:
        return {
            "dataset": MANAGER_DATASET_KEY,
            "split": self.split,
            "total": self.total,
            "passed": self.passed,
            "ok": self.ok,
            "results": [result.as_dict() for result in self.results],
        }


def run_manager_eval(
    *,
    split: str = "dev",
    case_ids: Sequence[str] | None = None,
    judge: Any | None = None,
) -> ManagerEvalReport:
    """Run every selected case through the real Manager and routing gate."""
    dataset = build_datasets()[MANAGER_DATASET_KEY]
    fixtures = load_fixtures()
    wanted = set(case_ids or ())
    active_judge = judge or passing_judge()
    results: list[ManagerCaseResult] = []
    for example in dataset.examples:
        metadata = example["metadata"]
        if split and metadata["split"] != split:
            continue
        if wanted and metadata["case_id"] not in wanted:
            continue
        inputs = example["inputs"]
        platform = str(inputs["platform"])
        state_fixture = fixtures["states"][inputs["state_fixture_id"]]
        snapshot = state_snapshot_from_fixture(state_fixture)
        case_type = str(metadata["type"])
        expected_status = str(example["outputs"]["expected_status"])
        review = expected_status == "needs_review"
        payload = manager_plan_payload(
            snapshot, platform, review=review, case_type=case_type
        )
        agent = scripted_manager_agent([payload])
        run = run_manager(
            snapshot,
            platform=platform,
            topic=str(inputs.get("topic") or ""),
            audience=str(inputs.get("audience") or ""),
            objective=str(inputs.get("objective") or ""),
            brand=str(inputs.get("brand") or ""),
            context=AgentContext(platform=platform, user_id="eval-creator"),
            agent=agent,
            judge=active_judge,
            inputs=inputs,
            reference=example["outputs"],
            fixtures=fixtures,
            thread_id=f"eval-{metadata['case_id']}",
        )
        record = run.as_dict()
        gate_ok = run.decision.gate is not None and run.decision.gate.passed
        if expected_status == "ok":
            passed = (
                record["status"] == "ok"
                and gate_ok
                and run.output.get("next_stage") == snapshot["expected_next_stage"]
            )
        else:
            passed = record["status"] == "needs_review" and run.needs_review is not None
        results.append(
            ManagerCaseResult(
                case_id=str(metadata["case_id"]),
                split=str(metadata["split"]),
                case_type=case_type,
                platform=platform,
                state_fixture_id=str(inputs["state_fixture_id"]),
                expected_status=expected_status,
                actual_status=str(record["status"]),
                passed=passed,
                attempts=run.attempts,
                reason=run.decision.reason,
                plan=tuple(str(item) for item in run.output.get("plan") or ()),
                next_stage=str(run.output.get("next_stage") or ""),
                applied_recommendations=run.applied_recommendations,
            )
        )
    return ManagerEvalReport(results=tuple(results), split=split)


def run_failure_demos(*, platform: str = "linkedin") -> dict[str, Any]:
    """Revision, exhaustion and judge-error paths on the real runner."""
    snapshot = state_snapshot_from_fixture(
        {
            "completed_stages": ["research", "hook", "script"],
            "retry_count": 0,
            "requested_stage": "designer",
        }
    )
    good = manager_plan_payload(snapshot, platform)
    bad = dict(good)
    bad["next_stage"] = "publish"
    context = AgentContext(platform=platform, user_id="eval-creator")
    retry = run_manager(
        snapshot,
        platform=platform,
        context=context,
        agent=scripted_manager_agent([bad, good]),
        judge=passing_judge(),
        thread_id="demo-manager-retry",
    )
    exhausted = run_manager(
        snapshot,
        platform=platform,
        context=context,
        agent=scripted_manager_agent([bad, bad, dict(bad)]),
        judge=passing_judge(),
        thread_id="demo-manager-exhausted",
    )
    judge_error = run_manager(
        snapshot,
        platform=platform,
        context=context,
        agent=scripted_manager_agent([good]),
        judge=ScriptedJudge(RuntimeError("judge is offline")),
        thread_id="demo-manager-judge-error",
    )
    return {
        "revision_fixes_routing": {
            "status": retry.as_dict()["status"],
            "attempts": retry.attempts,
            "next_stage": retry.output.get("next_stage"),
        },
        "budget_exhaustion": {
            "status": exhausted.as_dict()["status"],
            "attempts": exhausted.attempts,
            "needs_review": exhausted.needs_review is not None,
            "reason": exhausted.decision.reason,
        },
        "judge_error": {
            "status": judge_error.as_dict()["status"],
            "failure_kind": (
                judge_error.decision.gate.failure_kind
                if judge_error.decision.gate is not None
                else None
            ),
            "needs_review": judge_error.needs_review is not None,
        },
    }


def format_report(report: ManagerEvalReport) -> str:
    lines = [
        f"Manager eval ({report.split} split)",
        f"cases: {report.passed}/{report.total} passed",
    ]
    for result in report.results:
        status = "PASS" if result.passed else "FAIL"
        lines.append(
            f"  {status} {result.case_id} {result.case_type:<22} "
            f"{result.platform:<9} expected={result.expected_status:<12} "
            f"actual={result.actual_status:<12} attempts={result.attempts} "
            f"next={result.next_stage}"
        )
        if not result.passed:
            lines.append(f"       reason: {result.reason}")
    return "\n".join(lines)


def write_report(report: ManagerEvalReport, root: Path | None = None) -> dict[str, Path]:
    """Write the JSON result and the Markdown analysis under data/evals."""
    target = root or _REPORT_ROOT
    target.mkdir(parents=True, exist_ok=True)
    stem = f"manager-{report.split}"
    payload = report.as_dict()
    payload["failure_demos"] = run_failure_demos()
    json_path = target / f"{stem}.json"
    json_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    lines = [
        f"# Manager eval - {report.split} split",
        "",
        f"- Dataset: `{MANAGER_DATASET_KEY}`",
        f"- Result: **{report.passed}/{report.total} passed**",
        f"- Revision budget: {MAX_REVISIONS}",
        "",
        "| Case | Type | Platform | Expected | Actual | Attempts | Next stage |",
        "|---|---|---|---|---|---|---|",
    ]
    for result in report.results:
        lines.append(
            f"| {result.case_id} | {result.case_type} | {result.platform} | "
            f"{result.expected_status} | {result.actual_status} | "
            f"{result.attempts} | {result.next_stage} |"
        )
    demos = payload["failure_demos"]
    lines.extend(
        [
            "",
            "## Failure-path demos",
            "",
            f"- routing fix after one revision: status="
            f"{demos['revision_fixes_routing']['status']}, attempts="
            f"{demos['revision_fixes_routing']['attempts']}, next="
            f"{demos['revision_fixes_routing']['next_stage']}",
            f"- budget exhaustion: status={demos['budget_exhaustion']['status']}, "
            f"attempts={demos['budget_exhaustion']['attempts']}",
            f"- judge error: status={demos['judge_error']['status']}, "
            f"failure_kind={demos['judge_error']['failure_kind']}",
            "",
        ]
    )
    markdown_path = target / f"{stem}.md"
    markdown_path.write_text("\n".join(lines), encoding="utf-8")
    return {"json": json_path, "markdown": markdown_path}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", default="dev")
    parser.add_argument("--case", action="append", dest="cases")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--out", action="store_true")
    args = parser.parse_args(argv)
    report = run_manager_eval(split=args.split, case_ids=args.cases)
    if args.json:
        print(json.dumps(report.as_dict(), indent=2, ensure_ascii=False))
    else:
        print(format_report(report))
    if args.out:
        written = write_report(report)
        print(f"saved: {written['json']} and {written['markdown']}")
    return 0 if report.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "MANAGER_DATASET_KEY",
    "ManagerCaseResult",
    "ManagerEvalReport",
    "ManagerRun",
    "format_report",
    "main",
    "manager_plan_payload",
    "refusal_payload",
    "run_failure_demos",
    "run_manager_eval",
    "scripted_manager_agent",
    "state_snapshot_from_fixture",
    "write_report",
]
