from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from contentos.contracts import (
    AGENT_CONTRACTS,
    CaptionResult,
    HookResult,
    JudgeResult,
    PlatformProfile,
)
from contentos.profiles import ProfileError, get_profile, list_profiles, load_profile


def test_both_v1_profiles_load_and_match_agent_limits() -> None:
    linkedin = load_profile("linkedin", 1)
    instagram = load_profile("instagram", 1)

    assert linkedin.profile_version == "linkedin-v1"
    assert instagram.profile_version == "instagram-v1"
    assert linkedin.body_word_range == (100, 250)
    assert instagram.body_word_range == (50, 150)
    assert linkedin.hook_word_range == (8, 20)
    assert instagram.hook_word_range == (3, 12)
    assert linkedin.image_width == 1200 and linkedin.image_height == 1200
    assert instagram.image_width == 1080 and instagram.image_height == 1350
    assert linkedin.format == "jpeg" and linkedin.master_format == "png"
    assert "guaranteed" in linkedin.prohibited_terms
    assert "approval_hash" in linkedin.required_fields


def test_get_profile_parses_version_and_rejects_nonsense() -> None:
    assert get_profile("linkedin-v1").id == "linkedin"
    assert get_profile("instagram-v1").id == "instagram"
    with pytest.raises(ProfileError):
        get_profile("linkedin")
    with pytest.raises(ProfileError):
        get_profile("linkedin-v0")
    with pytest.raises(ProfileError):
        get_profile("tiktok-v1")


def test_list_profiles_is_keyed_by_version() -> None:
    profiles = list_profiles()
    assert set(profiles) == {"linkedin-v1", "instagram-v1"}
    assert all(isinstance(profile, PlatformProfile) for profile in profiles.values())


def test_profile_rejects_bad_range(tmp_path: Path) -> None:
    raw = (Path(__file__).resolve().parents[1] / "profiles" / "linkedin.yaml").read_text(
        encoding="utf-8"
    )
    broken = raw.replace("body_word_range: [100, 250]", "body_word_range: [250, 100]")
    path = tmp_path / "linkedin.yaml"
    path.write_text(broken, encoding="utf-8")
    with pytest.raises(ValidationError):
        PlatformProfile.model_validate(
            __import__("yaml").safe_load(path.read_text(encoding="utf-8"))
        )


def test_agent_contract_registry_covers_all_seven_agents() -> None:
    assert set(AGENT_CONTRACTS) == {
        "researcher",
        "hook-writer",
        "script-writer",
        "designer",
        "analyst",
        "manager",
        "publisher",
    }


def test_hook_contract_requires_exactly_three_candidates() -> None:
    with pytest.raises(ValidationError):
        HookResult.model_validate(
            {
                "candidates": [{"text": "one two", "reason": "r"}],
                "selected_hook": "one two",
                "rationale": "because",
            }
        )


def test_caption_rejects_extra_fields() -> None:
    with pytest.raises(ValidationError):
        CaptionResult.model_validate(
            {
                "hook": "h",
                "body": "b",
                "hashtags": [],
                "cta": "c",
                "claim_source_ids": [],
                "invented": True,
            }
        )


def test_judge_result_accepts_pass_alias_and_rejects_out_of_range() -> None:
    parsed = JudgeResult.model_validate(
        {
            "scores": {"clarity": 4},
            "reasons": {"clarity": "clear"},
            "pass": True,
        }
    )
    assert parsed.passed is True

    with pytest.raises(ValidationError):
        JudgeResult.model_validate(
            {"scores": {"clarity": 6}, "reasons": {"clarity": "x"}, "pass": True}
        )
    with pytest.raises(ValidationError):
        JudgeResult.model_validate(
            {"scores": {"clarity": 4}, "reasons": {"clarity": " "}, "pass": True}
        )
