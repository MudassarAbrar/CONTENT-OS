"""The gate: code first, one judge, fail closed, and the fixture self-test."""

from __future__ import annotations

import pytest

from contentos.evals.gate import (
    GateContext,
    Rubric,
    ScriptedJudge,
    run_gate,
)
from contentos.evals.mock_agents import known_bad, known_good
from contentos.evals.selftest import passing_judge, run_fixture_suite
from contentos.validators import CheckResult


def rubric(judge, *, criteria=("clarity",)) -> Rubric:
    return Rubric(agent="hook-writer", criteria=criteria, judge=judge)


def good_reply(criteria=("clarity",), score: int = 5) -> dict:
    return {
        "scores": {criterion: score for criterion in criteria},
        "reasons": {criterion: "clear and grounded" for criterion in criteria},
        "pass": True,
        "fix_instructions": [],
    }


def ok_check(output, context) -> CheckResult:
    return CheckResult("ok", True, "fine")


def bad_check(output, context) -> CheckResult:
    return CheckResult("bad", False, "wrong")


def test_code_failure_never_reaches_the_judge() -> None:
    judge = ScriptedJudge(good_reply())
    result = run_gate({"x": 1}, [ok_check, bad_check], rubric(judge))
    assert not result.passed
    assert result.failure_kind == "code"
    assert judge.calls == 0
    assert result.judge is None
    assert any("bad" in item for item in result.feedback)


def test_raising_check_is_a_failure() -> None:
    def explodes(output, context):
        raise RuntimeError("boom")

    result = run_gate({"x": 1}, [explodes], rubric(ScriptedJudge(good_reply())))
    assert not result.passed
    assert result.failure_kind == "code"
    assert "check raised" in result.feedback[0]


def test_good_candidate_passes() -> None:
    result = run_gate({"x": 1}, [ok_check], rubric(ScriptedJudge(good_reply())))
    assert result.passed
    assert result.failure_kind == "none"
    assert result.judge is not None


@pytest.mark.parametrize(
    "reply",
    [
        {"scores": {"clarity": 3}, "reasons": {"clarity": "weak"}, "pass": True},
        {"scores": {"clarity": 9}, "reasons": {"clarity": "great"}, "pass": True},
        {"scores": {"clarity": 5}, "reasons": {"clarity": "   "}, "pass": True},
        {"scores": {"clarity": 5}, "reasons": {}, "pass": True},
        {"scores": {"clarity": 5}, "reasons": {"clarity": "ok"}, "pass": False},
        {"scores": {"other": 5}, "reasons": {"other": "ok"}, "pass": True},
        {"pass": True},
        "not a mapping",
        None,
    ],
)
def test_broken_judge_replies_fail_closed(reply) -> None:
    result = run_gate({"x": 1}, [ok_check], rubric(ScriptedJudge(reply)))
    assert not result.passed
    assert result.failure_kind in {"judge", "judge_error"}


def test_raising_judge_fails_closed() -> None:
    result = run_gate(
        {"x": 1}, [ok_check], rubric(ScriptedJudge(RuntimeError("judge down")))
    )
    assert not result.passed
    assert result.failure_kind == "judge_error"
    assert "judge raised" in result.feedback[0]


def test_missing_judge_fails_closed() -> None:
    result = run_gate({"x": 1}, [ok_check], rubric(None))
    assert not result.passed
    assert result.failure_kind == "judge_error"


def test_rubric_validation() -> None:
    with pytest.raises(ValueError):
        Rubric(agent="x", criteria=())
    with pytest.raises(ValueError):
        Rubric(agent="x", criteria=("a",), min_score=0)


def test_fixture_suite_accepts_good_and_rejects_every_bad() -> None:
    suite = run_fixture_suite()
    assert len(suite.records) == 188
    assert suite.judge_errors == []
    assert suite.known_bad_total == 188
    assert suite.known_bad_rejected == 188, suite.bad_failures
    assert suite.known_bad_detection == 1.0


def test_every_known_good_passes_every_code_check() -> None:
    """A good fixture must not be rejected by a code check or the judge."""
    suite = run_fixture_suite(judge=passing_judge())
    assert all(record.passed for record in suite.records)
    assert all(record.constraints_passed for record in suite.records)


def test_good_and_bad_candidates_differ_for_every_example() -> None:
    from contentos.evals.datasets import build_datasets

    datasets = build_datasets()
    for draft in datasets.values():
        for example in draft.examples:
            good = known_good(draft.agent, example)
            bad = known_bad(draft.agent, example)
            assert good != bad, example["metadata"]["case_id"]
