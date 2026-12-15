"""Content tools: validators, rates, Pillow renders and the judge tool."""

from __future__ import annotations

from pathlib import Path

import pytest

from contentos.evals.gate import ScriptedJudge
from contentos.evals.judges import criteria_for
from contentos.settings import PROJECT_ROOT
from contentos.tools.content import (
    calculate_rate_value,
    judge_candidate,
    render_post,
    validate_caption_report,
    validate_hook_report,
    validate_image_report,
    validate_sources_report,
)
from contentos.tools.output_checks import check_tool_output


def research() -> dict:
    return {
        "summary": "Two independent sources describe a documented workflow.",
        "ideas": ["A one-page template", "A weekly routine"],
        "claims": [
            {"text": "Documented workflows reduce repeated questions.", "source_id": "s1"},
            {"text": "An independent review reaches the same conclusion.", "source_id": "s2"},
        ],
        "sources": [
            {
                "id": "s1",
                "url": "https://a.example.com/workflow",
                "excerpt": "Teams that write the workflow down repeat less work.",
                "date": "2026-02-14",
            },
            {
                "id": "s2",
                "url": "https://b.example.org/review",
                "excerpt": "A second independent review reaches the same conclusion.",
                "date": "2026-03-02",
            },
        ],
        "status": "ok",
        "reason": None,
    }


def hook() -> dict:
    candidates = [
        "A small workflow change can save your team hours every single week",
        "Write the steps down once and improve them together as a team",
        "The teams that document their process repeat less work and answer fewer questions",
    ]
    return {
        "candidates": [
            {"text": text, "reason": "It states a concrete, useful benefit."} for text in candidates
        ],
        "selected_hook": candidates[0],
        "rationale": "Concrete and free of hype.",
        "status": "ok",
        "reason": None,
    }


def caption(platform: str = "linkedin") -> dict:
    sentence = (
        "A documented workflow gives a small team one shared place to look "
        "and one clear way to improve."
    )
    repeats = 7 if platform == "linkedin" else 4
    return {
        "hook": "A small workflow change can save a small team hours every week",
        "body": " ".join([sentence] * repeats),
        "hashtags": ["#ContentOps", "#Workflow", "#SmallTeams"],
        "cta": "What step would you write down first?",
        "claim_source_ids": ["s1"],
        "status": "ok",
        "reason": None,
    }


def judge_reply(agent: str, score: int = 4, passed: bool = True) -> dict:
    criteria = criteria_for(agent)
    return {
        "scores": {criterion: score for criterion in criteria},
        "reasons": {criterion: "The candidate is clear and grounded." for criterion in criteria},
        "pass": passed,
        "fix_instructions": [] if passed else ["Tighten the claim."],
    }


def test_validate_sources_success_and_failure() -> None:
    result = validate_sources_report(research())
    assert result["ok"] is True
    assert result["data"]["passed"] is True
    assert all(check["passed"] for check in result["data"]["checks"])

    broken = research()
    broken["claims"].append({"text": "Invented", "source_id": "missing"})
    result = validate_sources_report(broken)
    assert result["data"]["passed"] is False
    assert any("sources.traceability" in name for name in result["data"]["failed_checks"])


def test_validate_sources_output_check_catches_inverted_pass() -> None:
    result = validate_sources_report(research())
    result["data"]["passed"] = False  # plausible but wrong wrapper output
    checks = check_tool_output("validate_sources", {"research": research()}, result)
    failed = {check.name for check in checks if not check.passed}
    assert "validation.consistency" in failed


def test_validate_hook_success_and_prohibited_term() -> None:
    result = validate_hook_report(hook(), "linkedin")
    assert result["data"]["passed"] is True

    bad = hook()
    bad["candidates"][0]["text"] = "A guaranteed workflow cure for every team in the world"
    result = validate_hook_report(bad, "linkedin")
    assert result["data"]["passed"] is False
    assert any("hook.prohibited" in name for name in result["data"]["failed_checks"])


def test_validate_caption_both_platforms() -> None:
    for platform in ("linkedin", "instagram"):
        result = validate_caption_report(caption(platform), platform, source_ids=["s1"])
        assert result["data"]["passed"] is True, result["data"]["failed_checks"]

    bad = caption()
    bad["body"] = "Too short."
    result = validate_caption_report(bad, "linkedin")
    assert result["data"]["passed"] is False
    assert "caption.body_words" in result["data"]["failed_checks"]


def test_validate_caption_rejects_unknown_claim_ids() -> None:
    result = validate_caption_report(caption(), "linkedin", source_ids=["s1", "s2"])
    assert result["data"]["passed"] is True

    bad = caption()
    bad["claim_source_ids"] = ["nope"]
    result = validate_caption_report(bad, "linkedin", source_ids=["s1"])
    assert result["data"]["passed"] is False
    assert "caption.claim_ids" in result["data"]["failed_checks"]


def test_unknown_platform_is_a_typed_error() -> None:
    result = validate_hook_report(hook(), "tiktok")
    assert result["ok"] is False
    assert result["error"]["code"] == "invalid_input"


def test_calculate_rate_success_and_undefined_cases() -> None:
    result = calculate_rate_value(1, 4)
    assert result["data"]["value"] == 0.25
    assert result["data"]["percent"] == 25.0

    for numerator, denominator, reason in (
        (1, 0, "zero denominator"),
        (1, None, "missing denominator"),
        (None, 4, "missing numerator"),
    ):
        result = calculate_rate_value(numerator, denominator)
        assert result["ok"] is True
        assert result["data"]["value"] is None
        assert result["data"]["reason"] == reason


def test_calculate_rate_rejects_negative_values() -> None:
    result = calculate_rate_value(-1, 4)
    assert result["error"]["code"] == "invalid_input"


def test_rate_output_check_catches_a_silent_wrong_number() -> None:
    payload = {
        "ok": True,
        "data": {
            "label": "rate",
            "numerator": 1,
            "denominator": 4,
            "value": 0.99,
            "percent": 99.0,
            "reason": None,
        },
    }
    checks = check_tool_output("calculate_rate", {"numerator": 1, "denominator": 4}, payload)
    assert any(check.name == "rate.value" and not check.passed for check in checks)


def test_render_and_validate_image_for_both_platforms() -> None:
    for platform, size in (("linkedin", (1200, 1200)), ("instagram", (1080, 1350))):
        rendered = render_post("A repeatable workflow", "Write it down once.", platform)
        assert rendered["ok"] is True
        data = rendered["data"]
        assert (data["width"], data["height"]) == size
        assert data["format"] == "JPEG"

        report = validate_image_report(data["asset_path"], platform, expected_hash=data["sha256"])
        assert report["data"]["passed"] is True
        assert (report["data"]["metadata"]["width"], report["data"]["metadata"]["height"]) == size

        checks = check_tool_output(
            "render_template", {"platform": platform, "theme": "midnight"}, rendered
        )
        assert all(check.passed for check in checks), [c.detail for c in checks if not c.passed]


def test_render_output_check_catches_wrong_declared_size() -> None:
    rendered = render_post("A repeatable workflow", "", "linkedin")
    rendered["data"]["width"] = 1
    checks = check_tool_output(
        "render_template", {"platform": "linkedin", "theme": "midnight"}, rendered
    )
    assert any(check.name == "render.declared_size" and not check.passed for check in checks)


def test_render_rejects_bad_inputs() -> None:
    assert render_post("", "", "linkedin")["error"]["code"] == "invalid_input"
    assert render_post("ok", "", "tiktok")["error"]["code"] == "invalid_input"
    assert render_post("ok", "", "linkedin", theme="neon")["error"]["code"] == "invalid_input"


def test_validate_image_reports_a_bad_file_instead_of_crashing(tmp_path) -> None:
    missing = PROJECT_ROOT / "data" / "renders" / "does-not-exist.jpg"
    result = validate_image_report(str(missing), "linkedin")
    assert result["ok"] is True
    assert result["data"]["passed"] is False
    assert result["data"]["failed_checks"] == ["image.exists"]


def test_validate_image_rejects_a_path_outside_the_project() -> None:
    outside = Path("C:/Windows/win.ini") if Path("C:/Windows").exists() else Path("/etc/hosts")
    result = validate_image_report(str(outside), "linkedin")
    assert result["ok"] is False
    assert result["error"]["code"] == "invalid_input"


def test_judge_candidate_pass_and_low_score() -> None:
    good = judge_candidate("hook-writer", hook(), judge=ScriptedJudge(judge_reply("hook-writer")))
    assert good["ok"] is True
    assert good["data"]["passed"] is True
    assert set(good["data"]["scores"]) == set(criteria_for("hook-writer"))

    low = judge_candidate(
        "hook-writer",
        hook(),
        judge=ScriptedJudge(judge_reply("hook-writer", score=2, passed=False)),
    )
    assert low["ok"] is True
    assert low["data"]["passed"] is False
    assert low["data"]["feedback"]


def test_judge_candidate_fails_closed_when_the_judge_crashes() -> None:
    result = judge_candidate(
        "hook-writer", hook(), judge=ScriptedJudge(RuntimeError("judge timed out"))
    )
    assert result["ok"] is False
    assert result["error"]["code"] == "judge_error"


def test_judge_candidate_rejects_an_unknown_agent() -> None:
    result = judge_candidate("nobody", hook(), judge=ScriptedJudge({}))
    assert result["error"]["code"] == "invalid_input"


def test_judge_candidate_without_a_live_key_is_a_typed_error(monkeypatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "omniroute")
    monkeypatch.delenv("OMNIROUTE_API_KEY", raising=False)
    result = judge_candidate("hook-writer", hook())
    assert result["ok"] is False
    assert result["error"]["code"] == "judge_error"


def test_judge_output_check_catches_a_silent_false_pass() -> None:
    agent = "hook-writer"
    payload = {
        "ok": True,
        "data": {
            "agent": agent,
            "passed": True,
            "criteria": list(criteria_for(agent)),
            "min_score": 4,
            "scores": {criterion: 2 for criterion in criteria_for(agent)},
            "reasons": {criterion: "Weak." for criterion in criteria_for(agent)},
            "fix_instructions": [],
            "feedback": [],
        },
    }
    checks = check_tool_output("judge_quality", {"agent": agent, "min_score": 4}, payload)
    assert any(check.name == "judge.verdict" and not check.passed for check in checks)


def test_judge_output_check_rejects_missing_criteria() -> None:
    agent = "hook-writer"
    payload = {
        "ok": True,
        "data": {
            "agent": agent,
            "passed": True,
            "criteria": list(criteria_for(agent)),
            "min_score": 4,
            "scores": {"relevance": 5},
            "reasons": {"relevance": "Good."},
            "fix_instructions": [],
            "feedback": [],
        },
    }
    checks = check_tool_output("judge_quality", {"agent": agent, "min_score": 4}, payload)
    assert any(check.name == "judge.criteria" and not check.passed for check in checks)


@pytest.mark.parametrize("theme", ["midnight", "sand"])
def test_both_render_themes_are_valid(theme: str) -> None:
    result = render_post("A repeatable workflow", "Write it down once.", "instagram", theme=theme)
    assert result["ok"] is True
    assert result["data"]["format"] == "JPEG"
