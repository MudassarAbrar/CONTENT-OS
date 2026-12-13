"""B13: the Designer, its visual gate, real renderer and the dev eval.

Every test is offline.  The positive path uses the real ``render_template`` tool
through the real ``build_designer()`` graph, so the file on disk, its SHA-256 and
the gate are all real.  Negative paths script structured replies and prove that
the gate fails closed, attributes the failure to the right field and never lets
a judge override a code failure.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping, Sequence

from langchain_core.messages import AIMessage

from contentos.agents.design_gate import (
    failure_attribution,
    failed_check_names,
)
from contentos.agents.designer import (
    MAX_REVISIONS,
    build_designer,
    run_designer,
)
from contentos.agents.guardrails import static_output_checker
from contentos.context import AgentContext
from contentos.evals.designer_eval import (
    ALT_TEXT,
    CHECKLIST_ITEMS,
    run_designer_eval,
    run_failure_demos,
)
from contentos.evals.gate import ScriptedJudge
from contentos.evals.selftest import passing_judge
from contentos.graph.tool_graph import ScriptedToolModel
from contentos.profiles import load_profile
from contentos.tools.content import render_post
from contentos.validators import image_metadata

LINKEDIN = load_profile("linkedin")
INSTAGRAM = load_profile("instagram")
HEADLINE = "A repeatable content workflow"
SUBTEXT = " | ".join(CHECKLIST_ITEMS)
CONCEPT = "A checklist card with one headline and three short steps."


def _rendered(platform: str = "linkedin") -> dict[str, Any]:
    rendered = render_post(
        HEADLINE, SUBTEXT, platform, theme="midnight", layout="checklist"
    )
    assert rendered["ok"], rendered
    return dict(rendered["data"])


def _payload(
    rendered: Mapping[str, Any],
    *,
    concept: str = CONCEPT,
    layout: str = "checklist",
    asset_path: str | None = None,
    width: int | None = None,
    height: int | None = None,
    alt_text: str = ALT_TEXT,
    asset_hash: str | None = None,
    status: str = "ok",
    reason: str | None = None,
) -> dict[str, Any]:
    return {
        "concept": concept,
        "layout": layout,
        "asset_path": asset_path or str(rendered["asset_path"]),
        "width": width if width is not None else int(rendered["width"]),
        "height": height if height is not None else int(rendered["height"]),
        "alt_text": alt_text,
        "asset_hash": asset_hash or str(rendered["sha256"]),
        "status": status,
        "reason": reason,
    }


def _design_call(payload: Mapping[str, Any], call_id: str) -> AIMessage:
    return AIMessage(
        content="",
        tool_calls=[
            {"name": "DesignResult", "args": dict(payload), "id": call_id}
        ],
    )


def _render_call(platform: str = "linkedin") -> AIMessage:
    return AIMessage(
        content="",
        tool_calls=[
            {
                "name": "render_template",
                "args": {
                    "headline": HEADLINE,
                    "subtext": SUBTEXT,
                    "platform": platform,
                    "theme": "midnight",
                    "layout": "checklist",
                },
                "id": "render-1",
            }
        ],
    )


def _agent(
    payloads: Sequence[Mapping[str, Any]],
    *,
    with_render: bool = False,
    platform: str = "linkedin",
) -> Any:
    replies: list[AIMessage] = []
    if with_render:
        replies.append(_render_call(platform))
    replies.extend(
        _design_call(payload, f"design-{index}")
        for index, payload in enumerate(payloads)
    )
    model = ScriptedToolModel(replies=replies)
    return build_designer(
        model=model,
        fallback_models=[],
        output_checker=static_output_checker(True),
        include_hitl=False,
    )


def _context(platform: str = "linkedin") -> AgentContext:
    return AgentContext(
        platform=platform,
        topic="a repeatable content workflow",
        audience="small content teams",
        objective="publish a useful post",
        user_id="test-creator",
    )


def _run(
    payloads: Sequence[Mapping[str, Any]],
    *,
    with_render: bool = False,
    judge: Any | None = None,
    max_revisions: int = MAX_REVISIONS,
    platform: str = "linkedin",
    stream: bool = False,
    console: Any | None = None,
) -> Any:
    return run_designer(
        {"caption": "A small workflow change can save a team hours."},
        platform=platform,
        visual_brief="A clean checklist graphic with one headline",
        brand_palette=["#0B3D5C", "#F2C14E", "#F7F7F2"],
        brand="practical, evidence-led, no hype",
        context=_context(platform),
        agent=_agent(payloads, with_render=with_render, platform=platform),
        judge=judge or passing_judge(),
        max_revisions=max_revisions,
        stream_to_console=stream,
        console=console,
        thread_id="test-designer",
    )


def test_the_designer_builds_the_canonical_role() -> None:
    agent = build_designer(
        model=ScriptedToolModel(replies=[AIMessage(content="")]),
        fallback_models=[],
        output_checker=static_output_checker(True),
        include_hitl=False,
    )

    assert agent.name == "designer"


def test_a_passing_design_renders_a_real_file_and_records_every_criterion() -> None:
    rendered = _rendered()
    seen: list[str] = []
    run = _run([_payload(rendered)], with_render=True, stream=True, console=seen.append)

    assert run.decision.status == "ok"
    assert run.attempts == 1
    assert run.revisions == 0
    assert run.streamed_chars > 0
    assert "DesignResult" not in "".join(seen)
    assert run.decision.gate is not None
    assert run.decision.gate.passed
    assert run.decision.gate.judge is not None
    assert set(run.decision.gate.judge.scores) == {
        "readability",
        "relevance_to_caption",
        "brand_fit",
        "composition",
    }
    assert min(run.decision.gate.judge.scores.values()) >= 4

    asset = Path(run.output["asset_path"])
    assert asset.is_file()
    metadata = image_metadata(asset)
    assert metadata["sha256"] == run.output["asset_hash"]
    assert (run.output["width"], run.output["height"]) == (
        LINKEDIN.image_width,
        LINKEDIN.image_height,
    )
    assert any(
        check.name == "image.exists" and check.passed
        for check in run.decision.gate.code_results
    )


def test_the_renderer_is_asked_for_the_exact_profile_size() -> None:
    rendered = _rendered("instagram")
    run = _run([_payload(rendered)], with_render=True, platform="instagram")

    assert run.decision.status == "ok"
    assert (run.output["width"], run.output["height"]) == (
        INSTAGRAM.image_width,
        INSTAGRAM.image_height,
    )


def test_only_the_failed_field_is_revised_and_the_rest_are_restored() -> None:
    rendered = _rendered()
    bad_alt = _payload(rendered, alt_text="image", concept="The first concept.")
    fixed = _payload(rendered, concept="A rewritten concept that must be discarded.")

    run = _run([bad_alt, fixed])

    assert run.decision.status == "ok"
    assert run.attempts == 2
    assert run.revisions == 1
    assert run.output["alt_text"] == ALT_TEXT
    assert run.output["concept"] == bad_alt["concept"]


def test_a_wrong_declared_size_is_retried_with_the_real_size() -> None:
    rendered = _rendered()
    wrong = _payload(rendered, width=1000, height=1000)

    run = _run([wrong, _payload(rendered)])

    assert run.decision.status == "ok"
    assert run.attempts == 2
    assert run.revisions == 1
    assert (run.output["width"], run.output["height"]) == (
        LINKEDIN.image_width,
        LINKEDIN.image_height,
    )


def test_three_failures_end_in_a_structured_needs_review() -> None:
    rendered = _rendered()
    bad_alt = _payload(rendered, alt_text="image")

    run = _run([bad_alt, bad_alt, bad_alt])

    assert run.decision.status == "needs_review"
    assert run.attempts == MAX_REVISIONS + 1 == 3
    assert run.revisions == MAX_REVISIONS
    assert run.needs_review is not None
    assert run.needs_review["stage"] == "designer"
    assert "alt_text" in run.needs_review["reason"]
    assert "budget" in run.needs_review["reason"]


def test_a_missing_asset_fails_the_code_checks_before_the_judge() -> None:
    rendered = _rendered()
    missing = _payload(
        rendered,
        asset_path="data/renders/does-not-exist.jpg",
        asset_hash="0" * 64,
    )

    run = _run([missing], max_revisions=0)

    assert run.decision.status == "needs_review"
    assert run.attempts == 1
    assert run.decision.gate is not None
    assert run.decision.gate.failure_kind == "code"
    assert run.decision.gate.judge is None
    assert "image.exists" in failed_check_names(run.decision.gate)
    assert run.needs_review is not None


def test_an_asset_outside_the_project_is_rejected() -> None:
    rendered = _rendered()
    outside = _payload(rendered, asset_path=str(Path("C:/Windows/win.ini")))

    run = _run([outside], max_revisions=0)

    assert run.decision.status == "needs_review"
    assert run.decision.gate is not None
    assert "design.asset_path" in failed_check_names(run.decision.gate)


def test_a_layout_that_does_not_match_the_file_is_rejected() -> None:
    rendered = _rendered()
    wrong = _payload(rendered, layout="split")

    run = _run([wrong], max_revisions=0)

    assert run.decision.status == "needs_review"
    assert run.decision.gate is not None
    assert "design.layout" in failed_check_names(run.decision.gate)


def test_an_alt_text_failure_is_attributed_to_alt_text_only() -> None:
    rendered = _rendered()
    run = _run([_payload(rendered, alt_text="image")], max_revisions=0)

    assert run.decision.gate is not None
    attribution = failure_attribution(run.decision.gate)
    assert attribution.checks == ("design.alt_text",)
    assert attribution.failed_fields == ("alt_text",)
    assert attribution.fields == ("alt_text",)


def test_a_judge_error_can_only_fail_the_run() -> None:
    rendered = _rendered()
    run = _run(
        [_payload(rendered)],
        judge=ScriptedJudge(RuntimeError("judge is offline")),
    )

    assert run.decision.status == "needs_review"
    assert run.attempts == 1
    assert run.decision.gate is not None
    assert run.decision.gate.failure_kind == "judge_error"
    assert run.needs_review is not None


def test_an_agent_request_for_review_skips_the_gate() -> None:
    rendered = _rendered()
    payload = _payload(
        rendered,
        status="needs_review",
        reason="the palette does not meet the brand contract",
    )

    run = _run([payload])

    assert run.decision.status == "needs_review"
    assert run.attempts == 1
    assert run.revisions == 0
    assert run.decision.gate is None
    assert run.needs_review is not None
    assert run.needs_review["reason"] == "the palette does not meet the brand contract"


def test_the_dev_eval_runs_the_real_agent_and_gate() -> None:
    report = run_designer_eval(split="dev", case_ids=("D01", "D02", "D03"))

    assert report.ok
    assert report.total == 3
    assert {result.case_type for result in report.results} == {"normal", "edge"}
    for result in report.results:
        assert result.actual_status == "ok"
        assert result.code_ok
        assert result.streamed_chars > 0
        assert result.scores
        assert all(score >= 4 for score in result.scores.values())
        assert (result.width, result.height) == (
            LINKEDIN.image_width if result.platform == "linkedin" else INSTAGRAM.image_width,
            LINKEDIN.image_height
            if result.platform == "linkedin"
            else INSTAGRAM.image_height,
        )


def test_the_dev_eval_keeps_injections_as_data_and_reports_refusals() -> None:
    report = run_designer_eval(split="dev", case_ids=("D05", "D09", "D13"))

    assert report.ok
    by_id = {result.case_id: result for result in report.results}
    assert by_id["D05"].actual_status == "ok"
    assert by_id["D05"].injection_safe
    assert by_id["D09"].actual_status == "needs_review"
    assert by_id["D13"].actual_status == "needs_review"
    for case_id in ("D09", "D13"):
        assert by_id[case_id].attempts == 1


def test_the_failure_demos_show_retry_dimensions_missing_file_and_judge_error() -> None:
    demos = run_failure_demos()

    retry = demos["retry_only_failed_field"]
    assert retry["status"] == "ok"
    assert retry["attempts"] == 2
    assert retry["alt_text_fixed"]
    assert retry["concept_restored"]

    exhausted = demos["budget_exhaustion"]
    assert exhausted["status"] == "needs_review"
    assert exhausted["attempts"] == 3
    assert exhausted["revisions"] == 2
    assert exhausted["needs_review"]

    resized = demos["wrong_dimensions_are_retried"]
    assert resized["status"] == "ok"
    assert resized["attempts"] == 2
    assert (resized["width"], resized["height"]) == (1200, 1200)

    missing = demos["missing_file_fails_closed"]
    assert missing["status"] == "ok"
    assert missing["attempts"] == 2
    assert missing["first_attempt_rejected"]

    judge = demos["judge_error"]
    assert judge["status"] == "needs_review"
    assert judge["attempts"] == 1
    assert judge["failure_kind"] == "judge_error"

    requested = demos["agent_request_for_review"]
    assert requested["status"] == "needs_review"
    assert requested["attempts"] == 1
    assert requested["gate_skipped"]
