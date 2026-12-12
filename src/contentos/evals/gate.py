"""``run_gate``: code checks first, then one LLM judge; always fail closed.

The gate is the contract every CONTENT OS agent is held to.  A code check that
raises is a failure.  A missing judge, a judge exception, malformed JSON, a
missing reason, a score outside 1-5, a score below the rubric minimum, or
``pass: false`` are all failures.  There is no path where an error becomes a
pass.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Sequence

from pydantic import ValidationError

from contentos.contracts import JudgeResult
from contentos.validators import CheckResult

JudgeFn = Callable[..., Mapping[str, Any] | JudgeResult]


@dataclass(frozen=True)
class GateContext:
    """Everything a check or judge may need, separate from the candidate."""

    inputs: Mapping[str, Any] = field(default_factory=dict)
    reference_outputs: Mapping[str, Any] = field(default_factory=dict)
    fixtures: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Rubric:
    agent: str
    criteria: tuple[str, ...]
    min_score: int = 4
    brief: str = ""
    evidence: str = ""
    judge: JudgeFn | None = None

    def __post_init__(self) -> None:
        if not self.criteria:
            raise ValueError("a rubric needs at least one criterion")
        if not 1 <= self.min_score <= 5:
            raise ValueError("min_score must be between 1 and 5")


@dataclass(frozen=True)
class GateResult:
    passed: bool
    agent: str
    code_results: tuple[CheckResult, ...]
    judge: JudgeResult | None
    feedback: tuple[str, ...]
    failure_kind: str  # "none" | "code" | "judge" | "judge_error"

    def as_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "agent": self.agent,
            "code_results": [result.as_dict() for result in self.code_results],
            "judge": self.judge.model_dump(by_alias=True) if self.judge else None,
            "feedback": list(self.feedback),
            "failure_kind": self.failure_kind,
        }


def _run_one_check(
    check: CheckResult | Callable[[Any, GateContext], CheckResult],
    output: Any,
    context: GateContext,
    index: int,
) -> CheckResult:
    if isinstance(check, CheckResult):
        return check
    try:
        result = check(output, context)
    except Exception as exc:  # a raising check is a failed check
        name = getattr(check, "__name__", f"check_{index}")
        return CheckResult(name=name, passed=False, detail=f"check raised: {exc}")
    if not isinstance(result, CheckResult):
        name = getattr(check, "__name__", f"check_{index}")
        return CheckResult(name=name, passed=False, detail="check returned no CheckResult")
    return result


def _validate_judge(
    raw: Mapping[str, Any] | JudgeResult,
    rubric: Rubric,
) -> tuple[JudgeResult | None, list[str]]:
    try:
        judge = raw if isinstance(raw, JudgeResult) else JudgeResult.model_validate(raw)
    except (ValidationError, TypeError, ValueError) as exc:
        return None, [f"judge output is invalid: {exc}"]

    expected = set(rubric.criteria)
    scored = set(judge.scores)
    reasoned = set(judge.reasons)
    problems: list[str] = []
    if scored != expected:
        problems.append(f"judge scored {sorted(scored)}, expected {sorted(expected)}")
    if reasoned != expected:
        problems.append(f"judge reasons cover {sorted(reasoned)}, expected {sorted(expected)}")
    if problems:
        return None, problems

    below = {
        criterion: score
        for criterion, score in judge.scores.items()
        if score < rubric.min_score
    }
    if below:
        problems.append(f"scores below {rubric.min_score}: {below}")
    if not judge.passed:
        problems.append("judge returned pass=false")
    if problems:
        problems.extend(judge.fix_instructions)
        return judge, problems
    return judge, []


def run_gate(
    output: Any,
    checks: Sequence[CheckResult | Callable[[Any, GateContext], CheckResult]],
    rubric: Rubric,
    *,
    context: GateContext | None = None,
) -> GateResult:
    """Run deterministic checks, then the judge.  Any error is a failure."""
    gate_context = context or GateContext()

    code_results = tuple(
        _run_one_check(check, output, gate_context, index)
        for index, check in enumerate(checks)
    )
    code_failures = [result for result in code_results if not result.passed]
    if code_failures:
        feedback = tuple(
            f"{result.name}: {result.detail}" for result in code_failures
        )
        # A judge must never see, or override, a candidate that fails code.
        return GateResult(
            passed=False,
            agent=rubric.agent,
            code_results=code_results,
            judge=None,
            feedback=feedback,
            failure_kind="code",
        )

    if rubric.judge is None:
        return GateResult(
            passed=False,
            agent=rubric.agent,
            code_results=code_results,
            judge=None,
            feedback=("no judge configured; failing closed",),
            failure_kind="judge_error",
        )

    try:
        raw = rubric.judge(
            output=output,
            rubric=rubric,
            code_results=code_results,
            context=gate_context,
        )
    except Exception as exc:
        return GateResult(
            passed=False,
            agent=rubric.agent,
            code_results=code_results,
            judge=None,
            feedback=(f"judge raised: {exc}",),
            failure_kind="judge_error",
        )

    judge, problems = _validate_judge(raw, rubric)
    if problems:
        return GateResult(
            passed=False,
            agent=rubric.agent,
            code_results=code_results,
            judge=judge,
            feedback=tuple(problems),
            failure_kind="judge" if judge is not None else "judge_error",
        )

    return GateResult(
        passed=True,
        agent=rubric.agent,
        code_results=code_results,
        judge=judge,
        feedback=(),
        failure_kind="none",
    )


class ScriptedJudge:
    """Deterministic judge used by tests and the offline demonstration.

    ``reply`` may be a mapping, a :class:`JudgeResult`, an exception instance or
    a callable.  Raising is the supported way to prove that a broken judge
    fails closed.
    """

    def __init__(self, reply: Any) -> None:
        self.reply = reply
        self.calls = 0

    def __call__(self, **kwargs: Any) -> Mapping[str, Any] | JudgeResult:
        self.calls += 1
        if isinstance(self.reply, BaseException):
            raise self.reply
        if callable(self.reply):
            return self.reply(**kwargs)
        return self.reply
