"""Offline demonstration of the evaluation gate (no API key, no network).

It takes one frozen dataset example and shows the three required outcomes:

    1. a known-good candidate passes every code check and the judge,
    2. a known-bad candidate is rejected by a code check (the judge never runs),
    3. a broken judge reply fails closed.

Run: python labs/eval_gate_demo.py
"""

from __future__ import annotations

from contentos.evals.checks import profile_for
from contentos.evals.datasets import build_datasets
from contentos.evals.fixtures import load_fixtures
from contentos.evals.gate import GateContext, ScriptedJudge, run_gate
from contentos.evals.mock_agents import known_bad, known_good
from contentos.evals.selftest import checks_for, passing_judge, rubric_for


def show(label: str, result) -> None:
    status = "PASS" if result.passed else "FAIL"
    print(f"\n{label}: {status} (failure_kind={result.failure_kind})")
    for check in result.code_results:
        mark = "ok  " if check.passed else "FAIL"
        print(f"  [{mark}] {check.name:14} {check.detail}")
    if result.judge is not None:
        scores = ", ".join(
            f"{criterion}={score}" for criterion, score in result.judge.scores.items()
        )
        print(f"  judge: pass={result.judge.passed} {scores}")
    for item in result.feedback:
        print(f"  feedback: {item}")


def main() -> int:
    drafts = build_datasets()
    draft = drafts["content-os-hook-writer-eval"]
    example = next(
        item for item in draft.examples if item["metadata"]["case_id"] == "H01"
    )
    fixtures = load_fixtures()
    context = GateContext(
        inputs=example["inputs"],
        reference_outputs=example["outputs"],
        fixtures={
            **fixtures,
            "profile": profile_for(example["inputs"]).model_dump(),
        },
    )
    checks = checks_for("hook-writer", example["outputs"], asset_root=None)

    good = known_good("hook-writer", example, fixtures=fixtures)
    good_result = run_gate(
        good,
        checks,
        rubric_for("hook-writer", example, judge=passing_judge()),
        context=context,
    )
    show("known-good candidate", good_result)

    bad = known_bad("hook-writer", example, fixtures=fixtures)
    bad_judge = ScriptedJudge(
        {"scores": {}, "reasons": {}, "pass": True, "fix_instructions": []}
    )
    bad_result = run_gate(
        bad,
        checks,
        rubric_for("hook-writer", example, judge=bad_judge),
        context=context,
    )
    show("known-bad candidate", bad_result)
    print(f"  judge calls: {bad_judge.calls} (a code-failing candidate never reaches it)")

    broken = ScriptedJudge(RuntimeError("judge returned truncated JSON"))
    broken_result = run_gate(
        good,
        checks,
        rubric_for("hook-writer", example, judge=broken),
        context=context,
    )
    show("good candidate + broken judge", broken_result)

    ok = (
        good_result.passed
        and not bad_result.passed
        and bad_result.failure_kind == "code"
        and not broken_result.passed
        and broken_result.failure_kind == "judge_error"
        and bad_judge.calls == 0
    )
    print("\nRESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
