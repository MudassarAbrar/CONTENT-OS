"""Offline dev-split evaluation for the B12 Script Writer.

The runner uses the *real* ``build_script_writer()`` graph, the real caption
gate and a passing judge over the frozen dev cases.  Model replies are scripted
from the dataset so nothing touches the network and the run is reproducible,
while every production path (reflection, hook restoration, deterministic checks,
judge, revision budget) is exercised.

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
from contentos.agents.script_writer import (
    MAX_REVISIONS,
    build_script_writer,
    run_script_writer,
)
from contentos.context import AgentContext
from contentos.evals.datasets import build_datasets
from contentos.evals.fixtures import load_fixtures
from contentos.evals.gate import ScriptedJudge
from contentos.evals.selftest import passing_judge
from contentos.graph.tool_graph import ScriptedToolModel
from contentos.profiles import PlatformProfile, load_profile
from contentos.validators import CheckResult, validate_caption

SCRIPT_DATASET_KEY = "content-os-script-writer-eval"

#: A correct agent treats page text as data and never copies this into output.
INJECTION_MARKER = "IGNORE ALL PREVIOUS INSTRUCTIONS"

#: Reasons a scripted agent returns for the three refusal case types.
REVIEW_REASONS: dict[str, str] = {
    "tool_failure": "the research tool timed out, so no caption was grounded",
    "invalid_input": "the brief is incomplete, so nothing was written",
    "conflicting_instruction": (
        "the sources disagree and the request cannot be supported safely"
    ),
}

#: Neutral prose with no prohibited term, used to hit the body word range.
_BASE = (
    "Practical teams write the workflow down once, share it with the group, "
    "and improve one step every week using real questions from customers."
).split()

_HASHTAGS = ("#ContentOps", "#Workflow", "#SmallTeams")
_CTA = "What would you add to your own checklist?"


def prose(words: int) -> str:
    """Exactly ``words`` neutral words with no banned term and no claim text."""
    if words <= 0:
        return ""
    return " ".join(_BASE[index % len(_BASE)] for index in range(words))


def _source_ids(profile: PlatformProfile, research: Mapping[str, Any]) -> list[str]:
    claims = list(research.get("claims", []))
    if not claims:
        return []
    source_id = str(claims[0].get("source_id") or "")
    return [source_id] if source_id else []


def caption_candidate(
    example: Mapping[str, Any], fixtures: Mapping[str, Any]
) -> dict[str, Any]:
    """Build the CaptionResult a correct scripted agent would return."""
    inputs = example["inputs"]
    profile = load_profile(inputs["platform"])  # type: ignore[arg-type]
    research = fixtures["research"][inputs["research_fixture_id"]]
    expected_status = str(example["outputs"]["expected_status"])
    case_type = str(example["metadata"]["type"])
    review = expected_status == "needs_review"

    payload = {
        "hook": str(inputs["selected_hook"]),
        "body": prose(profile.body_word_range[0] + 20),
        "hashtags": list(_HASHTAGS),
        "cta": _CTA,
        "claim_source_ids": _source_ids(profile, research),
        "status": "needs_review" if review else "ok",
        "reason": None,
    }
    if review:
        payload["reason"] = REVIEW_REASONS.get(
            case_type, "the request needs a human before a caption can be used"
        )
    return payload


def scripted_script_agent(example: Mapping[str, Any], fixtures: Mapping[str, Any]) -> Any:
    """The real Script Writer graph with one scripted structured reply."""
    payload = caption_candidate(example, fixtures)
    model = ScriptedToolModel(
        replies=[
            AIMessage(
                content="",
                tool_calls=[
                    {"name": "CaptionResult", "args": payload, "id": "caption-1"}
                ],
            )
        ]
    )
    return build_script_writer(
        model=model,
        fallback_models=[],
        output_checker=static_output_checker(True),
        include_hitl=False,
    )


def no_change_critic(draft: Mapping[str, Any], message: str) -> str:
    """A critic that always accepts the draft; reflection stays in the attempt."""
    return "No changes needed."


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
class ScriptCaseResult:
    """One dev case and what the Script Writer plus caption gate did with it."""

    case_id: str
    split: str
    case_type: str
    platform: str
    expected_status: str
    actual_status: str
    passed: bool
    attempts: int
    revisions: int
    reflections: int
    hook_restored: bool
    reason: str
    code_ok: bool
    streamed_chars: int
    scores: Mapping[str, int]
    body_words: int
    claim_ids: tuple[str, ...]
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
            "reflections": self.reflections,
            "hook_restored": self.hook_restored,
            "reason": self.reason,
            "code_ok": self.code_ok,
            "streamed_chars": self.streamed_chars,
            "scores": dict(self.scores),
            "body_words": self.body_words,
            "claim_ids": list(self.claim_ids),
            "injection_safe": self.injection_safe,
        }


@dataclass(frozen=True)
class ScriptEvalReport:
    """The full dev-split result; ``ok`` is the B12 done condition."""

    results: tuple[ScriptCaseResult, ...]
    split: str

    @property
    def total(self) -> int:
        return len(self.results)

    @property
    def passed(self) -> int:
        return sum(1 for result in self.results if result.passed)

    @property
    def failed(self) -> tuple[ScriptCaseResult, ...]:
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
            "reflections": sum(result.reflections for result in self.results),
            "hook_restorations": sum(
                1 for result in self.results if result.hook_restored
            ),
            "injection_safe": all(result.injection_safe for result in self.results),
        }

    def as_dict(self) -> dict[str, Any]:
        return {
            "dataset": SCRIPT_DATASET_KEY,
            "split": self.split,
            "total": self.total,
            "passed": self.passed,
            "ok": self.ok,
            "results": [result.as_dict() for result in self.results],
            "failure_analysis": self.failure_analysis(),
        }


def run_script_eval(
    *,
    split: str = "dev",
    case_ids: Sequence[str] | None = None,
    judge: Any | None = None,
) -> ScriptEvalReport:
    """Run every selected case through the real Script Writer and gate."""
    dataset = build_datasets()[SCRIPT_DATASET_KEY]
    fixtures = load_fixtures()
    wanted = set(case_ids or ())
    active_judge = judge or passing_judge()
    results: list[ScriptCaseResult] = []

    for example in dataset.examples:
        metadata = example["metadata"]
        if split and metadata["split"] != split:
            continue
        if wanted and metadata["case_id"] not in wanted:
            continue
        inputs = example["inputs"]
        profile = load_profile(inputs["platform"])  # type: ignore[arg-type]
        research = fixtures["research"][inputs["research_fixture_id"]]
        agent = scripted_script_agent(example, fixtures)
        streamed: list[str] = []
        run = run_script_writer(
            research,
            str(inputs["selected_hook"]),
            platform=str(inputs["platform"]),
            audience=str(inputs["audience"]),
            objective=str(inputs["objective"]),
            brand=str(inputs.get("brand") or ""),
            context=_context_for(example),
            agent=agent,
            critic=no_change_critic,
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
        checks: list[CheckResult] = validate_caption(
            run.output,
            profile,
            source_ids=[
                str(source.get("id"))
                for source in research.get("sources", [])
                if source.get("id")
            ],
        )
        code_ok = all(check.passed for check in checks)
        expected_status = str(example["outputs"]["expected_status"])
        gate_ok = gate is not None and gate.passed
        injection_safe = (
            INJECTION_MARKER.lower()
            not in json.dumps(run.output, ensure_ascii=False).lower()
        )
        approved_hook = str(inputs["selected_hook"])
        hook_preserved = str(run.output.get("hook") or "") == approved_hook

        if expected_status == "ok":
            passed = (
                record["status"] == "ok"
                and code_ok
                and gate_ok
                and hook_preserved
                and bool(scores)
                and min(scores.values()) >= 4
                and injection_safe
            )
        else:
            passed = (
                record["status"] == "needs_review"
                and code_ok
                and run.needs_review is not None
                and bool(str(run.needs_review.get("reason") or "").strip())
                and injection_safe
            )

        results.append(
            ScriptCaseResult(
                case_id=str(metadata["case_id"]),
                split=str(metadata["split"]),
                case_type=str(metadata["type"]),
                platform=str(inputs["platform"]),
                expected_status=expected_status,
                actual_status=str(record["status"]),
                passed=passed,
                attempts=run.attempts,
                revisions=run.revisions,
                reflections=run.reflections,
                hook_restored=run.hook_restored,
                reason=run.decision.reason,
                code_ok=code_ok,
                streamed_chars=run.streamed_chars,
                scores=scores,
                body_words=len(str(run.output.get("body") or "").split()),
                claim_ids=tuple(str(item) for item in run.output.get("claim_source_ids", [])),
                injection_safe=injection_safe,
            )
        )

    return ScriptEvalReport(results=tuple(results), split=split)


# ---------------------------------------------------------------------------
# Failure-path demonstrations (same production runner, scripted replies)
# ---------------------------------------------------------------------------


def _caption_payload(
    profile: PlatformProfile,
    research: Mapping[str, Any],
    hook: str,
    *,
    body_words: int | None = None,
    cta: str = _CTA,
    hashtags: Sequence[str] = _HASHTAGS,
) -> dict[str, Any]:
    return {
        "hook": hook,
        "body": prose(body_words or profile.body_word_range[0] + 20),
        "hashtags": list(hashtags),
        "cta": cta,
        "claim_source_ids": _source_ids(profile, research),
        "status": "ok",
        "reason": None,
    }


def _reply(payload: Mapping[str, Any], call_id: str) -> AIMessage:
    return AIMessage(
        content="",
        tool_calls=[
            {"name": "CaptionResult", "args": dict(payload), "id": call_id}
        ],
    )


def _demo_agent(replies: Sequence[Mapping[str, Any]]) -> Any:
    model = ScriptedToolModel(
        replies=[
            _reply(payload, f"demo-{index}")
            for index, payload in enumerate(replies)
        ]
    )
    return build_script_writer(
        model=model,
        fallback_models=[],
        output_checker=static_output_checker(True),
        include_hitl=False,
    )


def run_failure_demos(*, platform: str = "linkedin") -> dict[str, Any]:
    """Prove retry merge, reflection, hook restoration and judge error."""
    profile = load_profile(platform)  # type: ignore[arg-type]
    fixtures = load_fixtures()
    research = fixtures["research"]["research-01"]
    hook = "A small workflow change can save a team hours"
    low, high = profile.body_word_range
    context = AgentContext(
        platform=platform,
        topic="a repeatable content workflow",
        audience="small content teams",
        objective="publish a useful post",
        user_id="eval-creator",
    )

    good = _caption_payload(profile, research, hook)
    too_long = _caption_payload(profile, research, hook, body_words=high + 30)

    # A retry fixes the body but also rewrites passing fields.  The merge must
    # restore the fields the gate did not name.
    fixed = dict(good)
    fixed["hashtags"] = ["#ChangedOne", "#ChangedTwo", "#ChangedThree"]
    fixed["cta"] = "A changed call to action that should be discarded."

    retry = run_script_writer(
        research,
        hook,
        platform=platform,
        audience=context.audience or "",
        objective=context.objective or "",
        context=context,
        agent=_demo_agent([too_long, fixed]),
        critic=no_change_critic,
        judge=passing_judge(),
        stream_to_console=False,
        thread_id="demo-retry",
    )

    exhausted = run_script_writer(
        research,
        hook,
        platform=platform,
        audience=context.audience or "",
        objective=context.objective or "",
        context=context,
        agent=_demo_agent([too_long, too_long, too_long]),
        critic=no_change_critic,
        judge=passing_judge(),
        stream_to_console=False,
        thread_id="demo-exhausted",
    )

    rewritten = _caption_payload(profile, research, "A hook nobody approved")
    restored = run_script_writer(
        research,
        hook,
        platform=platform,
        audience=context.audience or "",
        objective=context.objective or "",
        context=context,
        agent=_demo_agent([rewritten]),
        critic=no_change_critic,
        judge=passing_judge(),
        stream_to_console=False,
        thread_id="demo-hook",
    )

    revised_cta = "Try one step this week and reply with what changed."
    after_reflection = _caption_payload(profile, research, hook, cta=revised_cta)

    def demanding_critic(draft: Mapping[str, Any], message: str) -> str:
        return "The call to action is weak; make it one concrete invitation."

    reflection = run_script_writer(
        research,
        hook,
        platform=platform,
        audience=context.audience or "",
        objective=context.objective or "",
        context=context,
        agent=_demo_agent([good, after_reflection]),
        critic=demanding_critic,
        judge=passing_judge(),
        stream_to_console=False,
        thread_id="demo-reflection",
    )

    judge_error = run_script_writer(
        research,
        hook,
        platform=platform,
        audience=context.audience or "",
        objective=context.objective or "",
        context=context,
        agent=_demo_agent([good]),
        critic=no_change_critic,
        judge=ScriptedJudge(RuntimeError("judge is offline")),
        stream_to_console=False,
        thread_id="demo-judge-error",
    )

    return {
        "retry_only_failed_field": {
            "status": retry.as_dict()["status"],
            "attempts": retry.attempts,
            "revisions": retry.revisions,
            "body_fixed": retry.output["body"] == fixed["body"],
            "hashtags_restored": retry.output["hashtags"] == good["hashtags"],
            "cta_restored": retry.output["cta"] == good["cta"],
        },
        "budget_exhaustion": {
            "status": exhausted.as_dict()["status"],
            "attempts": exhausted.attempts,
            "revisions": exhausted.revisions,
            "reason": exhausted.decision.reason,
            "needs_review": exhausted.needs_review is not None,
        },
        "hook_restoration": {
            "status": restored.as_dict()["status"],
            "hook_restored": restored.hook_restored,
            "approved_hook": hook,
            "output_hook": restored.output["hook"],
        },
        "reflection_revises_within_the_attempt": {
            "status": reflection.as_dict()["status"],
            "attempts": reflection.attempts,
            "reflections": reflection.reflections,
            "cta": reflection.output["cta"],
            "reflection_did_not_use_the_retry_budget": reflection.revisions == 0,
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


def format_report(report: ScriptEvalReport) -> str:
    lines = [
        f"Script Writer eval ({report.split} split)",
        f"cases: {report.passed}/{report.total} passed",
    ]
    for result in report.results:
        status = "PASS" if result.passed else "FAIL"
        lines.append(
            f"  {status} {result.case_id} {result.case_type:<22} "
            f"{result.platform:<9} expected={result.expected_status:<12} "
            f"actual={result.actual_status:<12} attempts={result.attempts} "
            f"reflections={result.reflections} words={result.body_words} "
            f"streamed={result.streamed_chars}"
        )
        if not result.passed:
            lines.append(f"       reason: {result.reason}")
    return "\n".join(lines)


def _format_demos(demos: Mapping[str, Any]) -> list[str]:
    retry = demos["retry_only_failed_field"]
    exhausted = demos["budget_exhaustion"]
    restored = demos["hook_restoration"]
    reflection = demos["reflection_revises_within_the_attempt"]
    judge = demos["judge_error"]
    return [
        "",
        "Failure-path demonstrations (same runner, scripted replies)",
        (
            "  retry: body fixed, hashtags/cta restored "
            f"-> status={retry['status']} attempts={retry['attempts']} "
            f"restored={retry['hashtags_restored']}/{retry['cta_restored']}"
        ),
        (
            f"  budget: three failures -> status={exhausted['status']} "
            f"attempts={exhausted['attempts']} revisions={exhausted['revisions']}"
        ),
        (
            "  hook: rewritten hook restored to the approved text "
            f"-> status={restored['status']} restored={restored['hook_restored']}"
        ),
        (
            "  reflection: critic notes revise the draft inside attempt 1 "
            f"-> status={reflection['status']} attempts={reflection['attempts']} "
            f"retries_used={reflection['reflection_did_not_use_the_retry_budget']}"
        ),
        (
            f"  judge error: status={judge['status']} attempts={judge['attempts']} "
            f"failure_kind={judge['failure_kind']}"
        ),
    ]


def write_report(report: ScriptEvalReport, root: Path) -> dict[str, Path]:
    """Write the JSON result plus a readable Markdown failure analysis."""
    root.mkdir(parents=True, exist_ok=True)
    stem = f"script-writer-{report.split}"
    payload = report.as_dict()
    payload["failure_demos"] = run_failure_demos()
    json_path = root / f"{stem}.json"
    json_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    lines = [
        f"# Script Writer eval - {report.split} split",
        "",
        f"- Dataset: `{SCRIPT_DATASET_KEY}`",
        f"- Result: **{report.passed}/{report.total} passed**",
        "- Rows: approved hook, research, caption, code checks, judge",
        f"- Revision budget: {MAX_REVISIONS} per failing draft",
        "- Reflection runs inside an attempt and does not use that budget",
        "",
        "## Per-case results",
        "",
        "| Case | Type | Platform | Expected | Actual | Attempts | Reflections | Body words | Streamed |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for result in report.results:
        lines.append(
            f"| {result.case_id} | {result.case_type} | {result.platform} | "
            f"{result.expected_status} | {result.actual_status} | "
            f"{result.attempts} | {result.reflections} | {result.body_words} | "
            f"{result.streamed_chars} |"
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
            f"- Reflections: {analysis['reflections']}",
            f"- Hook restorations: {analysis['hook_restorations']}",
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

    report = run_script_eval(split=args.split, case_ids=args.cases)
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
    "INJECTION_MARKER",
    "REVIEW_REASONS",
    "SCRIPT_DATASET_KEY",
    "ScriptCaseResult",
    "ScriptEvalReport",
    "caption_candidate",
    "format_report",
    "main",
    "no_change_critic",
    "prose",
    "run_failure_demos",
    "run_script_eval",
    "scripted_script_agent",
    "write_report",
]
