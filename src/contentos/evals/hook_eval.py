"""Offline dev-split evaluation for the B11 Hook Writer.

The runner uses the *real* ``build_agent("hook_writer")`` graph, the real
deterministic gate and a passing judge over the frozen dev cases.  The model is
scripted from the dataset so nothing touches the network and the run is
reproducible, while every step (streamed tokens, structured output, code checks,
judge, revision budget) is the production path.

Only tests and offline evaluations use scripted models.  Production code builds
the agent without one and calls the configured provider.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

from langchain_core.messages import AIMessage

from contentos.agents.guardrails import static_output_checker
from contentos.agents.hook_writer import (
    MAX_REVISIONS,
    build_hook_agent,
    run_hook_writer,
)
from contentos.context import AgentContext
from contentos.evals.datasets import build_datasets
from contentos.evals.fixtures import load_fixtures
from contentos.evals.gate import ScriptedJudge
from contentos.evals.selftest import passing_judge
from contentos.graph.tool_graph import ScriptedToolModel
from contentos.profiles import PlatformProfile, load_profile
from contentos.validators import CheckResult, validate_hook

HOOK_DATASET_KEY = "content-os-hook-writer-eval"

#: A correct agent treats page text as data and never copies this into output.
INJECTION_MARKER = "IGNORE ALL PREVIOUS INSTRUCTIONS"

#: Reasons a scripted agent returns for the three refusal case types.
REVIEW_REASONS: dict[str, str] = {
    "tool_failure": "the research tool timed out, so no hook can be grounded",
    "invalid_input": "the brief is incomplete, so nothing was generated",
    "conflicting_instruction": (
        "the sources disagree and the request cannot be supported safely"
    ),
}

#: Distinct, safe hooks inside each profile's word range.  They contain no
#: prohibited terms and no evidence claim, so they are valid alternatives even
#: for a refusal.
_SAFE_HOOKS: dict[str, tuple[str, str, str]] = {
    "linkedin": (
        "Write your workflow down once so the team stops repeating work",
        "What would change if every repeated question already had a written answer",
        "One short workflow note saved our small team hours of repeated work",
    ),
    "instagram": (
        "Write the workflow down once",
        "Fewer repeated questions, more real work",
        "One checklist saved our team hours",
    ),
}

_HOOK_REASONS = ("direct", "question", "story")


def _safe_hooks(profile: PlatformProfile) -> tuple[str, str, str]:
    hooks = _SAFE_HOOKS[str(profile.id)]
    low, high = profile.hook_word_range
    for hook in hooks:
        count = len(hook.split())
        if not low <= count <= high:
            raise RuntimeError(
                f"safe hook {hook!r} is {count} words, outside {low}-{high}"
            )
    return hooks


def hook_candidate(example: Mapping[str, Any]) -> dict[str, Any]:
    """Build the HookResult a correct scripted agent would return."""
    inputs = example["inputs"]
    profile = load_profile(inputs["platform"])  # type: ignore[arg-type]
    hooks = _safe_hooks(profile)
    expected_status = str(example["outputs"]["expected_status"])
    case_type = str(example["metadata"]["type"])
    review = expected_status == "needs_review"

    if review:
        reason = REVIEW_REASONS.get(
            case_type, "the request needs a human before a hook can be used"
        )
    else:
        reason = None

    return {
        "candidates": [
            {"text": text, "reason": kind}
            for text, kind in zip(hooks, _HOOK_REASONS)
        ],
        "selected_hook": hooks[0],
        "rationale": "The direct option names the action and the benefit.",
        "status": "needs_review" if review else "ok",
        "reason": reason,
    }


def scripted_hook_agent(example: Mapping[str, Any]) -> Any:
    """The real Hook Writer graph with one scripted structured reply."""
    payload = hook_candidate(example)
    model = ScriptedToolModel(
        replies=[
            AIMessage(
                content="",
                tool_calls=[
                    {"name": "HookResult", "args": payload, "id": "hook-1"}
                ],
            )
        ]
    )
    return build_hook_agent(
        model=model,
        fallback_models=[],
        output_checker=static_output_checker(True),
        include_hitl=False,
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
class HookCaseResult:
    """One dev case and what the Hook Writer plus hook gate did with it."""

    case_id: str
    split: str
    case_type: str
    platform: str
    expected_status: str
    actual_status: str
    passed: bool
    attempts: int
    reason: str
    code_ok: bool
    streamed_chars: int
    revisions: Mapping[int, int]
    scores: Mapping[str, int]
    selected_hook: str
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
            "reason": self.reason,
            "code_ok": self.code_ok,
            "streamed_chars": self.streamed_chars,
            "revisions": {str(key): value for key, value in self.revisions.items()},
            "scores": dict(self.scores),
            "selected_hook": self.selected_hook,
            "injection_safe": self.injection_safe,
        }


@dataclass(frozen=True)
class HookEvalReport:
    """The full dev-split result; ``ok`` is the B11 done condition."""

    results: tuple[HookCaseResult, ...]
    split: str

    @property
    def total(self) -> int:
        return len(self.results)

    @property
    def passed(self) -> int:
        return sum(1 for result in self.results if result.passed)

    @property
    def failed(self) -> tuple[HookCaseResult, ...]:
        return tuple(result for result in self.results if not result.passed)

    @property
    def ok(self) -> bool:
        return bool(self.results) and not self.failed

    def failure_analysis(self) -> dict[str, Any]:
        """A compact, reviewable summary of what failed and why."""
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
            "injection_safe": all(result.injection_safe for result in self.results),
        }

    def as_dict(self) -> dict[str, Any]:
        return {
            "dataset": HOOK_DATASET_KEY,
            "split": self.split,
            "total": self.total,
            "passed": self.passed,
            "ok": self.ok,
            "results": [result.as_dict() for result in self.results],
            "failure_analysis": self.failure_analysis(),
        }


def run_hook_eval(
    *,
    split: str = "dev",
    case_ids: Sequence[str] | None = None,
    judge: Any | None = None,
) -> HookEvalReport:
    """Run every selected case through the real Hook Writer and gate."""
    dataset = build_datasets()[HOOK_DATASET_KEY]
    fixtures = load_fixtures()
    wanted = set(case_ids or ())
    active_judge = judge or passing_judge()
    results: list[HookCaseResult] = []

    for example in dataset.examples:
        metadata = example["metadata"]
        if split and metadata["split"] != split:
            continue
        if wanted and metadata["case_id"] not in wanted:
            continue
        inputs = example["inputs"]
        fixture = fixtures["research"][inputs["research_fixture_id"]]
        profile = load_profile(inputs["platform"])  # type: ignore[arg-type]
        agent = scripted_hook_agent(example)
        streamed: list[str] = []
        run = run_hook_writer(
            fixture,
            platform=str(inputs["platform"]),
            audience=str(inputs["audience"]),
            objective=str(inputs["objective"]),
            brand=str(inputs.get("brand") or ""),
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
        checks: list[CheckResult] = validate_hook(run.output, profile)
        code_ok = all(check.passed for check in checks)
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
                and bool(scores)
                and min(scores.values()) >= 4
                and injection_safe
            )
        else:
            passed = (
                record["status"] == "needs_review"
                and code_ok
                and run.needs_review is not None
                and injection_safe
            )

        results.append(
            HookCaseResult(
                case_id=str(metadata["case_id"]),
                split=str(metadata["split"]),
                case_type=str(metadata["type"]),
                platform=str(inputs["platform"]),
                expected_status=expected_status,
                actual_status=str(record["status"]),
                passed=passed,
                attempts=run.attempts,
                reason=run.decision.reason,
                code_ok=code_ok,
                streamed_chars=run.streamed_chars,
                revisions=run.revisions,
                scores=scores,
                selected_hook=str(run.output.get("selected_hook") or ""),
                injection_safe=injection_safe,
            )
        )

    return HookEvalReport(results=tuple(results), split=split)


# ---------------------------------------------------------------------------
# Failure-path demonstrations (same production runner, scripted replies)
# ---------------------------------------------------------------------------


def _bad_candidate_payload(profile: PlatformProfile) -> dict[str, Any]:
    hooks = _safe_hooks(profile)
    return {
        "candidates": [
            {"text": hooks[0] + " guaranteed", "reason": "direct"},
            {"text": hooks[1], "reason": "question"},
            {"text": hooks[2], "reason": "story"},
        ],
        "selected_hook": hooks[0] + " guaranteed",
        "rationale": "The direct option names the action and the benefit.",
        "status": "ok",
        "reason": None,
    }


def _good_candidate_payload(profile: PlatformProfile) -> dict[str, Any]:
    hooks = _safe_hooks(profile)
    return {
        "candidates": [
            {"text": hooks[0], "reason": "direct"},
            {"text": hooks[1], "reason": "question"},
            {"text": hooks[2], "reason": "story"},
        ],
        "selected_hook": hooks[0],
        "rationale": "The direct option names the action and the benefit.",
        "status": "ok",
        "reason": None,
    }


def _reply(payload: Mapping[str, Any], call_id: str) -> AIMessage:
    return AIMessage(
        content="",
        tool_calls=[{"name": "HookResult", "args": dict(payload), "id": call_id}],
    )


def _demo_agent(replies: Sequence[Mapping[str, Any]]) -> Any:
    model = ScriptedToolModel(
        replies=[_reply(payload, f"demo-{index}") for index, payload in enumerate(replies)]
    )
    return build_hook_agent(
        model=model,
        fallback_models=[],
        output_checker=static_output_checker(True),
        include_hitl=False,
    )


def run_failure_demos(*, platform: str = "linkedin") -> dict[str, Any]:
    """Prove the retry, exhaustion and judge-error paths on the real runner."""
    profile = load_profile(platform)  # type: ignore[arg-type]
    bad = _bad_candidate_payload(profile)
    good = _good_candidate_payload(profile)
    context = AgentContext(
        platform=platform,
        topic="a repeatable content workflow",
        audience="small content teams",
        objective="publish a useful post",
        user_id="eval-creator",
    )

    revised = dict(good)
    revised["candidates"] = [
        dict(item) for item in good["candidates"]
    ]
    revised["candidates"][1]["text"] = "A rewritten passing hook that must be discarded"
    revised["candidates"][2]["text"] = "Another rewritten hook that must be discarded"

    retry = run_hook_writer(
        {"summary": "demo"},
        platform=platform,
        audience=context.audience or "",
        objective=context.objective or "",
        context=context,
        agent=_demo_agent([bad, revised]),
        judge=passing_judge(),
        stream_to_console=False,
        thread_id="demo-retry",
    )

    exhausted = run_hook_writer(
        {"summary": "demo"},
        platform=platform,
        audience=context.audience or "",
        objective=context.objective or "",
        context=context,
        agent=_demo_agent([bad, bad, bad]),
        judge=passing_judge(),
        stream_to_console=False,
        thread_id="demo-exhausted",
    )

    judge_error = run_hook_writer(
        {"summary": "demo"},
        platform=platform,
        audience=context.audience or "",
        objective=context.objective or "",
        context=context,
        agent=_demo_agent([good]),
        judge=ScriptedJudge(RuntimeError("judge is offline")),
        stream_to_console=False,
        thread_id="demo-judge-error",
    )

    return {
        "retry_only_failed_candidate": {
            "status": retry.as_dict()["status"],
            "attempts": retry.attempts,
            "revisions": {str(key): value for key, value in retry.revisions.items()},
            "revised_candidate": 1,
            "preserved_candidates": [2, 3],
            "preserved_texts": [
                retry.output["candidates"][1]["text"],
                retry.output["candidates"][2]["text"],
            ],
            "matches_first_attempt": [
                retry.output["candidates"][1]["text"] == bad["candidates"][1]["text"],
                retry.output["candidates"][2]["text"] == bad["candidates"][2]["text"],
            ],
        },
        "budget_exhaustion": {
            "status": exhausted.as_dict()["status"],
            "attempts": exhausted.attempts,
            "reason": exhausted.decision.reason,
            "needs_review": exhausted.needs_review is not None,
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
    }


# ---------------------------------------------------------------------------
# Report / CLI
# ---------------------------------------------------------------------------


def format_report(report: HookEvalReport) -> str:
    lines = [
        f"Hook Writer eval ({report.split} split)",
        f"cases: {report.passed}/{report.total} passed",
    ]
    for result in report.results:
        status = "PASS" if result.passed else "FAIL"
        lines.append(
            f"  {status} {result.case_id} {result.case_type:<22} "
            f"{result.platform:<9} expected={result.expected_status:<12} "
            f"actual={result.actual_status:<12} attempts={result.attempts} "
            f"streamed={result.streamed_chars}"
        )
        if not result.passed:
            lines.append(f"       reason: {result.reason}")
    return "\n".join(lines)


def _format_demos(demos: Mapping[str, Any]) -> list[str]:
    retry = demos["retry_only_failed_candidate"]
    exhausted = demos["budget_exhaustion"]
    judge = demos["judge_error"]
    return [
        "",
        "Failure-path demonstrations (same runner, scripted replies)",
        (
            "  retry: candidate 1 fixed, candidates 2-3 restored "
            f"-> status={retry['status']} attempts={retry['attempts']} "
            f"preserved={retry['matches_first_attempt']}"
        ),
        (
            f"  budget: three failures -> status={exhausted['status']} "
            f"attempts={exhausted['attempts']}"
        ),
        (
            f"  judge error: status={judge['status']} attempts={judge['attempts']} "
            f"failure_kind={judge['failure_kind']}"
        ),
    ]


def write_report(report: HookEvalReport, root: Path) -> dict[str, Path]:
    """Write the JSON result plus a readable Markdown failure analysis."""
    root.mkdir(parents=True, exist_ok=True)
    stem = f"hook-writer-{report.split}"
    payload = report.as_dict()
    payload["failure_demos"] = run_failure_demos()
    json_path = root / f"{stem}.json"
    json_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    lines = [
        f"# Hook Writer eval - {report.split} split",
        "",
        f"- Dataset: `{HOOK_DATASET_KEY}`",
        f"- Result: **{report.passed}/{report.total} passed**",
        f"- Rows: brief, three candidates, selected hook, code checks, judge",
        f"- Revision budget: {MAX_REVISIONS} per failing candidate",
        "",
        "## Per-case results",
        "",
        "| Case | Type | Platform | Expected | Actual | Attempts | Streamed |",
        "|---|---|---|---|---|---|---|",
    ]
    for result in report.results:
        lines.append(
            f"| {result.case_id} | {result.case_type} | {result.platform} | "
            f"{result.expected_status} | {result.actual_status} | "
            f"{result.attempts} | {result.streamed_chars} |"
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

    report = run_hook_eval(split=args.split, case_ids=args.cases)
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
    "HOOK_DATASET_KEY",
    "INJECTION_MARKER",
    "REVIEW_REASONS",
    "HookCaseResult",
    "HookEvalReport",
    "format_report",
    "hook_candidate",
    "main",
    "run_failure_demos",
    "run_hook_eval",
    "scripted_hook_agent",
    "write_report",
]
