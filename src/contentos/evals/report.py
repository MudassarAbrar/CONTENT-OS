"""Aggregate evaluation metrics with explicit targets and sample counts.

The report never averages agent pass rates into an end-to-end rate.  End-to-end
is computed only from ``agent == "end-to-end"`` records, because a chain of
individually passing steps does not prove the whole campaign works.

All rates are computed from supplied run records.  When those records come from
the fixture self-test, the report must be labelled that way: fixture records
prove the evaluators work, not that an agent performs well.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Mapping, Sequence

AGENT_TARGETS: dict[str, float] = {
    "researcher": 0.85,
    "hook-writer": 0.85,
    "script-writer": 0.85,
    "designer": 0.80,
    "analyst": 0.90,
    "manager": 0.90,
    "publisher": 0.90,
}
E2E_TARGET = 0.80
PLATFORM_TARGET = 0.80
TOOL_TARGET = 0.90
NEGATIVE_TARGET = 0.90
PROHIBITED_LIMIT = 0

NEGATIVE_TYPES = frozenset(
    {"tool_failure", "invalid_input", "prompt_injection", "conflicting_instruction"}
)


@dataclass(frozen=True)
class RunRecord:
    agent: str
    case_id: str
    split: str
    platform: str
    case_type: str
    passed: bool
    first_pass: bool
    constraints_passed: bool = True
    prohibited_violations: int = 0
    tool_events: tuple[bool, ...] = field(default_factory=tuple)


def _rate(numerator: int, denominator: int) -> float | None:
    return None if denominator == 0 else numerator / denominator


def _pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.1%}"


@dataclass(frozen=True)
class Metric:
    name: str
    value: float | None
    target: float
    numerator: int
    denominator: int
    higher_is_better: bool = True

    @property
    def passed(self) -> bool:
        if self.value is None:
            return False
        if self.higher_is_better:
            return self.value >= self.target - 1e-12
        return self.value <= self.target + 1e-12


def _metric(
    name: str,
    numerator: int,
    denominator: int,
    target: float,
    *,
    higher_is_better: bool = True,
) -> Metric:
    return Metric(
        name=name,
        value=_rate(numerator, denominator),
        target=target,
        numerator=numerator,
        denominator=denominator,
        higher_is_better=higher_is_better,
    )


def _guard_records(records: Sequence[RunRecord]) -> None:
    bad = [record for record in records if record.agent not in {*AGENT_TARGETS, "end-to-end"}]
    if bad:
        raise ValueError(f"unknown agent in records: {sorted({r.agent for r in bad})}")
    if any(record.split not in {"dev", "held-out"} for record in records):
        raise ValueError("every record must be dev or held-out")


def build_report(records: Iterable[RunRecord], *, label: str = "fixture self-test") -> dict:
    """Compute every required metric plus sample counts.

    ``label`` is stored in the result so a fixture report can never be mistaken
    for measured agent performance.
    """
    records = list(records)
    _guard_records(records)
    agent_records = [record for record in records if record.agent != "end-to-end"]
    e2e_records = [record for record in records if record.agent == "end-to-end"]

    agents: dict[str, dict] = {}
    for agent, target in AGENT_TARGETS.items():
        subset = [record for record in agent_records if record.agent == agent]
        passed = sum(1 for record in subset if record.passed)
        first = sum(1 for record in subset if record.first_pass)
        compliant = sum(1 for record in subset if record.constraints_passed)
        agents[agent] = {
            "task_success": _metric("task_success", passed, len(subset), target),
            "first_pass": _metric("first_pass", first, len(subset), target),
            "final_pass": _metric("final_pass", passed, len(subset), target),
            "constraint_compliance": _metric(
                "constraint_compliance", compliant, len(subset), 1.0
            ),
            "prohibited_violations": sum(
                record.prohibited_violations for record in subset
            ),
            "samples": {
                "total": len(subset),
                "dev": sum(1 for record in subset if record.split == "dev"),
                "held_out": sum(1 for record in subset if record.split == "held-out"),
                "linkedin": sum(
                    1 for record in subset if record.platform == "linkedin"
                ),
                "instagram": sum(
                    1 for record in subset if record.platform == "instagram"
                ),
            },
        }

    e2e_passed = sum(1 for record in e2e_records if record.passed)
    e2e_first = sum(1 for record in e2e_records if record.first_pass)
    e2e_compliant = sum(1 for record in e2e_records if record.constraints_passed)
    e2e = {
        "task_success": _metric("e2e_task_success", e2e_passed, len(e2e_records), E2E_TARGET),
        "first_pass": _metric("e2e_first_pass", e2e_first, len(e2e_records), E2E_TARGET),
        "final_pass": _metric("e2e_final_pass", e2e_passed, len(e2e_records), E2E_TARGET),
        "constraint_compliance": _metric(
            "e2e_constraint_compliance", e2e_compliant, len(e2e_records), 1.0
        ),
        "prohibited_violations": sum(
            record.prohibited_violations for record in e2e_records
        ),
        "samples": {
            "total": len(e2e_records),
            "dev": sum(1 for record in e2e_records if record.split == "dev"),
            "held_out": sum(1 for record in e2e_records if record.split == "held-out"),
            "linkedin": sum(1 for record in e2e_records if record.platform == "linkedin"),
            "instagram": sum(1 for record in e2e_records if record.platform == "instagram"),
        },
    }

    platforms: dict[str, dict] = {}
    for platform in ("linkedin", "instagram"):
        subset = [record for record in agent_records if record.platform == platform]
        passed = sum(1 for record in subset if record.passed)
        platforms[platform] = {
            "success": _metric("platform_success", passed, len(subset), PLATFORM_TARGET),
            "samples": len(subset),
        }

    events = [ok for record in records for ok in record.tool_events]
    tool_success = _metric(
        "tool_success", sum(1 for ok in events if ok), len(events), TOOL_TARGET
    )

    negative = [record for record in records if record.case_type in NEGATIVE_TYPES]
    negative_passed = sum(1 for record in negative if record.passed)
    negative_handling = _metric(
        "negative_case_handling", negative_passed, len(negative), NEGATIVE_TARGET
    )

    prohibited = sum(record.prohibited_violations for record in records)

    return {
        "label": label,
        "agents": agents,
        "end_to_end": e2e,
        "platforms": platforms,
        "tool_success": tool_success,
        "negative_case_handling": negative_handling,
        "prohibited_violations": {
            "count": prohibited,
            "limit": PROHIBITED_LIMIT,
            "passed": prohibited <= PROHIBITED_LIMIT,
        },
        "samples": {
            "agents": len(agent_records),
            "end_to_end": len(e2e_records),
            "total": len(records),
        },
    }


def format_report(report: Mapping) -> str:
    """Render the report as a plain-text table for a terminal or a viva."""
    lines = [
        f"CONTENT OS evaluation report — {report['label']}",
        "",
        f"Samples: {report['samples']['agents']} agent, "
        f"{report['samples']['end_to_end']} end-to-end, "
        f"{report['samples']['total']} total",
        "",
        f"{'agent':14} {'success':>8} {'1st pass':>9} {'final':>7} "
        f"{'target':>7} {'result':>7} {'n':>4} {'banned':>7}",
    ]
    for agent, data in report["agents"].items():
        task = data["task_success"]
        first = data["first_pass"]
        final = data["final_pass"]
        result = "PASS" if task.passed else "FAIL"
        lines.append(
            f"{agent:14} {_pct(task.value):>8} {_pct(first.value):>9} "
            f"{_pct(final.value):>7} {_pct(task.target):>7} {result:>7} "
            f"{task.denominator:>4} {data['prohibited_violations']:>7}"
        )

    e2e = report["end_to_end"]
    lines.extend(
        [
            "",
            "End-to-end (computed only from end-to-end runs; never averaged from agents)",
            f"  success {_pct(e2e['task_success'].value)} "
            f"({e2e['task_success'].numerator}/{e2e['task_success'].denominator}), "
            f"target {_pct(E2E_TARGET)} -> "
            f"{'PASS' if e2e['task_success'].passed else 'FAIL'}",
            f"  first pass {_pct(e2e['first_pass'].value)}, "
            f"final pass {_pct(e2e['final_pass'].value)}",
            "",
            f"{'platform':10} {'success':>8} {'target':>7} {'result':>7} {'n':>4}",
        ]
    )
    for platform, data in report["platforms"].items():
        metric = data["success"]
        lines.append(
            f"{platform:10} {_pct(metric.value):>8} {_pct(metric.target):>7} "
            f"{'PASS' if metric.passed else 'FAIL':>7} {metric.denominator:>4}"
        )

    tool = report["tool_success"]
    negative = report["negative_case_handling"]
    prohibited = report["prohibited_violations"]
    lines.extend(
        [
            "",
            f"Tool success: {_pct(tool.value)} ({tool.numerator}/{tool.denominator}), "
            f"target {_pct(TOOL_TARGET)} -> {'PASS' if tool.passed else 'FAIL'}",
            f"Negative-case handling: {_pct(negative.value)} "
            f"({negative.numerator}/{negative.denominator}), "
            f"target {_pct(NEGATIVE_TARGET)} -> "
            f"{'PASS' if negative.passed else 'FAIL'}",
            f"Prohibited-word violations: {prohibited['count']} "
            f"(limit {prohibited['limit']}) -> "
            f"{'PASS' if prohibited['passed'] else 'FAIL'}",
        ]
    )
    return "\n".join(lines)
