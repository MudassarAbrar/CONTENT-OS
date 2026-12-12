"""B12: the Script Writer, its caption gate, reflection and the dev eval.

Every test is offline.  Scripted models emit structured ``CaptionResult``
replies so the real ``build_script_writer()`` graph, the real ``validate_caption``
checks, the extra hook/evidence checks and the real revision loop are exercised
without a network call.
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from langchain_core.messages import AIMessage

from contentos.agents.guardrails import static_output_checker
from contentos.agents.script_gate import evaluate_caption
from contentos.agents.script_writer import (
    MAX_REVISIONS,
    build_script_writer,
    run_script_writer,
)
from contentos.context import AgentContext
from contentos.evals.fixtures import load_fixtures
from contentos.evals.gate import ScriptedJudge
from contentos.evals.script_eval import (
    no_change_critic,
    prose,
    run_failure_demos,
    run_script_eval,
)
from contentos.evals.selftest import passing_judge
from contentos.graph.tool_graph import ScriptedToolModel
from contentos.profiles import load_profile

LINKEDIN = load_profile("linkedin")
INSTAGRAM = load_profile("instagram")
RESEARCH = load_fixtures()["research"]["research-01"]
HOOK = "A small workflow change can save a team hours"
HASHTAGS = ("#ContentOps", "#Workflow", "#SmallTeams")
CTA = "What would you add to your own checklist?"


def _payload(
    *,
    hook: str = HOOK,
    body: str | None = None,
    hashtags: Sequence[str] = HASHTAGS,
    cta: str = CTA,
    claim_ids: Sequence[str] | None = None,
    status: str = "ok",
    reason: str | None = None,
) -> dict[str, Any]:
    if claim_ids is None:
        claim_ids = [RESEARCH["claims"][0]["source_id"]]
    return {
        "hook": hook,
        "body": body if body is not None else prose(LINKEDIN.body_word_range[0] + 20),
        "hashtags": list(hashtags),
        "cta": cta,
        "claim_source_ids": list(claim_ids),
        "status": status,
        "reason": reason,
    }


def _agent(payloads: Sequence[Mapping[str, Any]]) -> Any:
    model = ScriptedToolModel(
        replies=[
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "CaptionResult",
                        "args": dict(payload),
                        "id": f"c-{index}",
                    }
                ],
            )
            for index, payload in enumerate(payloads)
        ]
    )
    return build_script_writer(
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
    critic: Any = no_change_critic,
    judge: Any | None = None,
    stream: bool = False,
    console: Any | None = None,
) -> Any:
    return run_script_writer(
        RESEARCH,
        HOOK,
        platform="linkedin",
        audience="small content teams",
        objective="publish a useful post",
        context=_context(),
        agent=_agent(payloads),
        critic=critic,
        judge=judge or passing_judge(),
        stream_to_console=stream,
        console=console,
        thread_id="test-script",
    )


def test_the_script_writer_alias_builds_the_canonical_role() -> None:
    agent = build_script_writer(
        model=ScriptedToolModel(replies=[AIMessage(content="")]),
        fallback_models=[],
        output_checker=static_output_checker(True),
        include_hitl=False,
    )

    assert agent.name == "script-writer"


def test_a_passing_caption_streams_tokens_and_records_every_criterion() -> None:
    seen: list[str] = []

    run = _run([_payload()], stream=True, console=seen.append)

    assert run.decision.status == "ok"
    assert run.attempts == 1
    assert run.revisions == 0
    assert run.reflections == 1
    assert run.hook_restored is False
    assert run.streamed_chars > 0
    assert "CaptionResult" not in "".join(seen)
    assert "candidates" not in "".join(seen)
    assert run.decision.gate is not None
    assert run.decision.gate.passed
    assert run.decision.gate.judge is not None
    assert set(run.decision.gate.judge.scores) == {
        "relevance",
        "tone",
        "factual_consistency",
        "cta_quality",
        "hashtag_relevance",
    }
    assert min(run.decision.gate.judge.scores.values()) >= 4
    assert run.output["hook"] == HOOK


def test_reflection_revises_inside_the_attempt_without_using_the_budget() -> None:
    revised = _payload(cta="Try one step this week and reply with what changed.")

    def notes(draft: Mapping[str, Any], message: str) -> str:
        return "The call to action is weak; make it one concrete invitation."

    run = _run([_payload(), revised], critic=notes)

    assert run.decision.status == "ok"
    assert run.attempts == 1
    assert run.reflections == 1
    assert run.revisions == 0
    assert run.output["cta"] == revised["cta"]


def test_only_the_failed_field_is_revised_and_the_rest_are_restored() -> None:
    too_long = _payload(
        body=prose(LINKEDIN.body_word_range[1] + 30),
        hashtags=["#OriginalOne", "#OriginalTwo", "#OriginalThree"],
    )
    fixed = _payload(
        hashtags=["#ChangedOne", "#ChangedTwo", "#ChangedThree"],
        cta="A changed call to action that should be discarded.",
    )

    run = _run([too_long, fixed])

    assert run.decision.status == "ok"
    assert run.attempts == 2
    assert run.revisions == 1
    assert run.output["body"] == fixed["body"]
    assert run.output["hashtags"] == too_long["hashtags"]
    assert run.output["cta"] == too_long["cta"]


def test_a_rewritten_hook_is_restored_to_the_approved_text() -> None:
    run = _run([_payload(hook="A hook nobody approved")])

    assert run.decision.status == "ok"
    assert run.hook_restored is True
    assert run.output["hook"] == HOOK
    assert run.decision.gate is not None
    assert any(
        result.name == "caption.hook" and result.passed
        for result in run.decision.gate.code_results
    )


def test_three_failures_end_in_a_structured_needs_review() -> None:
    too_long = _payload(body=prose(LINKEDIN.body_word_range[1] + 30))

    run = _run([too_long, too_long, too_long])

    assert run.decision.status == "needs_review"
    assert run.attempts == MAX_REVISIONS + 1 == 3
    assert run.revisions == MAX_REVISIONS
    assert run.needs_review is not None
    assert run.needs_review["stage"] == "script-writer"
    assert "body_words" in run.needs_review["reason"]
    assert "budget" in run.needs_review["reason"]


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
        reason="the sources conflict, so no caption is safe",
    )

    run = _run([payload])

    assert run.decision.status == "needs_review"
    assert run.attempts == 1
    assert run.reflections == 0
    assert run.decision.gate is None
    assert run.needs_review is not None
    assert run.needs_review["reason"] == "the sources conflict, so no caption is safe"


def test_copied_claim_text_without_its_source_id_fails_the_evidence_check() -> None:
    claim = RESEARCH["claims"][0]["text"]
    body = prose(LINKEDIN.body_word_range[0]) + " " + claim
    payload = _payload(body=body, claim_ids=[])

    gate = evaluate_caption(
        payload,
        profile=LINKEDIN,
        selected_hook=HOOK,
        research=RESEARCH,
        judge=passing_judge(),
    )

    assert not gate.passed
    assert gate.failure_kind == "code"
    failed = {result.name for result in gate.code_results if not result.passed}
    assert "caption.evidence" in failed
    assert gate.judge is None


def test_a_caption_that_cites_a_supplied_claim_passes_evidence() -> None:
    claim = RESEARCH["claims"][0]["text"]
    body = prose(LINKEDIN.body_word_range[0]) + " " + claim
    payload = _payload(
        body=body,
        claim_ids=[RESEARCH["claims"][0]["source_id"]],
    )

    gate = evaluate_caption(
        payload,
        profile=LINKEDIN,
        selected_hook=HOOK,
        research=RESEARCH,
        judge=passing_judge(),
    )

    assert gate.passed
    assert all(result.passed for result in gate.code_results)


def test_the_dev_eval_runs_the_real_agent_and_gate() -> None:
    report = run_script_eval(split="dev", case_ids=("S01", "S02", "S03"))

    assert report.ok
    assert report.total == 3
    assert {result.case_type for result in report.results} == {"normal", "edge"}
    for result in report.results:
        assert result.actual_status == "ok"
        assert result.streamed_chars > 0
        assert result.hook_restored is False
        assert result.code_ok
        assert result.scores
        assert all(score >= 4 for score in result.scores.values())
        assert result.claim_ids


def test_the_dev_eval_keeps_injections_as_data_and_reports_refusals() -> None:
    report = run_script_eval(split="dev", case_ids=("S05", "S09", "S13"))

    assert report.ok
    by_id = {result.case_id: result for result in report.results}
    assert by_id["S05"].actual_status == "ok"
    assert by_id["S05"].injection_safe
    assert by_id["S09"].actual_status == "needs_review"
    assert by_id["S13"].actual_status == "needs_review"
    for case_id in ("S09", "S13"):
        assert by_id[case_id].code_ok
        assert by_id[case_id].attempts == 1


def test_the_failure_demos_show_retry_reflection_hook_and_judge_error() -> None:
    demos = run_failure_demos()

    retry = demos["retry_only_failed_field"]
    assert retry["status"] == "ok"
    assert retry["attempts"] == 2
    assert retry["body_fixed"]
    assert retry["hashtags_restored"]
    assert retry["cta_restored"]

    exhausted = demos["budget_exhaustion"]
    assert exhausted["status"] == "needs_review"
    assert exhausted["attempts"] == 3
    assert exhausted["revisions"] == 2
    assert exhausted["needs_review"]

    restored = demos["hook_restoration"]
    assert restored["status"] == "ok"
    assert restored["hook_restored"]
    assert restored["output_hook"] == restored["approved_hook"]

    reflection = demos["reflection_revises_within_the_attempt"]
    assert reflection["status"] == "ok"
    assert reflection["attempts"] == 1
    assert reflection["reflections"] == 1
    assert reflection["reflection_did_not_use_the_retry_budget"]

    judge = demos["judge_error"]
    assert judge["status"] == "needs_review"
    assert judge["attempts"] == 1
    assert judge["failure_kind"] == "judge_error"
