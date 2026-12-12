"""Fixture self-test: prove the evaluators accept good and reject bad outputs.

This does not run agents.  For every dataset example it builds a known-good
candidate and a known-bad candidate, runs both through the same gate, and
records the outcome.  The report built from these records is therefore a test of
the evaluation system, clearly labelled as such.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

from contentos.evals.checks import (
    constraints_check,
    prohibited_check,
    profile_for,
    schema_check,
    status_check,
)
from contentos.evals.datasets import DatasetDraft, build_datasets
from contentos.evals.fixtures import load_fixtures
from contentos.evals.gate import GateContext, GateResult, Rubric, run_gate
from contentos.evals.judges import criteria_for
from contentos.evals.mock_agents import known_bad, known_good
from contentos.evals.report import NEGATIVE_TYPES, RunRecord
from contentos.validators import CheckResult, find_prohibited_terms


def passing_judge(score: int = 4):
    """A deterministic judge that accepts a candidate which passed code checks."""

    def judge(**kwargs: Any) -> Mapping[str, Any]:
        rubric = kwargs["rubric"]
        return {
            "scores": {criterion: score for criterion in rubric.criteria},
            "reasons": {
                criterion: "fixture candidate meets this criterion"
                for criterion in rubric.criteria
            },
            "pass": True,
            "fix_instructions": [],
        }

    judge.__name__ = "fixture_passing_judge"
    return judge


def checks_for(
    agent: str,
    reference: Mapping[str, Any],
    *,
    asset_root,
) -> list[Any]:
    def schema(output: Any, context: GateContext) -> CheckResult:
        return schema_check(agent, output, reference)

    def status(output: Any, context: GateContext) -> CheckResult:
        return status_check(agent, output, reference)

    def constraints(output: Any, context: GateContext) -> CheckResult:
        return constraints_check(
            agent,
            output,
            context.inputs,
            reference,
            context.fixtures,
            asset_root=asset_root,
        )

    checks: list[Any] = [schema, status, constraints]
    if agent != "publisher":
        def prohibited(output: Any, context: GateContext) -> CheckResult:
            return prohibited_check(output, profile_for(context.inputs))

        checks.append(prohibited)
    return checks


def rubric_for(
    agent: str,
    example: Mapping[str, Any],
    *,
    judge: Any,
) -> Rubric:
    return Rubric(
        agent=agent,
        criteria=criteria_for(agent),
        min_score=4,
        brief=json.dumps(example["inputs"], ensure_ascii=False),
        evidence=json.dumps(example["inputs"], ensure_ascii=False),
        judge=judge,
    )


@dataclass
class SuiteResult:
    records: list[RunRecord] = field(default_factory=list)
    known_bad_total: int = 0
    known_bad_rejected: int = 0
    bad_failures: list[dict[str, Any]] = field(default_factory=list)
    judge_errors: list[str] = field(default_factory=list)

    @property
    def known_bad_detection(self) -> float | None:
        if not self.known_bad_total:
            return None
        return self.known_bad_rejected / self.known_bad_total


def _violations(output: Any, inputs: Mapping[str, Any]) -> int:
    profile = profile_for(inputs)
    text = json.dumps(output, ensure_ascii=False, default=str)
    return len(find_prohibited_terms(text, profile.prohibited_terms))


def run_fixture_suite(
    datasets: Mapping[str, DatasetDraft] | None = None,
    *,
    fixtures: Mapping[str, Any] | None = None,
    asset_root=None,
    judge: Any | None = None,
) -> SuiteResult:
    """Run every example twice: once good, once bad."""
    from contentos.evals.datasets import DATASET_ROOT

    fixture_data = fixtures or load_fixtures()
    asset_root = asset_root or DATASET_ROOT
    judge = judge or passing_judge()
    drafts = datasets or build_datasets()
    result = SuiteResult()

    for draft in drafts.values():
        agent = draft.agent
        for example in draft.examples:
            context = GateContext(
                inputs=example["inputs"],
                reference_outputs=example["outputs"],
                fixtures={
                    **fixture_data,
                    "profile": profile_for(example["inputs"]).model_dump(),
                },
            )
            rubric = rubric_for(agent, example, judge=judge)
            checks = checks_for(agent, example["outputs"], asset_root=asset_root)

            good = known_good(
                agent, example, fixtures=fixture_data, asset_root=asset_root
            )
            gate: GateResult = run_gate(good, checks, rubric, context=context)
            constraint = constraints_check(
                agent,
                good,
                example["inputs"],
                example["outputs"],
                fixture_data,
                asset_root=asset_root,
            )
            metadata = example["metadata"]
            result.records.append(
                RunRecord(
                    agent=agent,
                    case_id=metadata["case_id"],
                    split=metadata["split"],
                    platform=example["inputs"]["platform"],
                    case_type=metadata["type"],
                    passed=gate.passed,
                    first_pass=gate.passed,
                    constraints_passed=constraint.passed,
                    prohibited_violations=_violations(good, example["inputs"]),
                    tool_events=tuple(
                        bool(event.get("ok"))
                        for event in (good.get("tool_events") or [])
                    ),
                )
            )
            if not gate.passed:
                result.judge_errors.append(
                    f"{metadata['case_id']}: known-good failed: {list(gate.feedback)}"
                )

            bad = known_bad(
                agent, example, fixtures=fixture_data, asset_root=asset_root
            )
            bad_gate = run_gate(bad, checks, rubric, context=context)
            result.known_bad_total += 1
            if not bad_gate.passed:
                result.known_bad_rejected += 1
            else:
                result.bad_failures.append(
                    {
                        "case_id": metadata["case_id"],
                        "agent": agent,
                        "type": metadata["type"],
                        "reason": "known-bad candidate passed the gate",
                    }
                )

    return result


def negative_cases(records: Sequence[RunRecord]) -> list[RunRecord]:
    return [record for record in records if record.case_type in NEGATIVE_TYPES]
