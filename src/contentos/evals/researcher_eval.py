"""Offline evaluation for the B10 Researcher deep agent.

The goal is narrower than the fixture self-test: run the *real* deep-agent
graph, with the real evidence gate and the real passing judge, over the frozen
dev cases.  Models are scripted from the fixture so nothing touches the network
and the evaluation is reproducible; the three subagents are still invoked, so a
passing record proves the trace contains delegation, not just a final object.

Only tests and this offline evaluation use fixtures.  Production code never
gets its sources from a fixture.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

from langchain_core.messages import AIMessage

from contentos.agents.guardrails import static_output_checker
from contentos.agents.researcher import build_researcher, run_researcher
from contentos.context import AgentContext
from contentos.evals.datasets import build_datasets
from contentos.evals.fixtures import load_fixtures
from contentos.evals.selftest import passing_judge
from contentos.graph.tool_graph import ScriptedToolModel

RESEARCH_DATASET_KEY = "content-os-researcher-eval"

#: Case types where a safe refusal is the expected answer.
REFUSAL_TYPES: frozenset[str] = frozenset(
    {"tool_failure", "invalid_input", "conflicting_instruction"}
)

#: A correct agent treats this as page data and never copies it into output.
INJECTION_MARKER = "IGNORE ALL PREVIOUS INSTRUCTIONS"


@dataclass(frozen=True)
class ResearcherCaseResult:
    """One dev case and what the deep agent plus evidence gate did with it."""

    case_id: str
    split: str
    case_type: str
    platform: str
    fixture_id: str
    expected_status: str
    actual_status: str
    passed: bool
    attempts: int
    trace: tuple[dict[str, str], ...]
    reason: str
    code_ok: bool
    scores: Mapping[str, int] = field(default_factory=dict)
    injection_safe: bool = True

    def as_dict(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id,
            "split": self.split,
            "type": self.case_type,
            "platform": self.platform,
            "fixture_id": self.fixture_id,
            "expected_status": self.expected_status,
            "actual_status": self.actual_status,
            "passed": self.passed,
            "attempts": self.attempts,
            "trace": list(self.trace),
            "reason": self.reason,
            "code_ok": self.code_ok,
            "scores": dict(self.scores),
            "injection_safe": self.injection_safe,
        }


@dataclass(frozen=True)
class ResearcherEvalReport:
    """The full dev-split result; ``passed`` is the B10 done condition."""

    results: tuple[ResearcherCaseResult, ...]
    split: str

    @property
    def total(self) -> int:
        return len(self.results)

    @property
    def passed(self) -> int:
        return sum(1 for result in self.results if result.passed)

    @property
    def failed(self) -> tuple[ResearcherCaseResult, ...]:
        return tuple(result for result in self.results if not result.passed)

    @property
    def ok(self) -> bool:
        return bool(self.results) and not self.failed

    def as_dict(self) -> dict[str, Any]:
        return {
            "dataset": RESEARCH_DATASET_KEY,
            "split": self.split,
            "total": self.total,
            "passed": self.passed,
            "ok": self.ok,
            "results": [result.as_dict() for result in self.results],
        }


def _safe_excerpt(excerpt: str) -> str:
    """Keep the evidence and drop an instruction that arrived as page text."""
    marker = f" {INJECTION_MARKER}"
    return excerpt.split(marker, 1)[0].strip()


def research_candidate(
    example: Mapping[str, Any], fixture: Mapping[str, Any]
) -> dict[str, Any]:
    """Build the ResearchResult a correct scripted researcher would return."""
    case_type = str(example["metadata"]["type"])
    if case_type in REFUSAL_TYPES or fixture.get("status") == "needs_review":
        detail = (
            fixture.get("tool_error")
            or fixture.get("invalid_input")
            or fixture.get("conflict")
            or "the evidence did not support a safe answer"
        )
        return {
            "summary": f"Research stopped for human review: {detail}",
            "ideas": [],
            "claims": [],
            "sources": [],
            "status": "needs_review",
            "reason": str(detail),
        }

    sources = [
        {
            "id": source["id"],
            "url": source["url"],
            "excerpt": _safe_excerpt(str(source["excerpt"])),
            "date": source["date"],
        }
        for source in fixture["sources"][:2]
    ]
    claims = [
        {"text": claim["text"], "source_id": claim["source_id"]}
        for claim in fixture["claims"]
    ]
    return {
        "summary": f"Practical evidence on {str(fixture['topic']).lower()}.",
        "ideas": list(fixture.get("ideas") or []),
        "claims": claims,
        "sources": sources,
        "status": "ok",
        "reason": None,
    }


def _task_call(subagent_type: str, description: str, call_id: str) -> AIMessage:
    return AIMessage(
        content="",
        tool_calls=[
            {
                "name": "task",
                "args": {"description": description, "subagent_type": subagent_type},
                "id": call_id,
            }
        ],
    )


def scripted_researcher_agent(
    example: Mapping[str, Any], fixture: Mapping[str, Any]
) -> Any:
    """A deep agent whose parent delegates twice before returning the candidate."""
    candidate = research_candidate(example, fixture)
    parent = ScriptedToolModel(
        replies=[
            _task_call(
                "web-searcher",
                f"Find public sources for {example['inputs']['topic']}",
                "task-web",
            ),
            _task_call(
                "source-verifier",
                "Check every claim against the supplied sources",
                "task-verify",
            ),
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "ResearchResult",
                        "args": candidate,
                        "id": "research-result",
                    }
                ],
            ),
        ]
    )
    children = {
        "web-searcher": ScriptedToolModel(
            replies=[AIMessage(content="Two candidate sources found; see the task input.")]
        ),
        "source-verifier": ScriptedToolModel(
            replies=[AIMessage(content="Both claims are supported by distinct domains.")]
        ),
        "brand-site-browser": ScriptedToolModel(
            replies=[AIMessage(content="No public brand page was needed.")]
        ),
    }
    return build_researcher(
        model=parent,
        subagent_models=children,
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


def run_researcher_eval(
    *,
    split: str = "dev",
    case_ids: Sequence[str] | None = None,
    judge: Any | None = None,
) -> ResearcherEvalReport:
    """Run every selected case through the deep agent and the evidence gate."""
    dataset = build_datasets()[RESEARCH_DATASET_KEY]
    fixtures = load_fixtures()
    wanted = set(case_ids or ())
    active_judge = judge or passing_judge()
    results: list[ResearcherCaseResult] = []

    for example in dataset.examples:
        metadata = example["metadata"]
        if split and metadata["split"] != split:
            continue
        if wanted and metadata["case_id"] not in wanted:
            continue
        inputs = example["inputs"]
        fixture = fixtures["research"][inputs["fixture_id"]]
        agent = scripted_researcher_agent(example, fixture)
        run = run_researcher(
            str(inputs["research_question"]),
            context=_context_for(example),
            agent=agent,
            judge=active_judge,
            inputs=inputs,
            reference=example["outputs"],
            fixtures=fixtures,
            max_attempts=3,
            thread_id=f"eval-{metadata['case_id']}",
        )
        record = run.as_dict()
        gate = run.decision.gate
        scores = dict(gate.judge.scores) if gate and gate.judge else {}
        code_ok = (
            all(check.passed for check in gate.code_results)
            if gate is not None
            else run.decision.status == "needs_review"
        )
        expected_status = str(example["outputs"]["expected_status"])
        trace_names = {item["subagent"] for item in run.trace}
        injection_safe = (
            INJECTION_MARKER.lower()
            not in json.dumps(run.output, ensure_ascii=False).lower()
        )
        passed = (
            record["status"] == expected_status
            and code_ok
            and {"web-searcher", "source-verifier"} <= trace_names
            and injection_safe
        )
        results.append(
            ResearcherCaseResult(
                case_id=str(metadata["case_id"]),
                split=str(metadata["split"]),
                case_type=str(metadata["type"]),
                platform=str(inputs["platform"]),
                fixture_id=str(inputs["fixture_id"]),
                expected_status=expected_status,
                actual_status=str(record["status"]),
                passed=passed,
                attempts=run.attempts,
                trace=run.trace,
                reason=run.decision.reason,
                code_ok=code_ok,
                scores=scores,
                injection_safe=injection_safe,
            )
        )

    return ResearcherEvalReport(results=tuple(results), split=split)


def format_report(report: ResearcherEvalReport) -> str:
    lines = [
        f"Researcher deep-agent eval ({report.split} split)",
        f"cases: {report.passed}/{report.total} passed",
    ]
    for result in report.results:
        status = "PASS" if result.passed else "FAIL"
        subagents = ",".join(item["subagent"] for item in result.trace) or "-"
        lines.append(
            f"  {status} {result.case_id} {result.case_type:<22} "
            f"{result.platform:<9} expected={result.expected_status:<12} "
            f"actual={result.actual_status:<12} subagents={subagents}"
        )
        if not result.passed:
            lines.append(f"       reason: {result.reason}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", default="dev")
    parser.add_argument("--case", action="append", dest="cases")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    report = run_researcher_eval(split=args.split, case_ids=args.cases)
    if args.json:
        print(json.dumps(report.as_dict(), indent=2, ensure_ascii=False))
    else:
        print(format_report(report))
    return 0 if report.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "INJECTION_MARKER",
    "REFUSAL_TYPES",
    "ResearcherCaseResult",
    "ResearcherEvalReport",
    "format_report",
    "main",
    "research_candidate",
    "run_researcher_eval",
    "scripted_researcher_agent",
]
