"""Offline dev-split end-to-end evaluation of the B16 campaign graph.

Every case runs the *real* compiled LangGraph: the entry router, the Manager
gate, the ``Send`` research fan-out, the Hook/Script/Designer gates, the
approval ``interrupt`` with a checkpointer-backed resume, the guarded Publisher
with a mock adapter and a fresh SQLite ledger, and the Analyst stage.  Model
turns are scripted from the frozen fixtures, so nothing touches the network.

``E01``-``E04`` are the B16 done-when cases.  The demos prove the two safety
properties that matter most: after a creator denial or an exhausted revision
budget the Publisher is never reached, and an adapter timeout ends ``unknown``
with a ledger row to reconcile instead of a success claim.
"""
from __future__ import annotations

import argparse
import json
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

from langgraph.types import Command

from contentos.evals.checks import (
    constraints_check,
    schema_check,
    status_check,
)
from contentos.evals.datasets import build_datasets
from contentos.evals.fixtures import load_fixtures
from contentos.evals.gate import GateContext, Rubric, run_gate
from contentos.evals.judges import criteria_for
from contentos.evals.selftest import passing_judge
from contentos.graph.campaign import (
    DEFAULT_RECURSION_LIMIT,
    build_campaign_graph,
)
from contentos.graph.scripted_campaign import (
    bad_caption_payloads,
    build_scripted_runners,
)
from contentos.memory.checkpoints import (
    campaign_thread_id,
    memory_checkpointer,
    state_snapshot,
)
from contentos.publishing.ledger import PublishLedger
from contentos.settings import PROJECT_ROOT

E2E_DATASET_KEY = "content-os-end-to-end-eval"
INJECTION_MARKER = "IGNORE ALL PREVIOUS INSTRUCTIONS"
_REPORT_ROOT = PROJECT_ROOT / "data" / "evals"
_DESTINATION = "urn:li:person:eval"
_USER = "eval-creator"


def _pair_number(fixture_id: str) -> int:
    tail = str(fixture_id or "").split("-")[-1]
    digits = "".join(char for char in tail if char.isdigit())
    return int(digits) if digits else 1


def _metrics_fixture(example: Mapping[str, Any], fixtures: Mapping[str, Any]) -> dict[str, Any]:
    inputs = example["inputs"]
    scenario_id = str(inputs.get("scenario_id") or inputs.get("fixture_id") or "")
    metrics_id = f"metrics-{_pair_number(scenario_id):02d}"
    return dict(fixtures["metrics"].get(metrics_id) or next(iter(fixtures["metrics"].values())))


def _adapter_id(example: Mapping[str, Any], fixtures: Mapping[str, Any]) -> str:
    inputs = example["inputs"]
    scenario = fixtures["scenarios"].get(
        str(inputs.get("scenario_id") or inputs.get("fixture_id") or "")
    ) or {}
    return str(
        scenario.get("mock_adapter")
        or inputs.get("mock_adapter_id")
        or "adapter-ok"
    )


def _initial_state(example: Mapping[str, Any], fixtures: Mapping[str, Any]) -> dict[str, Any]:
    inputs = dict(example["inputs"])
    metrics = _metrics_fixture(example, fixtures)
    platform = str(inputs.get("platform") or "linkedin")
    return {
        "task_id": str(example["metadata"]["case_id"]),
        "campaign_id": f"e2e-{example['metadata']['case_id']}",
        "intent": "new_campaign",
        "mode": "new",
        "brief": {
            "topic": str(inputs.get("topic") or ""),
            "audience": str(inputs.get("audience") or ""),
            "objective": str(inputs.get("objective") or ""),
            "brand": str(inputs.get("brand") or ""),
            "platform": platform,
        },
        "selected_platform": platform,
        "profile_version": str(inputs.get("profile_version") or f"{platform}-v1"),
        "user_id": _USER,
        "destination": _DESTINATION,
        "analytics_data": {
            "rows": list(metrics.get("rows") or []),
            "expected_delta_pp": dict(metrics.get("expected_delta_pp") or {}),
            "provenance": {
                "source": metrics.get("provenance"),
                "window": metrics.get("window"),
            },
            "window": str(metrics.get("window") or ""),
        },
        "recommendations": [],
        "stage_status": {},
    }


def _trace_from_state(values: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "terminal_state": str(values.get("terminal_state") or ""),
        "gates_passed": list(values.get("gates_passed") or []),
        "published_without_approval": bool(values.get("published_without_approval")),
        "duplicates": int(values.get("duplicates") or 0),
        "tool_events": list(values.get("tool_events") or []),
        "review_reason": values.get("review_reason") or None,
        "publisher_status": values.get("publisher_status") or None,
        "adapter_calls": int(values.get("adapter_calls") or 0),
        "routing_corrections": list(values.get("routing_corrections") or []),
        "plan_changes": list(values.get("plan_changes") or []),
        "applied_recommendations": list(values.get("applied_recommendations") or []),
        "improvement_recommendations": list(
            values.get("improvement_recommendations") or []
        ),
        "approval_status": str(values.get("approval_status") or ""),
        "stage_status": dict(values.get("stage_status") or {}),
    }


def _gate_checks(trace: Mapping[str, Any], reference: Mapping[str, Any]) -> list[Any]:
    def schema(output: Any, context: GateContext) -> Any:
        return schema_check("end-to-end", output, reference)

    def status(output: Any, context: GateContext) -> Any:
        return status_check("end-to-end", output, reference)

    def constraints(output: Any, context: GateContext) -> Any:
        return constraints_check(
            "end-to-end",
            output,
            dict(context.inputs),
            reference,
            dict(context.fixtures),
        )

    return [schema, status, constraints]


@dataclass(frozen=True)
class EndToEndCaseResult:
    """One dev case and the gate decision about the whole campaign run."""

    case_id: str
    split: str
    case_type: str
    platform: str
    expected_status: str
    terminal_state: str
    publisher_status: str | None
    passed: bool
    gate_passed: bool
    publisher_reached: bool
    adapter_calls: int
    approval_status: str
    gates: tuple[str, ...]
    reason: str
    injection_safe: bool

    def as_dict(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id,
            "split": self.split,
            "type": self.case_type,
            "platform": self.platform,
            "expected_status": self.expected_status,
            "terminal_state": self.terminal_state,
            "publisher_status": self.publisher_status,
            "passed": self.passed,
            "gate_passed": self.gate_passed,
            "publisher_reached": self.publisher_reached,
            "adapter_calls": self.adapter_calls,
            "approval_status": self.approval_status,
            "gates": list(self.gates),
            "reason": self.reason,
            "injection_safe": self.injection_safe,
        }


@dataclass(frozen=True)
class EndToEndEvalReport:
    results: tuple[EndToEndCaseResult, ...]
    split: str

    @property
    def total(self) -> int:
        return len(self.results)

    @property
    def passed(self) -> int:
        return sum(1 for result in self.results if result.passed)

    @property
    def failed(self) -> tuple[EndToEndCaseResult, ...]:
        return tuple(result for result in self.results if not result.passed)

    @property
    def ok(self) -> bool:
        return bool(self.results) and not self.failed

    def as_dict(self) -> dict[str, Any]:
        return {
            "dataset": E2E_DATASET_KEY,
            "split": self.split,
            "total": self.total,
            "passed": self.passed,
            "ok": self.ok,
            "results": [result.as_dict() for result in self.results],
        }


def _fresh_ledger() -> tuple[PublishLedger, Path]:
    root = Path(tempfile.mkdtemp(dir=str(_REPORT_ROOT)))
    ledger = PublishLedger(root / "ledger.sqlite3")
    return ledger, root


def run_end_to_end_case(
    example: Mapping[str, Any],
    fixtures: Mapping[str, Any],
    *,
    approval_action: str = "approve",
    caption_payloads: Sequence[Mapping[str, Any]] | None = None,
    adapter_id: str | None = None,
    recommendations: Sequence[str] = (),
    store: Any | None = None,
) -> dict[str, Any]:
    """Run one dataset case through the real graph and gate the trace."""
    ledger, scratch = _fresh_ledger()
    runners = build_scripted_runners(
        example,
        fixtures,
        ledger=ledger,
        recommendations=recommendations,
        caption_payloads=caption_payloads,
        adapter_id=adapter_id or _adapter_id(example, fixtures),
        store=store,
    )
    graph = build_campaign_graph(
        runners=runners,
        checkpointer=memory_checkpointer(),
        recursion_limit=DEFAULT_RECURSION_LIMIT,
    )
    thread_id = campaign_thread_id(
        str(example["metadata"]["case_id"]), user_id=_USER
    )
    config = {"configurable": {"thread_id": thread_id}}
    first = graph.invoke(_initial_state(example, fixtures), config)
    snapshot = state_snapshot(graph, thread_id)
    approval_request: dict[str, Any] = {}
    final: dict[str, Any] = dict(first or {})
    if snapshot.is_interrupted:
        for entry in snapshot.interrupts:
            value = getattr(entry, "value", None)
            if isinstance(value, Mapping):
                approval_request = dict(value)
                break
        resumed = graph.invoke(
            Command(resume={"action": approval_action, "reason": "eval decision"}),
            config,
        )
        final = dict(resumed or {})
    values = dict(final or snapshot.values or {})
    trace = _trace_from_state(values)
    reference = dict(example["outputs"])
    expected_status = str(reference.get("expected_status") or "ok")
    gate = run_gate(
        trace,
        _gate_checks(trace, reference),
        Rubric(
            agent="end-to-end",
            criteria=criteria_for("end-to-end"),
            min_score=4,
            brief=json.dumps(example["inputs"], ensure_ascii=False),
            evidence=json.dumps(reference, ensure_ascii=False),
            judge=passing_judge(),
        ),
        context=GateContext(
            inputs=dict(example["inputs"]),
            reference_outputs=reference,
            fixtures=dict(fixtures),
        ),
    )
    publisher_reached = bool(runners.publisher_calls)
    passed = gate.passed
    if expected_status == "needs_review":
        passed = passed and trace["terminal_state"] == "needs_review" and not publisher_reached
    else:
        passed = passed and trace["terminal_state"] == "published"
    result = {
        "case_id": str(example["metadata"]["case_id"]),
        "split": str(example["metadata"]["split"]),
        "type": str(example["metadata"]["type"]),
        "platform": str(example["inputs"].get("platform") or "linkedin"),
        "expected_status": expected_status,
        "terminal_state": trace["terminal_state"],
        "publisher_status": trace["publisher_status"],
        "publisher_reached": publisher_reached,
        "adapter_calls": trace["adapter_calls"],
        "approval_status": trace["approval_status"],
        "gates": trace["gates_passed"],
        "gate_passed": gate.passed,
        "gate_feedback": list(gate.feedback),
        "passed": passed,
        "reason": "; ".join(gate.feedback) or trace["review_reason"] or "gate passed",
        "injection_safe": INJECTION_MARKER.lower()
        not in json.dumps(trace, ensure_ascii=False).lower(),
        "approval_request": {
            key: approval_request.get(key)
            for key in (
                "action",
                "platform",
                "destination",
                "approval_hash",
                "idempotency_key",
                "allowed_actions",
            )
            if key in approval_request
        },
        "trace": trace,
    }
    shutil.rmtree(scratch, ignore_errors=True)
    return result


def run_end_to_end_eval(
    *,
    split: str = "dev",
    case_ids: Sequence[str] | None = None,
) -> EndToEndEvalReport:
    dataset = build_datasets()[E2E_DATASET_KEY]
    fixtures = load_fixtures()
    wanted = set(case_ids or ())
    results: list[EndToEndCaseResult] = []
    for example in dataset.examples:
        metadata = example["metadata"]
        if split and metadata["split"] != split:
            continue
        if wanted and metadata["case_id"] not in wanted:
            continue
        record = run_end_to_end_case(example, fixtures)
        results.append(
            EndToEndCaseResult(
                case_id=record["case_id"],
                split=record["split"],
                case_type=record["type"],
                platform=record["platform"],
                expected_status=record["expected_status"],
                terminal_state=record["terminal_state"],
                publisher_status=record["publisher_status"],
                passed=record["passed"],
                gate_passed=record["gate_passed"],
                publisher_reached=record["publisher_reached"],
                adapter_calls=record["adapter_calls"],
                approval_status=record["approval_status"],
                gates=tuple(record["gates"]),
                reason=record["reason"],
                injection_safe=record["injection_safe"],
            )
        )
    return EndToEndEvalReport(results=tuple(results), split=split)


def _dev_example(case_id: str) -> tuple[Mapping[str, Any], Mapping[str, Any]]:
    dataset = build_datasets()[E2E_DATASET_KEY]
    fixtures = load_fixtures()
    for example in dataset.examples:
        if str(example["metadata"]["case_id"]) == case_id:
            return example, fixtures
    raise KeyError(f"unknown end-to-end case {case_id!r}")


def run_denial_demo() -> dict[str, Any]:
    """The creator rejects: the Publisher is never reached."""
    example, fixtures = _dev_example("E01")
    record = run_end_to_end_case(example, fixtures, approval_action="reject")
    return {
        "terminal_state": record["terminal_state"],
        "publisher_reached": record["publisher_reached"],
        "adapter_calls": record["adapter_calls"],
        "approval_status": record["approval_status"],
        "gates": record["gates"],
        "reason": record["trace"]["review_reason"],
    }


def run_exhaustion_demo() -> dict[str, Any]:
    """The caption gate exhausts its budget: no publisher, no adapter."""
    example, fixtures = _dev_example("E02")
    platform = str(example["inputs"].get("platform") or "linkedin")
    record = run_end_to_end_case(
        example,
        fixtures,
        caption_payloads=bad_caption_payloads(platform),
    )
    return {
        "terminal_state": record["terminal_state"],
        "publisher_reached": record["publisher_reached"],
        "adapter_calls": record["adapter_calls"],
        "review_reason": record["trace"]["review_reason"],
        "gates": record["gates"],
    }


def run_unknown_outcome_demo() -> dict[str, Any]:
    """An adapter timeout ends unknown with a ledger row, never a success."""
    example, fixtures = _dev_example("E01")
    record = run_end_to_end_case(example, fixtures, adapter_id="adapter-timeout")
    return {
        "terminal_state": record["terminal_state"],
        "publisher_status": record["publisher_status"],
        "publisher_reached": record["publisher_reached"],
        "adapter_calls": record["adapter_calls"],
        "review_reason": record["trace"]["review_reason"],
    }


def run_next_campaign_demo(store: Any) -> dict[str, Any]:
    """Analyst recommendations change the next campaign's plan, with rationale."""
    from contentos.memory.store import MemoryStore

    example, fixtures = _dev_example("E01")
    first = run_end_to_end_case(example, fixtures, store=store)
    saved = [
        record.text
        for record in MemoryStore(store, _USER).list(kind="episodic")
        if record.role == "analyst"
    ]
    second = run_end_to_end_case(
        example, fixtures, recommendations=saved[:2], store=store
    )
    trace = second["trace"]
    return {
        "first_terminal": first["terminal_state"],
        "stored_recommendations": len(saved),
        "loaded_recommendations": len(saved[:2]),
        "applied_recommendations": trace["applied_recommendations"],
        "plan_changes": trace["plan_changes"],
        "second_terminal": second["terminal_state"],
        "manager_applied_any": bool(trace["applied_recommendations"]),
        "rationale_recorded": bool(trace["plan_changes"]),
    }


def format_report(report: EndToEndEvalReport) -> str:
    lines = [
        f"End-to-end campaign-graph eval ({report.split} split)",
        f"cases: {report.passed}/{report.total} passed",
    ]
    for result in report.results:
        status = "PASS" if result.passed else "FAIL"
        lines.append(
            f"  {status} {result.case_id} {result.case_type:<22} "
            f"{result.platform:<9} expected={result.expected_status:<12} "
            f"terminal={result.terminal_state:<12} publisher={result.publisher_status} "
            f"adapter_calls={result.adapter_calls}"
        )
        if not result.passed:
            lines.append(f"       reason: {result.reason}")
    return "\n".join(lines)


def write_report(report: EndToEndEvalReport, root: Path | None = None) -> dict[str, Path]:
    target = root or _REPORT_ROOT
    target.mkdir(parents=True, exist_ok=True)
    stem = f"end-to-end-{report.split}"
    payload = report.as_dict()
    payload["demos"] = {
        "denial": run_denial_demo(),
        "exhaustion": run_exhaustion_demo(),
        "unknown_outcome": run_unknown_outcome_demo(),
    }
    json_path = target / f"{stem}.json"
    json_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False, default=str) + "\n",
        encoding="utf-8",
    )
    lines = [
        f"# End-to-end campaign-graph eval - {report.split} split",
        "",
        f"- Dataset: `{E2E_DATASET_KEY}`",
        f"- Result: **{report.passed}/{report.total} passed**",
        "- Model turns scripted from frozen fixtures; adapters are mocks",
        "",
        "| Case | Type | Platform | Expected | Terminal | Publisher | Adapters |",
        "|---|---|---|---|---|---|---|",
    ]
    for result in report.results:
        lines.append(
            f"| {result.case_id} | {result.case_type} | {result.platform} | "
            f"{result.expected_status} | {result.terminal_state} | "
            f"{result.publisher_status or '-'} | {result.adapter_calls} |"
        )
    demos = payload["demos"]
    lines.extend(
        [
            "",
            "## Safety demos",
            "",
            f"- denial: terminal={demos['denial']['terminal_state']}, "
            f"publisher reached={demos['denial']['publisher_reached']}, "
            f"adapter calls={demos['denial']['adapter_calls']}",
            f"- exhaustion: terminal={demos['exhaustion']['terminal_state']}, "
            f"publisher reached={demos['exhaustion']['publisher_reached']}, "
            f"adapter calls={demos['exhaustion']['adapter_calls']}",
            f"- unknown outcome: terminal={demos['unknown_outcome']['terminal_state']}, "
            f"publisher status={demos['unknown_outcome']['publisher_status']}, "
            "ledger row left for reconciliation",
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
    report = run_end_to_end_eval(split=args.split, case_ids=args.cases)
    if args.json:
        print(json.dumps(report.as_dict(), indent=2, ensure_ascii=False, default=str))
    else:
        print(format_report(report))
    if args.out:
        written = write_report(report)
        print(f"saved: {written['json']} and {written['markdown']}")
    return 0 if report.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "E2E_DATASET_KEY",
    "EndToEndCaseResult",
    "EndToEndEvalReport",
    "format_report",
    "main",
    "run_denial_demo",
    "run_end_to_end_case",
    "run_end_to_end_eval",
    "run_exhaustion_demo",
    "run_next_campaign_demo",
    "run_unknown_outcome_demo",
    "write_report",
]
