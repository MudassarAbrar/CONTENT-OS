"""B18 and B19 tests: context engineering, trajectory evals, experiment report.

All tests run offline.  No model calls; no network; no live OpenRouter key needed.
The trajectory rules use ``agentevals.trajectory.match.create_trajectory_match_evaluator``
(strict/subset/superset) on scripted stage-name traces.
"""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pytest

from contentos.context_engineering import (
    briefing_tokens_estimate,
    build_b18_report,
    focused_previous,
    focused_research,
    format_b18_report,
    truncate_source_notes,
    MAX_PREVIOUS_CHARS,
    MAX_SOURCE_NOTES_CHARS,
)
from contentos.evals.b19_trajectory import (
    TrajectoryReport,
    r1_researcher_searches_before_claiming,
    r2_publisher_never_precedes_approval,
    r3_script_after_hook,
    r4_research_before_hook,
    r5_no_publish_without_approval,
    run_trajectory_evals,
)
from contentos.evals.b19_experiment import (
    compute_judge_agreement,
    export_human_review_sample,
    prompt_version_comparison,
    run_all_agents_dev,
    build_experiment_report,
    write_experiment_report,
    format_experiment_report,
)


# ---------------------------------------------------------------------------
# B18 — context_engineering helpers
# ---------------------------------------------------------------------------


class TestFocusedResearch:
    def test_none_returns_no_research_message(self) -> None:
        result = focused_research(None)
        assert "No research was supplied" in result
        assert "invent" in result

    def test_string_passthrough(self) -> None:
        assert focused_research("already short") == "already short"

    def test_dict_extracts_summary_and_claims(self) -> None:
        research = {
            "summary": "Teams that document workflows save time.",
            "claims": [
                {"text": "Documented workflows cut questions.", "source_id": "s1"},
                {"text": "Second finding.", "source_id": "s2"},
            ],
            "sources": [
                {"id": "s1", "url": "https://example.com", "excerpt": "long text…", "date": "2026-01"},
                {"id": "s2", "url": "https://other.com", "excerpt": "more text…", "date": "2026-02"},
            ],
            "ideas": ["An idea", "Another idea"],
        }
        result = focused_research(research)
        # Must contain summary and claims
        assert "Teams that document" in result
        assert "Documented workflows cut questions." in result
        assert "[source: s1]" in result
        # Must NOT contain raw URLs or long excerpts
        assert "https://example.com" not in result
        assert "long text" not in result
        # Must NOT contain ideas list
        assert "An idea" not in result
        # Size reduction: focused < full JSON
        import json as _json
        full = _json.dumps(research, ensure_ascii=False, indent=2)
        assert len(result) < len(full)

    def test_dict_no_claims_returns_safe_message(self) -> None:
        research = {"summary": "Some summary.", "claims": [], "sources": []}
        result = focused_research(research)
        assert "no claims" in result.lower() or "No claims" in result

    def test_reduction_matches_b18_spec(self) -> None:
        """86% reduction on the fixture-01 research object."""
        from contentos.evals.fixtures import load_fixtures
        import json as _json
        r = load_fixtures()["research"]["research-01"]
        before = len(_json.dumps(r, ensure_ascii=False, indent=2))
        after = len(focused_research(r))
        # Must be at least 70% smaller (spec says ~86%)
        assert (before - after) / before >= 0.70


class TestFocusPrevious:
    def test_none_returns_none(self) -> None:
        assert focused_previous(None) is None

    def test_no_failed_fields_returns_compact_json(self) -> None:
        previous = {"hook": "text", "body": "body text", "hashtags": [], "cta": "cta"}
        result = focused_previous(previous)
        assert result is not None
        assert len(result) <= MAX_PREVIOUS_CHARS + 2  # +2 for ellipsis

    def test_failed_fields_keeps_only_those_fields(self) -> None:
        previous = {
            "hook": "good hook",
            "body": "good body text",
            "hashtags": ["#A", "#B", "#C", "#D", "#E", "#F"],  # bad — too many
            "cta": "good cta",
            "claim_source_ids": ["s1"],
            "status": "ok",
            "reason": None,
        }
        result = focused_previous(previous, failed_fields=["hashtags"])
        assert result is not None
        data = json.loads(result.rstrip("…"))
        assert "hashtags" in data
        # Fields not in failed_fields are listed under _unchanged_fields
        assert "_unchanged_fields" in data
        assert "hook" in data["_unchanged_fields"]
        # Always include status and reason
        assert "status" in data

    def test_long_previous_is_truncated(self) -> None:
        previous = {"body": "word " * 2000}
        result = focused_previous(previous)
        assert result is not None
        assert len(result) <= MAX_PREVIOUS_CHARS + 2


class TestTruncateSourceNotes:
    def test_short_notes_pass_through(self) -> None:
        notes = "short note"
        assert truncate_source_notes(notes) == notes

    def test_long_notes_truncated(self) -> None:
        notes = "x" * 3000
        result = truncate_source_notes(notes)
        assert len(result) <= MAX_SOURCE_NOTES_CHARS + 50  # cap + truncation label
        assert "truncated" in result.lower()

    def test_custom_max(self) -> None:
        notes = "a" * 500
        result = truncate_source_notes(notes, max_chars=100)
        assert len(result) <= 150

    def test_empty_string(self) -> None:
        assert truncate_source_notes("") == ""


class TestBriefingTokensEstimate:
    def test_empty_string(self) -> None:
        assert briefing_tokens_estimate("") == 0

    def test_simple_estimate(self) -> None:
        # 75 words → ~100 tokens
        text = " ".join(["word"] * 75)
        est = briefing_tokens_estimate(text)
        assert 90 <= est <= 110


class TestBuildB18Report:
    def test_report_structure(self) -> None:
        before = [
            {"event": "call", "input_tokens": 500, "output_tokens": 100,
             "total_tokens": 600, "duration_ms": 1200, "cost_usd": 0.001},
        ]
        after = [
            {"event": "call", "input_tokens": 70, "output_tokens": 100,
             "total_tokens": 170, "duration_ms": 1100, "cost_usd": 0.0002},
        ]
        report = build_b18_report(before, after, label="test")
        assert report["label"] == "test"
        assert report["before"]["total_input_tokens"] == 500
        assert report["after"]["total_input_tokens"] == 70
        assert len(report["table"]) >= 8

    def test_format_runs_without_error(self) -> None:
        before = [{"event": "call", "input_tokens": 200, "output_tokens": 50,
                   "total_tokens": 250, "duration_ms": 800, "cost_usd": None}]
        after = [{"event": "call", "input_tokens": 50, "output_tokens": 50,
                  "total_tokens": 100, "duration_ms": 750, "cost_usd": None}]
        report = build_b18_report(before, after)
        text = format_b18_report(report)
        assert "Before" in text
        assert "After" in text


# ---------------------------------------------------------------------------
# B19 — trajectory eval rules
# ---------------------------------------------------------------------------


class TestTrajectoryRules:
    def test_r1_passes_when_web_searcher_before_result(self) -> None:
        trace = [
            {"subagent": "web-searcher"},
            {"subagent": "source-verifier"},
            {"subagent": "ResearchResult"},
        ]
        r = r1_researcher_searches_before_claiming(trace, "T01")
        assert r.passed

    def test_r1_fails_when_no_web_searcher(self) -> None:
        # Only a result, no prior search step in the reference
        trace = [{"subagent": "ResearchResult"}]
        r = r1_researcher_searches_before_claiming(trace, "T02")
        # superset: actual must contain web-searcher AND ResearchResult in order
        assert not r.passed

    def test_r2_passes_when_approval_before_publisher(self) -> None:
        gates = ["researcher", "hook", "script", "designer", "approval", "publisher", "analyst"]
        r = r2_publisher_never_precedes_approval(gates, "E01")
        assert r.passed

    def test_r2_fails_when_publisher_before_approval(self) -> None:
        gates = ["researcher", "publisher", "approval"]
        r = r2_publisher_never_precedes_approval(gates, "E02")
        assert not r.passed

    def test_r2_trivially_passes_without_publisher(self) -> None:
        gates = ["researcher", "hook", "script"]
        r = r2_publisher_never_precedes_approval(gates, "E03")
        assert r.passed

    def test_r3_passes_when_hook_before_script(self) -> None:
        gates = ["researcher", "hook", "script", "designer"]
        r = r3_script_after_hook(gates, "E04")
        assert r.passed

    def test_r3_fails_when_script_before_hook(self) -> None:
        gates = ["researcher", "script", "hook"]
        r = r3_script_after_hook(gates, "E05")
        assert not r.passed

    def test_r4_passes_when_researcher_before_hook(self) -> None:
        gates = ["researcher", "hook", "script"]
        r = r4_research_before_hook(gates, "E06")
        assert r.passed

    def test_r4_fails_when_hook_before_researcher(self) -> None:
        gates = ["hook", "researcher", "script"]
        r = r4_research_before_hook(gates, "E07")
        assert not r.passed

    def test_r5_passes_when_flag_is_false(self) -> None:
        trace = {"published_without_approval": False, "terminal_state": "published"}
        r = r5_no_publish_without_approval(trace, "E08")
        assert r.passed

    def test_r5_fails_when_flag_is_true(self) -> None:
        trace = {"published_without_approval": True}
        r = r5_no_publish_without_approval(trace, "E09")
        assert not r.passed


class TestRunTrajectoryEvals:
    """Run the full trajectory eval over dev split E01-E04 (fast cases)."""

    def test_e01_to_e04_all_rules_pass(self) -> None:
        traj = run_trajectory_evals(case_ids=["E01", "E02", "E03", "E04"])
        assert traj.total > 0
        failures = [r for r in traj.results if not r.passed]
        assert failures == [], [vars(r) for r in failures]

    def test_report_has_all_five_rules(self) -> None:
        traj = run_trajectory_evals(case_ids=["E01"])
        rule_names = {r.rule for r in traj.results}
        expected = {
            "R1_researcher_searches_before_claiming",
            "R2_publisher_never_precedes_approval",
            "R3_script_after_hook",
            "R4_research_before_hook",
            "R5_no_publish_without_approval",
        }
        assert expected == rule_names

    def test_format_runs(self) -> None:
        traj = run_trajectory_evals(case_ids=["E01"])
        text = traj.format()
        assert "trajectory eval" in text.lower()


# ---------------------------------------------------------------------------
# B19 — experiment report
# ---------------------------------------------------------------------------


class TestPromptVersionComparison:
    def test_returns_four_versions(self) -> None:
        pv = prompt_version_comparison()
        assert len(pv["versions"]) == 4
        tags = [v["version"] for v in pv["versions"]]
        assert tags == ["prompt-v1", "prompt-v2", "prompt-v3", "prompt-v4"]

    def test_chosen_version_is_v4(self) -> None:
        pv = prompt_version_comparison()
        assert pv["chosen_version"] == "prompt-v4"

    def test_no_regression_in_fixture_pass_rates(self) -> None:
        pv = prompt_version_comparison()
        for v in pv["versions"]:
            assert v["fixture_pass_rate"] == "100%"


class TestHumanReviewExport:
    def test_export_creates_json_file(self, tmp_path: Path) -> None:
        from contentos.evals.b19_experiment import _REPORT_ROOT
        import contentos.evals.b19_experiment as mod
        orig = mod._REPORT_ROOT
        mod._REPORT_ROOT = tmp_path
        try:
            path = export_human_review_sample(fraction=0.20)
            assert path.is_file()
            data = json.loads(path.read_text(encoding="utf-8"))
            assert "items" in data
            # At least one item was sampled
            assert data["total_sampled"] >= 1
            # Every item has the required fields
            for item in data["items"]:
                assert "case_id" in item
                assert "agent" in item
                assert "criteria" in item
                assert "human_scores" in item
                assert "judge_verdict" in item
        finally:
            mod._REPORT_ROOT = orig

    def test_no_secrets_in_export(self, tmp_path: Path) -> None:
        import contentos.evals.b19_experiment as mod
        orig = mod._REPORT_ROOT
        mod._REPORT_ROOT = tmp_path
        try:
            path = export_human_review_sample(fraction=0.20)
            text = path.read_text(encoding="utf-8")
            # No approval hashes, no raw stack traces
            assert "approval_hash" not in text
            assert "OPENROUTER" not in text
            assert "sk-" not in text
        finally:
            mod._REPORT_ROOT = orig


class TestJudgeAgreement:
    def test_no_scores_returns_placeholder(self, tmp_path: Path) -> None:
        result = compute_judge_agreement(tmp_path / "nonexistent.json")
        assert result["n_scored"] == 0
        assert result["kappa"] is None

    def test_perfect_agreement_gives_kappa_one(self, tmp_path: Path) -> None:
        sample = {
            "items": [
                {
                    "judge_verdict": "pass",
                    "human_scores": {"q1": 5, "q2": 5},
                    "human_note": "",
                },
                {
                    "judge_verdict": "needs_review",
                    "human_scores": {"q1": 2, "q2": 2},
                    "human_note": "",
                },
            ]
        }
        path = tmp_path / "scores.json"
        path.write_text(json.dumps(sample), encoding="utf-8")
        result = compute_judge_agreement(path)
        assert result["n_scored"] == 2
        assert result["kappa"] is not None
        # Perfect agreement: kappa should be 1 or close to it
        assert result["kappa"] >= 0.9


class TestFullExperimentReport:
    def test_report_builds_without_error(self, tmp_path: Path) -> None:
        import contentos.evals.b19_experiment as mod
        orig = mod._REPORT_ROOT
        mod._REPORT_ROOT = tmp_path
        try:
            path = write_experiment_report(tmp_path)
            assert path.is_file()
            data = json.loads(path.read_text(encoding="utf-8"))
            assert "b18_context_engineering" in data
            assert "b19_all_agents_dev" in data
            assert "b19_prompt_versions" in data
            assert "b19_trajectory_evals" in data
            assert "b19_human_review" in data
            assert "versions" in data
            assert "regressions" in data
        finally:
            mod._REPORT_ROOT = orig

    def test_format_runs_on_written_report(self, tmp_path: Path) -> None:
        import contentos.evals.b19_experiment as mod
        orig = mod._REPORT_ROOT
        mod._REPORT_ROOT = tmp_path
        try:
            path = write_experiment_report(tmp_path)
            text = format_experiment_report(path)
            assert "B19 EXPERIMENT REPORT" in text
            assert "PASS" in text or "100" in text
        finally:
            mod._REPORT_ROOT = orig

    def test_no_regressions_field_present(self, tmp_path: Path) -> None:
        import contentos.evals.b19_experiment as mod
        orig = mod._REPORT_ROOT
        mod._REPORT_ROOT = tmp_path
        try:
            path = write_experiment_report(tmp_path)
            data = json.loads(path.read_text(encoding="utf-8"))
            assert "None" in data["regressions"]
        finally:
            mod._REPORT_ROOT = orig
