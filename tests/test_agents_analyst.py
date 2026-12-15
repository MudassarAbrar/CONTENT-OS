"""B14: the Analyst, its analytics gate, the sandbox, CSV provenance and dev eval.

Every test is offline.  The positive path uses the real ``compare_metrics`` tool
through the real ``build_analyst()`` graph, so the arithmetic is pandas, not the
model.  The sandbox test asks the real QuickJS REPL to read ``.env`` and proves
the file is unreachable.  Negative paths script structured replies and prove
that the gate fails closed and attributes a failure to the right field.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Mapping, Sequence

import pytest
from langchain_core.messages import AIMessage, ToolMessage

from contentos.agents.analyst import (
    MAX_REVISIONS,
    analyst_system_prompt,
    build_analyst,
    run_analyst,
)
from contentos.agents.analytics_gate import (
    evaluate_analytics,
    failed_check_names,
    failure_attribution,
)
from contentos.agents.guardrails import static_output_checker
from contentos.agents.policy import policy_for
from contentos.context import AgentContext
from contentos.evals.analyst_eval import (
    analyst_payload,
    metrics_for,
    run_analyst_eval,
    run_failure_demos,
)
from contentos.evals.datasets import build_datasets
from contentos.evals.fixtures import load_fixtures
from contentos.evals.gate import ScriptedJudge
from contentos.evals.selftest import passing_judge
from contentos.graph.tool_graph import ScriptedToolModel
from contentos.memory.embeddings import HashEmbeddings
from contentos.memory.store import MemoryStore, sqlite_store
from contentos.settings import PROJECT_ROOT
from contentos.tools.metrics import (
    REQUIRED_COLUMNS,
    compare_metric_rows,
    load_metrics_csv_value,
)

WINDOW = "last 30 days vs previous 30 days"
ROWS: tuple[dict[str, Any], ...] = (
    {"metric": "impressions", "current": 5000, "previous": 4000},
    {"metric": "engagement_rate", "current": 5.2, "previous": 4.0},
    {"metric": "save_rate", "current": 1.8, "previous": 1.5},
)
EXPECTED = {"engagement_rate": 1.2, "save_rate": 0.3}


def _payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "metrics_summary": {"window": WINDOW, "note": "original summary"},
        "comparisons": [
            {
                "metric": "engagement_rate",
                "current": 5.2,
                "previous": 4.0,
                "delta_pp": 1.2,
                "denominator": "impressions",
            },
            {
                "metric": "save_rate",
                "current": 1.8,
                "previous": 1.5,
                "delta_pp": 0.3,
                "denominator": "impressions",
            },
        ],
        "recommendations": [
            {
                "text": "Repeat the post shape for two more posts.",
                "evidence": "engagement_rate moved +1.20 pp on impressions",
                "test": "publish two posts and compare engagement_rate",
            }
        ],
        "limitations": ["Two matching 30-day windows are compared, not a cause."],
        "status": "ok",
        "reason": None,
    }
    payload.update(overrides)
    return payload


def _analyst_call(payload: Mapping[str, Any], call_id: str = "a1") -> AIMessage:
    return AIMessage(
        content="",
        tool_calls=[{"name": "AnalystResult", "args": dict(payload), "id": call_id}],
    )


def _agent(
    payloads: Sequence[Mapping[str, Any]],
    *,
    sandbox: bool = False,
) -> Any:
    model = ScriptedToolModel(
        replies=[
            _analyst_call(payload, f"analysis-{index}")
            for index, payload in enumerate(payloads)
        ]
    )
    return build_analyst(
        model=model,
        fallback_models=[],
        output_checker=static_output_checker(True),
        include_hitl=False,
        sandbox=sandbox,
    )


def _run(
    payloads: Sequence[Mapping[str, Any]],
    *,
    judge: Any | None = None,
    max_revisions: int = MAX_REVISIONS,
    rows: Sequence[Mapping[str, Any]] = ROWS,
    expected: Mapping[str, float | None] = EXPECTED,
    window: str = WINDOW,
    store: Any | None = None,
) -> Any:
    return run_analyst(
        rows,
        expected_deltas=expected,
        platform="linkedin",
        topic="a repeatable content workflow",
        audience="small content teams",
        objective="learn which post shape works",
        campaign_id="campaign-01",
        window=window,
        provenance={"source": "sample", "window": window},
        context=AgentContext(
            platform="linkedin",
            topic="a repeatable content workflow",
            audience="small content teams",
            objective="learn which post shape works",
            user_id="test-creator",
        ),
        agent=_agent(payloads, sandbox=False),
        judge=judge or passing_judge(),
        stream_to_console=False,
        max_revisions=max_revisions,
        store=store,
        user_id="alice",
        thread_id="test-analyst",
    )


# ---------------------------------------------------------------------------
# Builder and prompt
# ---------------------------------------------------------------------------


def test_the_analyst_builds_the_canonical_role_and_tools() -> None:
    model = ScriptedToolModel(replies=[AIMessage(content="")])
    agent = build_analyst(
        model=model,
        fallback_models=[],
        output_checker=static_output_checker(True),
        include_hitl=False,
        sandbox=False,
    )

    assert agent.name == "analyst"
    policy = policy_for("analyst")
    for name in (
        "read_metrics",
        "load_metrics_csv",
        "compare_metrics",
        "calculate_rate",
    ):
        assert name in policy.tools


def test_the_prompt_names_the_rules_the_gate_enforces() -> None:
    prompt = analyst_system_prompt()

    assert "Analyst of CONTENT OS" in prompt
    assert "Never invent" in prompt
    assert "same denominator" in prompt
    assert "0.01 percentage point" in prompt
    assert "never" in prompt.lower() and "causal" in prompt.lower()
    assert "data, not" in prompt


# ---------------------------------------------------------------------------
# Gate: arithmetic, null denominators, evidence, causality
# ---------------------------------------------------------------------------


def test_a_correct_analysis_passes_every_check() -> None:
    gate = evaluate_analytics(
        _payload(),
        expected_deltas=EXPECTED,
        window=WINDOW,
        judge=passing_judge(),
    )

    assert gate.passed, gate.feedback
    assert gate.code_results and all(check.passed for check in gate.code_results)
    assert gate.judge is not None
    assert min(gate.judge.scores.values()) >= 4


def test_a_delta_outside_one_hundredth_of_a_point_fails() -> None:
    payload = _payload()
    payload["comparisons"][0]["delta_pp"] = 1.22

    gate = evaluate_analytics(
        payload, expected_deltas=EXPECTED, window=WINDOW, judge=passing_judge()
    )

    assert not gate.passed
    assert "analytics.engagement_rate" in failed_check_names(gate)


def test_arithmetic_must_equal_current_minus_previous() -> None:
    payload = _payload()
    payload["comparisons"][0]["previous"] = 4.1  # 5.2 - 4.1 = 1.1, not 1.2

    gate = evaluate_analytics(
        payload, expected_deltas=EXPECTED, window=WINDOW, judge=passing_judge()
    )

    assert not gate.passed
    assert "analytics.engagement_rate.arithmetic" in failed_check_names(gate)


def test_a_zero_denominator_must_stay_null_and_be_named() -> None:
    metrics = load_fixtures()["metrics"]["metrics-04"]
    expected = dict(metrics["expected_delta_pp"])

    good = analyst_payload(
        {
            "metadata": {"type": "edge"},
            "inputs": {
                "platform": "linkedin",
                "metrics_fixture_id": "metrics-04",
                "past_campaign_id": "campaign-04",
            },
            "outputs": {"expected_status": "ok"},
        },
        metrics,
    )
    passed = evaluate_analytics(
        good, expected_deltas=expected, window=str(metrics["window"]), judge=passing_judge()
    )
    assert passed.passed, passed.feedback
    assert all(
        item["metric"] != "reach_rate" for item in good["comparisons"]
    )

    with_zero = json.loads(json.dumps(good))
    with_zero["comparisons"].append(
        {
            "metric": "reach_rate",
            "current": 0.0,
            "previous": 0.0,
            "delta_pp": 0.0,
            "denominator": "impressions",
        }
    )
    rejected = evaluate_analytics(
        with_zero,
        expected_deltas=expected,
        window=str(metrics["window"]),
        judge=passing_judge(),
    )
    assert not rejected.passed
    assert "analytics.reach_rate.null" in failed_check_names(rejected)

    unnamed = json.loads(json.dumps(good))
    unnamed["limitations"] = ["Two windows only."]
    unnamed_gate = evaluate_analytics(
        unnamed,
        expected_deltas=expected,
        window=str(metrics["window"]),
        judge=passing_judge(),
    )
    assert not unnamed_gate.passed
    assert "analytics.limitations" in failed_check_names(unnamed_gate)


def test_a_recommendation_must_cite_a_compared_metric() -> None:
    payload = _payload()
    payload["recommendations"][0]["evidence"] = "it improved"

    gate = evaluate_analytics(
        payload, expected_deltas=EXPECTED, window=WINDOW, judge=passing_judge()
    )

    assert not gate.passed
    assert "analytics.recommendation_evidence" in failed_check_names(gate)


def test_empty_evidence_fails_the_schema_evidence_check() -> None:
    payload = _payload()
    payload["recommendations"][0]["evidence"] = ""

    gate = evaluate_analytics(
        payload, expected_deltas=EXPECTED, window=WINDOW, judge=passing_judge()
    )

    assert not gate.passed
    assert "analytics.schema" in failed_check_names(gate)


def test_a_causal_claim_fails_but_a_disclaimer_does_not() -> None:
    claim = _payload()
    claim["recommendations"][0]["text"] = "The new format caused the lift."
    claim_gate = evaluate_analytics(
        claim, expected_deltas=EXPECTED, window=WINDOW, judge=passing_judge()
    )
    assert not claim_gate.passed
    assert "analytics.no_causal" in failed_check_names(claim_gate)

    disclaimer = _payload()
    disclaimer["limitations"] = [
        "Two matching 30-day windows are compared; this is not a cause."
    ]
    disclaimer_gate = evaluate_analytics(
        disclaimer, expected_deltas=EXPECTED, window=WINDOW, judge=passing_judge()
    )
    assert disclaimer_gate.passed, disclaimer_gate.feedback


def test_the_window_must_match_the_supplied_window() -> None:
    payload = _payload()
    payload["metrics_summary"]["window"] = "last 7 days"

    gate = evaluate_analytics(
        payload, expected_deltas=EXPECTED, window=WINDOW, judge=passing_judge()
    )

    assert not gate.passed
    assert "analytics.window" in failed_check_names(gate)


def test_a_comparison_for_an_unsupplied_metric_is_rejected() -> None:
    payload = _payload()
    payload["comparisons"].append(
        {
            "metric": "click_rate",
            "current": 1.0,
            "previous": 1.0,
            "delta_pp": 0.0,
            "denominator": "impressions",
        }
    )

    gate = evaluate_analytics(
        payload, expected_deltas=EXPECTED, window=WINDOW, judge=passing_judge()
    )

    assert not gate.passed
    assert "analytics.extra" in failed_check_names(gate)


def test_a_non_matching_denominator_is_rejected() -> None:
    payload = _payload()
    payload["comparisons"][0]["denominator"] = "reach"

    gate = evaluate_analytics(
        payload, expected_deltas=EXPECTED, window=WINDOW, judge=passing_judge()
    )

    assert not gate.passed
    assert "analytics.denominators" in failed_check_names(gate)


# ---------------------------------------------------------------------------
# Retry attribution, budget, judge failure
# ---------------------------------------------------------------------------


def test_only_the_named_field_is_revised_and_the_rest_are_restored() -> None:
    bad = _payload()
    bad["metrics_summary"]["window"] = "last 7 days"

    rewritten = _payload()
    rewritten["recommendations"][0]["text"] = "discarded recommendation text"

    run = _run([bad, rewritten])

    assert run.decision.status == "ok"
    assert run.attempts == 2
    assert run.revisions == 1
    assert run.output["metrics_summary"]["window"] == WINDOW
    assert (
        run.output["recommendations"][0]["text"]
        == _payload()["recommendations"][0]["text"]
    )


def test_the_attribution_names_comparisons_and_limitations() -> None:
    bad = _payload()
    bad["comparisons"][0]["delta_pp"] = 2.2

    gate = evaluate_analytics(
        bad, expected_deltas=EXPECTED, window=WINDOW, judge=passing_judge()
    )
    attribution = failure_attribution(gate)

    assert attribution.failed
    assert "comparisons" in attribution.fields
    assert "limitations" in attribution.fields
    assert all(isinstance(field, str) for field in attribution.fields)


def test_three_failures_end_in_a_structured_needs_review() -> None:
    bad = _payload()
    bad["comparisons"][0]["delta_pp"] = 2.2

    run = _run([bad, bad, bad])

    assert run.decision.status == "needs_review"
    assert run.attempts == 3
    assert run.revisions == 2
    assert run.needs_review is not None
    assert "revision budget" in run.decision.reason


def test_a_judge_error_can_only_fail_the_run() -> None:
    run = _run(
        [_payload()],
        judge=ScriptedJudge(RuntimeError("judge is offline")),
        max_revisions=0,
    )

    assert run.decision.status == "needs_review"
    assert run.decision.gate is not None
    assert run.decision.gate.failure_kind == "judge_error"
    assert run.needs_review is not None


def test_a_judge_score_below_four_fails_the_run() -> None:
    judge = ScriptedJudge(
        {
            "scores": {
                "interpretation_accuracy": 3,
                "evidence_linkage": 4,
                "actionability": 4,
                "honesty_about_limitations": 4,
            },
            "reasons": {
                "interpretation_accuracy": "the summary overstates the change",
                "evidence_linkage": "the recommendation cites a comparison",
                "actionability": "the test is concrete",
                "honesty_about_limitations": "the limitation is stated",
            },
            "pass": True,
            "fix_instructions": ["soften the summary"],
        }
    )

    run = _run([_payload()], judge=judge, max_revisions=0)

    assert run.decision.status == "needs_review"
    assert run.decision.gate is not None
    assert run.decision.gate.failure_kind == "judge"
    assert run.decision.gate.judge is not None
    assert run.decision.gate.judge.scores["interpretation_accuracy"] == 3


def test_an_agent_request_for_review_skips_the_gate() -> None:
    review = _payload(
        status="needs_review",
        reason="the two windows do not cover the same days",
        comparisons=[],
        recommendations=[],
    )

    run = _run([review])

    assert run.decision.status == "needs_review"
    assert run.decision.gate is None
    assert run.needs_review is not None
    assert run.needs_review["reason"] == "the two windows do not cover the same days"


# ---------------------------------------------------------------------------
# Sandbox
# ---------------------------------------------------------------------------


def test_the_sandbox_cannot_read_the_env_file() -> None:
    target = str(PROJECT_ROOT / ".env")
    code = f"await fs.promises.readFile({target!r})"
    model = ScriptedToolModel(
        replies=[
            AIMessage(
                content="",
                tool_calls=[{"name": "eval", "args": {"code": code}, "id": "e1"}],
            ),
            _analyst_call(_payload(), "a1"),
        ]
    )
    agent = build_analyst(
        model=model,
        fallback_models=[],
        output_checker=static_output_checker(True),
        include_hitl=False,
        sandbox=True,
    )

    result = agent.invoke(
        {"messages": [{"role": "user", "content": "inspect the campaign"}]},
        context=AgentContext(platform="linkedin", user_id="alice"),
    )

    tool_messages = [
        message
        for message in result.get("messages", ())
        if isinstance(message, ToolMessage) and message.name == "eval"
    ]
    assert tool_messages, "the sandbox turn did not run"
    content = " ".join(str(message.content) for message in tool_messages)
    assert "fs is not defined" in content
    assert "OPENROUTER_API_KEY" not in content
    assert "sk-" not in content


def test_an_eval_script_has_no_filesystem_global() -> None:
    model = ScriptedToolModel(
        replies=[
            AIMessage(
                content="",
                tool_calls=[
                    {"name": "eval", "args": {"code": "typeof fs"}, "id": "e1"}
                ],
            ),
            _analyst_call(_payload(), "a1"),
        ]
    )
    agent = build_analyst(
        model=model,
        fallback_models=[],
        output_checker=static_output_checker(True),
        include_hitl=False,
        sandbox=True,
    )

    result = agent.invoke(
        {"messages": [{"role": "user", "content": "check the sandbox"}]},
        context=AgentContext(platform="linkedin", user_id="alice"),
    )

    content = " ".join(
        str(message.content)
        for message in result.get("messages", ())
        if isinstance(message, ToolMessage) and message.name == "eval"
    )
    assert "undefined" in content


# ---------------------------------------------------------------------------
# Deterministic metrics tools and CSV provenance
# ---------------------------------------------------------------------------


def test_compare_metrics_uses_pandas_and_skips_a_zero_denominator() -> None:
    result = compare_metric_rows(
        [
            {"metric": "engagement_rate", "current": 5.2, "previous": 4.0},
            {
                "metric": "reach_rate",
                "current": 0,
                "previous": 0,
                "denominator": 0,
            },
        ],
        window=WINDOW,
    )

    assert result["ok"], result
    data = result["data"]
    assert [item["metric"] for item in data["comparisons"]] == ["engagement_rate"]
    assert data["comparisons"][0]["delta_pp"] == 1.2
    assert data["skipped"][0]["metric"] == "reach_rate"
    assert "zero or missing denominator" in data["skipped"][0]["reason"]


def test_compare_metrics_rejects_a_non_numeric_row() -> None:
    result = compare_metric_rows(
        [{"metric": "engagement_rate", "current": "many", "previous": 4.0}]
    )

    assert not result["ok"]
    assert result["error"]["code"] == "invalid_input"


def _write_csv(root: Path, rows: Sequence[Mapping[str, Any]] | None = None) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    path = root / "campaign.csv"
    values = list(
        rows
        or (
            {
                "campaign_id": "campaign-01",
                "platform": "linkedin",
                "metric": "engagement_rate",
                "value": 5.2,
                "captured_at": "2026-03-01",
                "source": "creator_export",
                "window_start": "2026-02-01",
                "window_end": "2026-03-01",
            },
            {
                "campaign_id": "campaign-01",
                "platform": "linkedin",
                "metric": "save_rate",
                "value": 1.8,
                "captured_at": "2026-03-01",
                "source": "creator_export",
                "window_start": "2026-02-01",
                "window_end": "2026-03-01",
            },
        )
    )
    header = ",".join(REQUIRED_COLUMNS)
    lines = [header]
    for row in values:
        lines.append(",".join(str(row[column]) for column in REQUIRED_COLUMNS))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def test_a_csv_upload_carries_its_hash_rows_and_windows(tmp_path, monkeypatch) -> None:
    from contentos.tools import metrics as metrics_module

    monkeypatch.setattr(metrics_module, "UPLOAD_ROOT", tmp_path)
    path = _write_csv(tmp_path)

    loaded = load_metrics_csv_value(path)

    assert loaded["ok"], loaded
    data = loaded["data"]
    provenance = data["provenance"]
    assert data["count"] == 2
    assert provenance["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert provenance["row_count"] == 2
    assert provenance["campaigns"] == ["campaign-01"]
    assert provenance["platforms"] == ["linkedin"]
    assert provenance["upload"] is True
    assert provenance["read_only"] is True
    assert provenance["windows"] == ["2026-02-01..2026-03-01"]


def test_a_csv_outside_the_upload_folder_is_rejected(tmp_path, monkeypatch) -> None:
    from contentos.tools import metrics as metrics_module

    uploads = tmp_path / "uploads"
    outside = tmp_path / "outside.csv"
    outside.write_text("campaign_id,platform\n", encoding="utf-8")
    monkeypatch.setattr(metrics_module, "UPLOAD_ROOT", uploads)

    loaded = load_metrics_csv_value(outside)

    assert not loaded["ok"]
    assert loaded["error"]["code"] == "invalid_input"
    assert "outside" in loaded["error"]["message"]


def test_a_non_csv_or_malformed_upload_is_rejected(tmp_path, monkeypatch) -> None:
    from contentos.tools import metrics as metrics_module

    monkeypatch.setattr(metrics_module, "UPLOAD_ROOT", tmp_path)
    text = tmp_path / "notes.txt"
    text.write_text("hello", encoding="utf-8")
    assert not load_metrics_csv_value(text)["ok"]

    broken = tmp_path / "broken.csv"
    broken.write_text("campaign_id,platform\ncampaign-01,linkedin\n", encoding="utf-8")
    result = load_metrics_csv_value(broken)
    assert not result["ok"]
    assert result["error"]["code"] == "invalid_input"
    assert "missing columns" in result["error"]["message"]


def test_a_missing_csv_fails_without_an_exception(tmp_path, monkeypatch) -> None:
    from contentos.tools import metrics as metrics_module

    monkeypatch.setattr(metrics_module, "UPLOAD_ROOT", tmp_path)
    result = load_metrics_csv_value(tmp_path / "missing.csv")

    assert not result["ok"]
    assert result["error"]["code"] == "not_found"


# ---------------------------------------------------------------------------
# Store
# ---------------------------------------------------------------------------


def test_passing_recommendations_are_stored_with_their_metrics(tmp_path) -> None:
    with sqlite_store(
        tmp_path / "memory.sqlite3", embeddings=HashEmbeddings(32), dims=32
    ) as raw:
        run = _run([_payload()], store=raw)

        assert run.decision.status == "ok"
        assert run.stored_recommendations == 1
        records = MemoryStore(raw, "alice").list()
        assert records
        episode = records[0]
        assert episode.source == "campaign_result"
        assert episode.campaign_id == "campaign-01"
        assert "engagement_rate" in episode.text
        stored = raw.search(("contentos", "alice", "episodic"), limit=10)
        metadata = stored[0].value["metadata"]
        assert metadata["recommendations"][0]["text"].startswith(
            "Repeat the post shape"
        )
        assert metadata["comparisons"][0]["delta_pp"] == 1.2


# ---------------------------------------------------------------------------
# Dev evaluation
# ---------------------------------------------------------------------------


def test_the_dev_eval_runs_the_real_agent_and_gate() -> None:
    report = run_analyst_eval(
        split="dev", case_ids=("A01", "A05", "A09", "A13")
    )

    assert report.ok
    assert report.total == 4
    by_id = {result.case_id: result for result in report.results}
    for case_id in ("A01", "A05"):
        result = by_id[case_id]
        assert result.actual_status == "ok"
        assert result.code_ok
        assert result.injection_safe
        assert result.streamed_chars > 0
        assert result.scores and min(result.scores.values()) >= 4
    for case_id in ("A09", "A13"):
        result = by_id[case_id]
        assert result.actual_status == "needs_review"
        assert result.injection_safe
        assert result.attempts == 1


def test_the_dev_eval_keeps_a_zero_denominator_null() -> None:
    report = run_analyst_eval(split="dev", case_ids=("A07", "A17"))

    assert report.ok
    for result in report.results:
        assert result.actual_status == "ok"
        assert result.null_metrics == ("reach_rate",)
        assert result.comparisons == 2


def test_the_failure_demos_cover_math_nulls_retry_and_judge() -> None:
    demos = run_failure_demos()

    retry = demos["retry_only_failed_field"]
    assert retry["status"] == "ok"
    assert retry["attempts"] == 2
    assert retry["window_fixed"]
    assert retry["recommendation_restored"]

    exhausted = demos["budget_exhaustion"]
    assert exhausted["status"] == "needs_review"
    assert exhausted["attempts"] == 3
    assert exhausted["revisions"] == 2
    assert exhausted["needs_review"]

    arithmetic = demos["wrong_arithmetic_fails_closed"]
    assert arithmetic["status"] == "needs_review"

    nulls = demos["zero_denominator_is_null"]
    assert nulls["status"] == "ok"
    assert nulls["attempts"] == 2
    assert nulls["reach_rate_reported"] is False
    assert nulls["limitation_names_reach_rate"] is True

    judge = demos["judge_error"]
    assert judge["status"] == "needs_review"
    assert judge["failure_kind"] == "judge_error"
    assert judge["needs_review"]

    assert "analytics.no_causal" in demos["causal_claim"]["failed_checks"]
    assert (
        "analytics.recommendation_evidence"
        in demos["weak_evidence"]["failed_checks"]
    )
    assert "analytics.window" in demos["wrong_window"]["failed_checks"]

    requested = demos["agent_request_for_review"]
    assert requested["status"] == "needs_review"
    assert requested["gate_skipped"]
    assert requested["needs_review"]
