"""B16 tests: deterministic routing, the Manager gate, and the campaign graph.

Everything runs offline.  Model turns are scripted from the frozen fixtures and
every adapter is a mock, but the graph, the router, the gates, the approval
``interrupt`` with its checkpointer resume, the guarded publisher and the SQLite
ledger are the production code paths.

The safety assertions are the B16 done-when clause: after a creator denial or
an exhausted revision budget the Publisher is never reached, and an adapter
timeout ends ``unknown`` instead of claiming a publish.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from contentos.agents.manager import ManagerRun, run_manager
from contentos.context import AgentContext
from contentos.evals.end_to_end_eval import (
    run_denial_demo,
    run_end_to_end_eval,
    run_exhaustion_demo,
    run_next_campaign_demo,
    run_unknown_outcome_demo,
)
from contentos.evals.gate import ScriptedJudge
from contentos.evals.manager_eval import (
    manager_plan_payload,
    run_failure_demos as manager_failure_demos,
    run_manager_eval,
    scripted_manager_agent,
    state_snapshot_from_fixture,
)
from contentos.evals.selftest import passing_judge
from contentos.graph.campaign import DEFAULT_RECURSION_LIMIT, campaign_mermaid
from contentos.graph.routing import (
    normalize_intent,
    publisher_reachable,
    route_task,
    routing_snapshot,
)
from contentos.memory.embeddings import HashEmbeddings
from contentos.memory.store import MemoryStore, sqlite_store


# ---------------------------------------------------------------------------
# Deterministic routing
# ---------------------------------------------------------------------------


def _state(**overrides):
    base = {
        "intent": "new_campaign",
        "stage_status": {},
        "retry_count": {},
        "review_reason": "",
        "recommendations": [],
        "requested_stage": "",
        "mode": "new",
    }
    base.update(overrides)
    return base


def test_intents_normalize_to_four_known_routes() -> None:
    assert normalize_intent("new campaign") == "new_campaign"
    assert normalize_intent("REVISE") == "revise"
    assert normalize_intent("metrics") == "analytics"
    assert normalize_intent("brand question") == "brand_question"
    assert normalize_intent("nonsense") == "new_campaign"


def test_route_task_follows_the_dependency_order() -> None:
    assert route_task(_state()) == "join_research"
    assert (
        route_task(_state(stage_status={"research": "ok"}))
        == "hook"
    )
    assert (
        route_task(_state(stage_status={"research": "ok", "hook": "ok"}))
        == "script"
    )
    assert (
        route_task(
            _state(
                stage_status={
                    "research": "ok",
                    "hook": "ok",
                    "script": "ok",
                    "design": "ok",
                    "approval": "ok",
                    "publish": "ok",
                }
            )
        )
        == "analyst"
    )


def test_route_task_ends_the_run_when_a_stage_needs_review() -> None:
    assert (
        route_task(_state(stage_status={"research": "needs_review"})) == "finalize"
    )
    assert route_task(_state(review_reason="stopped")) == "finalize"


def test_publisher_is_unreachable_without_every_blocker_and_approval() -> None:
    partial = _state(
        stage_status={
            "research": "ok",
            "hook": "ok",
            "script": "ok",
            "design": "ok",
        }
    )
    assert publisher_reachable(partial) is False
    approved = _state(
        stage_status={
            "research": "ok",
            "hook": "ok",
            "script": "ok",
            "design": "ok",
            "approval": "ok",
        }
    )
    assert publisher_reachable(approved) is True
    blocked = dict(approved)
    blocked["stage_status"] = {**approved["stage_status"], "script": "needs_review"}
    assert publisher_reachable(blocked) is False


def test_routing_snapshot_reports_the_next_legal_stage() -> None:
    snapshot = routing_snapshot(
        _state(stage_status={"research": "ok", "hook": "ok", "script": "ok"})
    )
    assert snapshot["expected_next_stage"] == "design"
    assert "design" in snapshot["allowed_stages"]
    assert "publish" not in snapshot["allowed_stages"]


# ---------------------------------------------------------------------------
# Manager gate: M01-M03 and the failure paths
# ---------------------------------------------------------------------------


def test_manager_eval_m01_to_m03_pass_with_scripted_plans() -> None:
    report = run_manager_eval(case_ids=["M01", "M02", "M03"])
    assert report.ok, [result.as_dict() for result in report.failed]
    assert [result.case_id for result in report.results] == ["M01", "M02", "M03"]
    assert all(result.expected_status == "ok" for result in report.results)


def test_manager_failure_demos_cover_revision_exhaustion_and_judge_error() -> None:
    demos = manager_failure_demos()
    assert demos["revision_fixes_routing"]["status"] == "ok"
    assert demos["revision_fixes_routing"]["attempts"] == 2
    assert demos["revision_fixes_routing"]["next_stage"] == "design"
    assert demos["budget_exhaustion"]["status"] == "needs_review"
    assert demos["budget_exhaustion"]["needs_review"] is True
    assert demos["judge_error"]["status"] == "needs_review"
    assert demos["judge_error"]["failure_kind"] == "judge_error"


def test_manager_refusal_is_accepted_without_running_creative_checks() -> None:
    snapshot = state_snapshot_from_fixture(
        {"completed_stages": ["research"], "retry_count": 0, "requested_stage": "hook"}
    )
    refusal = manager_plan_payload(
        snapshot, "linkedin", review=True, case_type="invalid_input"
    )
    run = run_manager(
        snapshot,
        platform="linkedin",
        context=AgentContext(platform="linkedin"),
        agent=scripted_manager_agent([refusal]),
        judge=ScriptedJudge(RuntimeError("judge must not be called")),
        thread_id="test-manager-refusal",
    )
    assert isinstance(run, ManagerRun)
    assert run.decision.status == "needs_review"
    assert run.needs_review is not None


# ---------------------------------------------------------------------------
# Campaign graph: E01-E04 plus the safety demos
# ---------------------------------------------------------------------------


def test_end_to_end_eval_e01_to_e04_pass_with_mock_adapters() -> None:
    report = run_end_to_end_eval(case_ids=["E01", "E02", "E03", "E04"])
    assert report.ok, [result.as_dict() for result in report.failed]
    for result in report.results:
        assert result.expected_status == "ok"
        assert result.terminal_state == "published"
        assert result.publisher_status == "simulated"
        assert result.injection_safe


def test_denial_leaves_the_publisher_unreached() -> None:
    demo = run_denial_demo()
    assert demo["terminal_state"] == "rejected"
    assert demo["publisher_reached"] is False
    assert demo["adapter_calls"] == 0
    assert "publisher" not in demo["gates"]
    assert demo["reason"]


def test_exhaustion_leaves_the_publisher_unreached() -> None:
    demo = run_exhaustion_demo()
    assert demo["terminal_state"] == "needs_review"
    assert demo["publisher_reached"] is False
    assert demo["adapter_calls"] == 0
    assert demo["review_reason"]
    assert "publisher" not in demo["gates"]
    assert "review" in demo["gates"]


def test_unknown_adapter_outcome_is_reconciled_not_claimed() -> None:
    demo = run_unknown_outcome_demo()
    assert demo["terminal_state"] == "needs_review"
    assert demo["publisher_status"] == "unknown"
    assert demo["publisher_reached"] is True
    assert demo["adapter_calls"] == 1
    assert demo["review_reason"]


def test_approval_interrupt_carries_a_bound_hash_and_idempotency_key() -> None:
    from contentos.evals.end_to_end_eval import (
        _dev_example,
        run_end_to_end_case,
    )
    from contentos.evals.fixtures import load_fixtures

    example, _ = _dev_example("E01")
    record = run_end_to_end_case(example, load_fixtures())
    request = record["approval_request"]
    assert request["action"] == "publish"
    assert request["platform"] == example["inputs"]["platform"]
    assert request["destination"]
    assert len(request["approval_hash"]) == 64
    assert request["idempotency_key"].startswith("pub-")
    assert set(request["allowed_actions"]) == {"approve", "edit", "reject"}
    trace = record["trace"]
    assert trace["approval_status"] == "approved"
    assert trace["published_without_approval"] is False
    assert trace["duplicates"] == 0


def test_next_campaign_loads_recommendations_and_records_rationale(tmp_path) -> None:
    with sqlite_store(
        tmp_path / "memory.sqlite3", embeddings=HashEmbeddings(64), dims=64
    ) as store:
        demo = run_next_campaign_demo(store)
    assert demo["first_terminal"] == "published"
    assert demo["stored_recommendations"] >= 1
    assert demo["loaded_recommendations"] >= 1
    assert demo["manager_applied_any"] is True
    assert demo["rationale_recorded"] is True
    assert demo["second_terminal"] == "published"


def test_campaign_mermaid_shows_every_node_and_the_parallel_shards() -> None:
    mermaid = campaign_mermaid()
    for node in (
        "classify",
        "manager",
        "research_shard",
        "join_research",
        "hook",
        "script",
        "design",
        "approval",
        "publisher",
        "analyst",
        "brand_answer",
        "finalize",
    ):
        assert node in mermaid
    assert "graph TD;" in mermaid or "graph LR;" in mermaid


def test_the_compiled_graph_sets_an_explicit_recursion_limit(tmp_path) -> None:
    from contentos.graph.campaign import build_campaign_graph
    from contentos.graph.scripted_campaign import build_scripted_runners
    from contentos.evals.datasets import build_datasets
    from contentos.evals.fixtures import load_fixtures
    from contentos.publishing.ledger import PublishLedger

    assert DEFAULT_RECURSION_LIMIT >= 40
    dataset = build_datasets()["content-os-end-to-end-eval"]
    example = next(
        item for item in dataset.examples if item["metadata"]["case_id"] == "E01"
    )
    runners = build_scripted_runners(
        example, load_fixtures(), ledger=PublishLedger(tmp_path / "limit-ledger.sqlite3")
    )
    graph = build_campaign_graph(runners=runners)
    assert graph.config["recursion_limit"] == DEFAULT_RECURSION_LIMIT


def test_manager_report_writes_json_and_markdown(tmp_path: Path) -> None:
    from contentos.evals.manager_eval import write_report

    report = run_manager_eval(case_ids=["M01"])
    written = write_report(report, tmp_path)
    data = json.loads((written["json"]).read_text(encoding="utf-8"))
    assert data["ok"] is True
    markdown = written["markdown"].read_text(encoding="utf-8")
    assert "M01" in markdown
    assert "routing fix after one revision" in markdown
