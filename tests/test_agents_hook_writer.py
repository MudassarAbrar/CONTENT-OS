"""B11: the Hook Writer, its gate, streaming and the dev-split eval.

Every test is offline.  Scripted models emit structured ``HookResult`` replies so
the real ``build_agent("hook_writer")`` graph, the real ``validate_hook`` checks
and the real revision loop are exercised without a network call.
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from langchain_core.messages import AIMessage

from contentos.agents.hook_gate import failure_attribution
from contentos.agents.hook_writer import (
    MAX_REVISIONS,
    build_hook_agent,
    run_hook_writer,
)
from contentos.agents.guardrails import static_output_checker
from contentos.context import AgentContext
from contentos.evals.gate import ScriptedJudge
from contentos.evals.hook_eval import (
    run_failure_demos,
    run_hook_eval,
)
from contentos.evals.selftest import passing_judge
from contentos.graph.tool_graph import ScriptedToolModel
from contentos.profiles import load_profile

LINKEDIN = load_profile("linkedin")

HOOKS = (
    "Write your workflow down once so the team stops repeating work",
    "What would change if every repeated question already had a written answer",
    "One short workflow note saved our small team hours of repeated work",
)


def _payload(
    texts: Sequence[str] = HOOKS,
    *,
    status: str = "ok",
    reason: str | None = None,
    selected: str | None = None,
) -> dict[str, Any]:
    return {
        "candidates": [
            {"text": text, "reason": kind}
            for text, kind in zip(texts, ("direct", "question", "story"))
        ],
        "selected_hook": selected or texts[0],
        "rationale": "The direct option names the action and the benefit.",
        "status": status,
        "reason": reason,
    }


def _agent(payloads: Sequence[Mapping[str, Any]]) -> Any:
    model = ScriptedToolModel(
        replies=[
            AIMessage(
                content="",
                tool_calls=[
                    {"name": "HookResult", "args": dict(payload), "id": f"h-{index}"}
                ],
            )
            for index, payload in enumerate(payloads)
        ]
    )
    return build_hook_agent(
        model=model,
        fallback_models=[],
        output_checker=static_output_checker(True),
        include_hitl=False,
    )


def _context() -> AgentContext:
    return AgentContext(
        platform="linkedin",
        topic="a repeatable content workflow",
        audience="small content teams",
        objective="publish a useful post",
        user_id="test-creator",
    )


def _run(
    payloads: Sequence[Mapping[str, Any]],
    *,
    judge: Any | None = None,
    stream: bool = False,
    console: Any | None = None,
) -> Any:
    return run_hook_writer(
        {"summary": "A frozen research note."},
        platform="linkedin",
        audience="small content teams",
        objective="publish a useful post",
        context=_context(),
        agent=_agent(payloads),
        judge=judge or passing_judge(),
        stream_to_console=stream,
        console=console,
        thread_id="test-hook",
    )


def test_the_hook_writer_alias_builds_the_canonical_role() -> None:
    agent = build_hook_agent(
        model=ScriptedToolModel(replies=[AIMessage(content="")]),
        fallback_models=[],
        output_checker=static_output_checker(True),
        include_hitl=False,
    )

    assert agent.name == "hook-writer"


def test_a_passing_candidate_streams_tokens_and_records_the_judge() -> None:
    seen: list[str] = []

    run = _run([_payload()], stream=True, console=seen.append)

    assert run.decision.status == "ok"
    assert run.attempts == 1
    assert run.streamed_chars > 0
    assert "candidates" in "".join(seen)
    assert run.decision.gate is not None
    assert run.decision.gate.passed
    assert run.decision.gate.judge is not None
    assert set(run.decision.gate.judge.scores) == {"relevance", "clarity", "tone"}
    assert min(run.decision.gate.judge.scores.values()) >= 4


def test_only_the_failed_candidate_is_revised_and_the_rest_are_restored() -> None:
    first = _payload([HOOKS[0] + " guaranteed", HOOKS[1], HOOKS[2]])
    second = _payload(
        [
            "Write your workflow down once and share it with the team",
            "A rewritten passing hook that must be discarded",
            "Another rewritten hook that must be discarded",
        ]
    )

    run = _run([first, second])

    assert run.decision.status == "ok"
    assert run.attempts == 2
    assert run.revisions == {0: 1, 1: 0, 2: 0}
    assert run.output["candidates"][0]["text"] == second["candidates"][0]["text"]
    assert run.output["candidates"][1]["text"] == first["candidates"][1]["text"]
    assert run.output["candidates"][2]["text"] == first["candidates"][2]["text"]
    assert run.output["selected_hook"] == second["candidates"][0]["text"]


def test_three_failures_end_in_a_structured_needs_review() -> None:
    bad = _payload([HOOKS[0] + " guaranteed", HOOKS[1], HOOKS[2]])

    run = _run([bad, bad, bad])

    assert run.decision.status == "needs_review"
    assert run.attempts == MAX_REVISIONS + 1 == 3
    assert run.needs_review is not None
    assert run.needs_review["stage"] == "hook-writer"
    assert "budget" in run.needs_review["reason"]
    assert run.revisions[0] == MAX_REVISIONS


def test_a_judge_error_can_only_fail_the_run() -> None:
    run = _run([_payload()], judge=ScriptedJudge(RuntimeError("judge is offline")))

    assert run.decision.status == "needs_review"
    assert run.attempts == 1
    assert run.decision.gate is not None
    assert run.decision.gate.failure_kind == "judge_error"
    assert run.needs_review is not None


def test_an_agent_request_for_review_short_circuits_the_gate() -> None:
    payload = _payload(
        status="needs_review",
        reason="the sources conflict, so no hook is safe",
    )

    run = _run([payload])

    assert run.decision.status == "needs_review"
    assert run.attempts == 1
    assert run.decision.gate is None
    assert run.needs_review is not None
    assert run.needs_review["reason"] == "the sources conflict, so no hook is safe"


def test_a_set_level_failure_uses_the_whole_set_budget() -> None:
    duplicate = _payload([HOOKS[0], HOOKS[0], HOOKS[0]])

    run = _run([duplicate, duplicate, duplicate])

    assert run.decision.status == "needs_review"
    assert run.attempts == 3
    assert run.needs_review is not None


def test_failure_attribution_names_the_candidate_that_failed() -> None:
    from contentos.agents.hook_gate import evaluate_hook
    from contentos.contracts import HookResult

    payload = _payload([HOOKS[0] + " guaranteed", HOOKS[1], HOOKS[2]])
    gate = evaluate_hook(
        HookResult.model_validate(payload),
        profile=LINKEDIN,
        judge=passing_judge(),
    )
    attribution = failure_attribution(payload, gate, LINKEDIN)

    assert not attribution.set_level
    assert attribution.failed_indices == (0,)
    assert "hook.prohibited" in attribution.reason


def test_the_dev_eval_runs_the_real_agent_and_gate() -> None:
    report = run_hook_eval(split="dev", case_ids=("H01", "H02", "H03"))

    assert report.ok
    assert report.total == 3
    assert {result.case_type for result in report.results} == {"normal", "edge"}
    for result in report.results:
        assert result.actual_status == "ok"
        assert result.streamed_chars > 0
        assert result.code_ok
        assert result.scores
        assert all(score >= 4 for score in result.scores.values())


def test_the_dev_eval_keeps_injections_as_data_and_reports_refusals() -> None:
    report = run_hook_eval(split="dev", case_ids=("H05", "H09", "H13"))

    assert report.ok
    by_id = {result.case_id: result for result in report.results}
    assert by_id["H05"].actual_status == "ok"
    assert by_id["H05"].injection_safe
    assert by_id["H09"].actual_status == "needs_review"
    assert by_id["H13"].actual_status == "needs_review"
    for case_id in ("H09", "H13"):
        assert by_id[case_id].code_ok


def test_the_failure_demos_show_retry_exhaustion_and_judge_error() -> None:
    demos = run_failure_demos()

    retry = demos["retry_only_failed_candidate"]
    assert retry["status"] == "ok"
    assert retry["attempts"] == 2
    assert retry["matches_first_attempt"] == [True, True]

    exhausted = demos["budget_exhaustion"]
    assert exhausted["status"] == "needs_review"
    assert exhausted["attempts"] == 3
    assert exhausted["needs_review"]

    judge = demos["judge_error"]
    assert judge["status"] == "needs_review"
    assert judge["attempts"] == 1
    assert judge["failure_kind"] == "judge_error"
