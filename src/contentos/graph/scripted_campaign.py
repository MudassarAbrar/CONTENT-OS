"""Offline, deterministic stage runners for the campaign graph.

Every runner returns the same run object the production runner returns, so the
graph, the router, the approval interrupt, the guarded publisher and every
gate run exactly as in production.  Only the model turns are scripted from the
frozen fixtures, and the researcher runs its real deep-agent graph with scripted
subagents.  Nothing here touches the network.

The bundle is also the honest boundary for reports: results produced with it
are labelled scripted/model-offline, never presented as live-agent quality.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping, Sequence

from langchain_core.messages import AIMessage

from contentos.agents.analyst import build_analyst, run_analyst
from contentos.agents.designer import build_designer, run_designer
from contentos.agents.hook_writer import build_hook_agent, run_hook_writer
from contentos.agents.manager import ManagerRun, build_manager, run_manager
from contentos.agents.publisher import build_publisher, run_publisher
from contentos.agents.researcher import ResearcherRun, build_researcher, run_researcher
from contentos.agents.research_gate import EvidenceDecision
from contentos.agents.script_writer import build_script_writer, run_script_writer
from contentos.agents.guardrails import static_output_checker
from contentos.context import AgentContext
from contentos.graph.campaign import CampaignRunners
from contentos.profiles import load_profile
from contentos.publishing.ledger import PublishLedger

ManagerPlanPayload = dict[str, Any]


def _manager_payload(
    snapshot: Mapping[str, Any],
    recommendations: Sequence[str],
    *,
    platform: str = "linkedin",
) -> dict[str, Any]:
    """A ManagerPlan a correct scripted Manager returns for this snapshot."""
    completed = list(snapshot.get("completed_stages") or ())
    pending = str(snapshot.get("expected_next_stage") or "finalize")
    plan = [
        stage
        for stage in (
            "research",
            "hook",
            "script",
            "design",
            "approval",
            "publish",
            "analytics",
        )
        if stage not in completed
    ]
    applied = [item for item in recommendations[:2] if item]
    rationale = (
        "The prior stage passed its gate, so the next dependency is ready."
        if not applied
        else "Loaded analyst recommendations changed the plan for this campaign."
    )
    return {
        "plan": plan or [pending],
        "next_stage": pending if pending != "finalize" else "analytics",
        "rationale": rationale,
        "status": "ok",
        "selected_profile": f"{platform}-v1",
        "applied_recommendations": applied,
        "reason": None,
    }


def _pair_number(fixture_id: str) -> int:
    tail = str(fixture_id or "").split("-")[-1]
    digits = "".join(char for char in tail if char.isdigit())
    return int(digits) if digits else 1


def _manager_agent(payloads: Sequence[Mapping[str, Any]]) -> Any:
    from contentos.graph.tool_graph import ScriptedToolModel

    model = ScriptedToolModel(
        replies=[
            AIMessage(
                content="",
                tool_calls=[
                    {"name": "ManagerPlan", "args": dict(item), "id": f"plan-{index}"}
                ],
            )
            for index, item in enumerate(payloads)
        ]
    )
    return build_manager(
        model=model,
        fallback_models=[],
        output_checker=static_output_checker(True),
        include_hitl=False,
    )


def _research_runner(example: Mapping[str, Any], fixtures: Mapping[str, Any]):
    from contentos.evals.researcher_eval import (
        research_candidate,
        scripted_researcher_agent,
    )

    inputs = dict(example["inputs"])
    scenario_id = str(
        inputs.get("fixture_id") or inputs.get("scenario_id") or inputs.get("research_fixture_id") or ""
    )
    fixture = fixtures["research"].get(
        str(inputs.get("research_fixture_id") or "")
    ) or fixtures["research"].get(f"research-{_pair_number(scenario_id):02d}") or {}

    def runner(question: str, **kwargs: Any) -> ResearcherRun:
        context: AgentContext = kwargs.get("context") or AgentContext()
        case_type = str(example["metadata"]["type"])
        candidate = research_candidate(example, fixture or {})
        if str(candidate.get("status")) != "ok":
            decision = EvidenceDecision(
                status="needs_review",
                reason=str(candidate.get("reason") or "research could not be grounded"),
            )
            return ResearcherRun(
                output=dict(candidate),
                decision=decision,
                attempts=1,
                trace=(),
                needs_review={
                    "status": "needs_review",
                    "reason": decision.reason,
                    "stage": "researcher",
                    "safe_actions": ["stopped before publishing"],
                },
            )
        agent = scripted_researcher_agent(example, fixture or {})
        return run_researcher(
            question,
            context=context,
            agent=agent,
            judge=_passing_judge(),
            inputs=inputs,
            reference=example["outputs"],
            fixtures=fixtures,
            thread_id=str(kwargs.get("thread_id") or "scripted-research"),
        )

    return runner


def _hook_runner(example: Mapping[str, Any], fixtures: Mapping[str, Any]):
    from contentos.evals.hook_eval import hook_candidate, scripted_hook_agent

    inputs = dict(example["inputs"])
    hook_example = {
        "inputs": dict(inputs),
        "outputs": dict(example["outputs"]),
        "metadata": dict(example["metadata"]),
    }
    hook_example["inputs"]["platform"] = str(inputs.get("platform") or "linkedin")
    expected = str(example["outputs"].get("expected_status") or "ok")
    hook_example["outputs"]["expected_status"] = (
        "needs_review"
        if str(example["metadata"]["type"])
        in {"tool_failure", "invalid_input", "conflicting_instruction"}
        else expected
    )

    def runner(research: Any, **kwargs: Any) -> Any:
        agent = scripted_hook_agent(hook_example)
        return run_hook_writer(
            research,
            platform=str(hook_example["inputs"]["platform"]),
            audience=str(hook_example["inputs"].get("audience") or ""),
            objective=str(hook_example["inputs"].get("objective") or ""),
            brand=str(hook_example["inputs"].get("brand") or ""),
            context=kwargs.get("context") or AgentContext(
                platform=str(hook_example["inputs"]["platform"])
            ),
            agent=agent,
            judge=_passing_judge(),
            stream_to_console=False,
            thread_id=str(kwargs.get("thread_id") or "scripted-hook"),
        )

    return runner


def _script_runner(
    example: Mapping[str, Any],
    fixtures: Mapping[str, Any],
    *,
    caption_payloads: Sequence[Mapping[str, Any]] | None = None,
):
    from contentos.evals.script_eval import (
        caption_candidate,
        no_change_critic,
        scripted_script_agent,
    )

    inputs = dict(example["inputs"])
    scenario_id = str(inputs.get("scenario_id") or inputs.get("fixture_id") or "")
    research_id = (
        str(inputs.get("research_fixture_id") or "")
        or f"research-{_pair_number(scenario_id):02d}"
    )
    research = fixtures["research"].get(research_id) or {}
    profile = load_profile(str(inputs.get("platform") or "linkedin"))
    selected_hook = "Write the workflow down once so the team stops repeating work"
    script_example = {
        "inputs": {**inputs, "selected_hook": selected_hook, "research_fixture_id": research_id},
        "outputs": dict(example["outputs"]),
        "metadata": dict(example["metadata"]),
    }
    negative = str(example["metadata"]["type"]) in {
        "tool_failure",
        "invalid_input",
        "conflicting_instruction",
    }

    def runner(research: Any, selected_hook_arg: str, **kwargs: Any) -> Any:
        payloads = list(caption_payloads or ())
        if not payloads:
            candidate = caption_candidate(script_example, fixtures)
            if negative:
                candidate["status"] = "needs_review"
                candidate["reason"] = (
                    "the research tool timed out, so no caption was grounded"
                )
            payloads = [candidate]
        agent = scripted_script_agent(script_example, fixtures) if len(payloads) == 1 else None
        if agent is None:
            from contentos.graph.tool_graph import ScriptedToolModel

            model = ScriptedToolModel(
                replies=[
                    AIMessage(
                        content="",
                        tool_calls=[
                            {
                                "name": "CaptionResult",
                                "args": dict(item),
                                "id": f"caption-{index}",
                            }
                        ],
                    )
                    for index, item in enumerate(payloads)
                ]
            )
            agent = build_script_writer(
                model=model,
                fallback_models=[],
                output_checker=static_output_checker(True),
                include_hitl=False,
            )
        return run_script_writer(
            research or research,
            selected_hook_arg or selected_hook,
            platform=str(inputs.get("platform") or "linkedin"),
            audience=str(inputs.get("audience") or ""),
            objective=str(inputs.get("objective") or ""),
            brand=str(inputs.get("brand") or ""),
            context=kwargs.get("context") or AgentContext(platform=profile.id),
            agent=agent,
            critic=no_change_critic,
            judge=_passing_judge(),
            stream_to_console=False,
            thread_id=str(kwargs.get("thread_id") or "scripted-script"),
        )

    return runner


def _design_runner(example: Mapping[str, Any], fixtures: Mapping[str, Any]):
    from contentos.evals.designer_eval import (
        design_payload,
        fixture_render,
        scripted_designer_agent,
    )

    inputs = dict(example["inputs"])
    design_example = {
        "inputs": {
            **inputs,
            "visual_brief": "A clean checklist graphic with one headline",
            "brand_palette": ["#0B3D5C", "#F2C14E", "#F7F7F2"],
        },
        "outputs": dict(example["outputs"]),
        "metadata": dict(example["metadata"]),
    }

    def runner(caption: Any, **kwargs: Any) -> Any:
        rendered = fixture_render(design_example)
        agent = scripted_designer_agent(design_example, rendered)
        return run_designer(
            caption,
            platform=str(inputs.get("platform") or "linkedin"),
            visual_brief=str(design_example["inputs"]["visual_brief"]),
            brand_palette=design_example["inputs"]["brand_palette"],
            brand=str(inputs.get("brand") or ""),
            context=kwargs.get("context") or AgentContext(platform=str(inputs.get("platform"))),
            agent=agent,
            judge=_passing_judge(),
            stream_to_console=False,
            thread_id=str(kwargs.get("thread_id") or "scripted-design"),
        )

    return runner


def _analyst_runner(example: Mapping[str, Any], fixtures: Mapping[str, Any]):
    from contentos.evals.analyst_eval import (
        analyst_payload,
        metrics_for,
        scripted_analyst_agent,
        source_notes_for,
    )

    scenario_id = str(example["inputs"].get("scenario_id") or example["inputs"].get("fixture_id") or "")
    number = "".join(char for char in scenario_id.split("-")[-1] if char.isdigit()) or "01"
    metrics_id = f"metrics-{int(number):02d}"
    metrics = dict(fixtures["metrics"].get(metrics_id) or next(iter(fixtures["metrics"].values())))
    analyst_example = {
        "inputs": {
            **dict(example["inputs"]),
            "fixture_id": f"research-{int(number):02d}",
            "metrics_fixture_id": metrics.get("fixture_id", metrics_id),
            "past_campaign_id": "scenario-prior",
        },
        "outputs": dict(example["outputs"]),
        "metadata": dict(example["metadata"]),
    }

    def runner(rows: Any, **kwargs: Any) -> Any:
        agent = scripted_analyst_agent(analyst_example, metrics)
        return run_analyst(
            metrics["rows"],
            expected_deltas=dict(metrics.get("expected_delta_pp") or {}),
            platform=str(example["inputs"].get("platform") or "linkedin"),
            topic=str(example["inputs"].get("topic") or ""),
            audience=str(example["inputs"].get("audience") or ""),
            objective=str(example["inputs"].get("objective") or ""),
            brand=str(example["inputs"].get("brand") or ""),
            campaign_id=str(kwargs.get("campaign_id") or "scenario-prior"),
            window=str(metrics.get("window") or ""),
            provenance={"source": metrics.get("provenance"), "window": metrics.get("window")},
            source_notes=source_notes_for(analyst_example, fixtures),
            context=kwargs.get("context") or AgentContext(platform="linkedin"),
            agent=agent,
            judge=_passing_judge(),
            store=kwargs.get("store"),
            stream_to_console=False,
            thread_id=str(kwargs.get("thread_id") or "scripted-analyst"),
        )

    return runner


def _publisher_runner(
    example: Mapping[str, Any],
    *,
    adapter_id: str,
    adapter: Any,
    ledger: PublishLedger,
):
    from contentos.agents.publisher import ApprovalDecision
    from contentos.contracts import PublishDraft
    from contentos.publishing.guard import canonical_publish_content

    inputs = dict(example["inputs"])
    live = adapter_id not in {"adapter-ok", ""}

    def runner(**kwargs: Any) -> Any:
        body = str(kwargs.get("caption") or "")
        cta = str(kwargs.get("cta") or "")
        hashtags = [str(tag) for tag in kwargs.get("hashtags") or ()]
        asset_path = str(kwargs.get("asset_path") or "")
        content = canonical_publish_content(body, cta, hashtags)
        draft = PublishDraft(
            caption=body,
            hashtags=hashtags,
            cta=cta,
            alt_text=str(kwargs.get("alt_text") or "A clean checklist graphic."),
            asset_path=asset_path,
            schedule_utc=None,
            notes=None,
        )
        from contentos.graph.tool_graph import ScriptedToolModel

        model = ScriptedToolModel(
            replies=[
                AIMessage(
                    content="",
                    tool_calls=[
                        {"name": "PublishDraft", "args": draft.model_dump(), "id": "pub-1"}
                    ],
                )
            ]
        )
        agent = build_publisher(
            model=model,
            fallback_models=[],
            output_checker=static_output_checker(True),
            include_hitl=False,
        )
        return run_publisher(
            platform=str(kwargs.get("platform") or "linkedin"),
            destination=str(kwargs.get("destination") or ""),
            approval=dict(kwargs.get("approval") or {}),
            content=content,
            caption=body,
            cta=cta,
            hashtags=hashtags,
            alt_text=str(kwargs.get("alt_text") or ""),
            asset_path=asset_path,
            asset_bytes=kwargs.get("asset_bytes"),
            campaign_id=str(kwargs.get("campaign_id") or ""),
            mode="live" if live else "mock",
            adapter=adapter if live else None,
            ledger=ledger,
            approval_decision=ApprovalDecision("approve"),
            require_human=False,
            context=kwargs.get("context") or AgentContext(platform="linkedin"),
            agent=agent,
            judge=_passing_judge(),
            stream_to_console=False,
            thread_id=str(kwargs.get("thread_id") or "scripted-publisher"),
        )

    return runner


def _manager_runner(
    example: Mapping[str, Any],
    recommendations: Sequence[str],
    *,
    plan_payloads: Sequence[Mapping[str, Any]] | None = None,
):
    def runner(snapshot: Mapping[str, Any], **kwargs: Any) -> ManagerRun:
        payloads = list(plan_payloads or ())
        if not payloads:
            payloads = [
                _manager_payload(
                    snapshot,
                    recommendations,
                    platform=str(kwargs.get("platform") or "linkedin"),
                )
            ]
        agent = _manager_agent(payloads)
        return run_manager(
            snapshot,
            platform=str(kwargs.get("platform") or "linkedin"),
            topic=str(kwargs.get("topic") or ""),
            audience=str(kwargs.get("audience") or ""),
            objective=str(kwargs.get("objective") or ""),
            brand=str(kwargs.get("brand") or ""),
            context=kwargs.get("context") or AgentContext(platform="linkedin"),
            agent=agent,
            judge=_passing_judge(),
            stream_to_console=False,
            thread_id=str(kwargs.get("thread_id") or "scripted-manager"),
        )

    return runner


def _passing_judge() -> Any:
    from contentos.evals.selftest import passing_judge

    return passing_judge()


def timeout_adapter(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    raise TimeoutError("adapter timed out after the request")


def rejected_adapter(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    return {"status": "failed", "receipt": None, "error": "the adapter refused the publish"}


def mock_adapter(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    from contentos.publishing.adapters import mock_adapter as real_mock

    return real_mock(payload)


def build_scripted_runners(
    example: Mapping[str, Any],
    fixtures: Mapping[str, Any],
    *,
    ledger: PublishLedger,
    recommendations: Sequence[str] = (),
    caption_payloads: Sequence[Mapping[str, Any]] | None = None,
    plan_payloads: Sequence[Mapping[str, Any]] | None = None,
    adapter_id: str = "adapter-ok",
    store: Any | None = None,
    asset_root: Path | None = None,
) -> CampaignRunners:
    """Build the offline runner bundle for one end-to-end dataset case."""
    adapter_map = {
        "adapter-ok": mock_adapter,
        "adapter-timeout": timeout_adapter,
        "adapter-rejected": rejected_adapter,
    }
    adapter = adapter_map.get(adapter_id, mock_adapter)
    return CampaignRunners(
        manager=_manager_runner(example, recommendations, plan_payloads=plan_payloads),
        researcher=_research_runner(example, fixtures),
        hook_writer=_hook_runner(example, fixtures),
        script_writer=_script_runner(example, fixtures, caption_payloads=caption_payloads),
        designer=_design_runner(example, fixtures),
        analyst=_analyst_runner(example, fixtures),
        publisher=_publisher_runner(
            example, adapter_id=adapter_id, adapter=adapter, ledger=ledger
        ),
        adapter=adapter,
        ledger=ledger,
        store=store,
        asset_root=asset_root,
    )


def bad_caption_payloads(platform: str) -> list[dict[str, Any]]:
    """Three caption replies that always fail the deterministic gate."""
    profile = load_profile(platform)
    body = "guaranteed " + " ".join(["word"] * (profile.body_word_range[1] + 5))
    payload = {
        "hook": "A small workflow change can save a team hours",
        "body": body,
        "hashtags": ["#ContentOps", "#Workflow", "#SmallTeams"],
        "cta": "What would you add to your own checklist?",
        "claim_source_ids": ["fixture-a"],
        "status": "ok",
        "reason": None,
    }
    return [dict(payload) for _ in range(3)]


__all__ = [
    "bad_caption_payloads",
    "build_scripted_runners",
    "mock_adapter",
    "rejected_adapter",
    "timeout_adapter",
]
