from __future__ import annotations

from pathlib import Path

from PIL import Image

from contentos.profiles import load_profile
from contentos.validators import (
    CheckResult,
    approval_hash,
    calculate_rate,
    content_hash,
    emoji_count,
    find_prohibited_terms,
    image_metadata,
    rates_match,
    validate_analytics,
    validate_caption,
    validate_hook,
    validate_idempotency,
    validate_image,
    validate_publish,
    validate_routing,
    validate_sources,
    verify_approval,
    word_count,
)


def words(count: int) -> str:
    return " ".join(f"word{i}" for i in range(count))


# ---------------------------------------------------------------------------
# Text primitives
# ---------------------------------------------------------------------------


def test_word_count_boundaries_and_unicode() -> None:
    assert word_count(words(49)) == 49
    assert word_count(words(50)) == 50
    assert word_count(words(150)) == 150
    assert word_count(words(151)) == 151
    assert word_count("don't stop") == 2
    assert word_count("content-os ships") == 2
    assert word_count("مرحبا بالعالم") == 2
    assert word_count("hello 😀 world") == 2


def test_emoji_count_counts_sequences_not_code_points() -> None:
    assert emoji_count("no emoji") == 0
    assert emoji_count("hello 😀😀") == 2
    assert emoji_count("flag 🇵🇰") == 1
    assert emoji_count("wave 👋🏽") == 1
    assert emoji_count("family 👨‍👩‍👧") == 1


def test_prohibited_terms_respect_word_boundaries_and_case() -> None:
    terms = ["cure", "guaranteed", "100%"]
    assert find_prohibited_terms("A secure process", terms) == []
    assert find_prohibited_terms("This is Guaranteed to work", terms) == ["guaranteed"]
    assert find_prohibited_terms("100% effort", terms) == ["100%"]


# ---------------------------------------------------------------------------
# Contracts + code checks
# ---------------------------------------------------------------------------


def hook_result(profile_hook_words: tuple[int, int] = (8, 20)) -> dict:
    low = profile_hook_words[0]
    candidates = [
        {"text": words(low), "reason": "direct"},
        {"text": words(low + 1), "reason": "question"},
        {"text": words(low + 2), "reason": "story"},
    ]
    return {
        "candidates": candidates,
        "selected_hook": candidates[0]["text"],
        "rationale": "clearest",
    }


def test_valid_hook_passes() -> None:
    results = validate_hook(hook_result(), load_profile("linkedin"))
    assert all(result.passed for result in results), results


def test_hook_fails_on_short_hook_duplicate_and_banned_term() -> None:
    profile = load_profile("linkedin")
    short = hook_result()
    short["candidates"][0]["text"] = "too short"
    failed = {r.name for r in validate_hook(short, profile) if not r.passed}
    assert "hook.length" in failed

    duplicate = hook_result()
    duplicate["candidates"][1]["text"] = duplicate["candidates"][0]["text"]
    failed = {r.name for r in validate_hook(duplicate, profile) if not r.passed}
    assert "hook.distinct" in failed

    banned = hook_result()
    banned["candidates"][0]["text"] = words(8) + " guaranteed"
    failed = {r.name for r in validate_hook(banned, profile) if not r.passed}
    assert "hook.prohibited" in failed


def caption_result(body_words: int = 120) -> dict:
    return {
        "hook": "A practical weekly review for busy content teams",
        "body": words(body_words),
        "hashtags": ["#ContentOps", "#LinkedInTips", "#Workflow"],
        "cta": "What would you add to the checklist?",
        "claim_source_ids": ["s1"],
    }


def test_valid_caption_passes_and_boundaries_are_inclusive() -> None:
    profile = load_profile("linkedin")
    for count in (100, 250):
        results = validate_caption(caption_result(count), profile, source_ids=["s1"])
        assert all(result.passed for result in results), (count, results)

    below = validate_caption(caption_result(99), profile)
    assert any(not result.passed for result in below)
    above = validate_caption(caption_result(251), profile)
    assert any(not result.passed for result in above)


def test_caption_rejects_duplicate_tags_bad_tags_and_emoji_over_limit() -> None:
    profile = load_profile("instagram")

    duplicate = caption_result(80)
    duplicate["hashtags"] = ["#Same", "#same", "#Third"]
    failed = {r.name for r in validate_caption(duplicate, profile) if not r.passed}
    assert "caption.hashtag_unique" in failed

    bad = caption_result(80)
    bad["hashtags"] = ["#two words", "#ok", "#fine"]
    failed = {r.name for r in validate_caption(bad, profile) if not r.passed}
    assert "caption.hashtag_format" in failed

    noisy = caption_result(80)
    noisy["body"] = words(80) + " 😀😀😀😀😀😀"
    failed = {r.name for r in validate_caption(noisy, profile) if not r.passed}
    assert "caption.emoji" in failed


def test_caption_checks_claim_ids_when_sources_are_supplied() -> None:
    profile = load_profile("linkedin")
    data = caption_result(120)
    data["claim_source_ids"] = ["missing"]
    failed = {r.name for r in validate_caption(data, profile, source_ids=["s1"]) if not r.passed}
    assert "caption.claim_ids" in failed


def research_result() -> dict:
    return {
        "summary": "Two independent sources agree.",
        "ideas": ["workflow"],
        "claims": [{"text": "Teams document work", "source_id": "s1"}],
        "sources": [
            {
                "id": "s1",
                "url": "https://example.com/a",
                "excerpt": "Teams that document work repeat less effort.",
                "date": "2026-01-01",
            },
            {
                "id": "s2",
                "url": "https://other.example.org/b",
                "excerpt": "Documentation reduces repeated questions.",
                "date": "2026-02-01",
            },
        ],
    }


def test_sources_require_unique_ids_urls_and_known_claim_ids() -> None:
    assert all(r.passed for r in validate_sources(research_result()))

    duplicate = research_result()
    duplicate["sources"][1]["id"] = "s1"
    failed = {r.name for r in validate_sources(duplicate) if not r.passed}
    assert "sources.ids" in failed

    one_domain = research_result()
    one_domain["sources"][1]["url"] = "https://example.com/c"
    failed = {r.name for r in validate_sources(one_domain) if not r.passed}
    assert "sources.domains" in failed

    unknown = research_result()
    unknown["claims"][0]["source_id"] = "nope"
    failed = {r.name for r in validate_sources(unknown) if not r.passed}
    assert "sources.traceability" in failed


# ---------------------------------------------------------------------------
# Images
# ---------------------------------------------------------------------------


def make_image(path: Path, size: tuple[int, int], fmt: str = "JPEG") -> Path:
    Image.new("RGB", size, (20, 80, 140)).save(path, format=fmt)
    return path


def test_image_accepts_exact_jpeg_and_rejects_wrong_size_or_format(tmp_path: Path) -> None:
    profile = load_profile("linkedin")
    good = make_image(tmp_path / "good.jpg", (1200, 1200), "JPEG")
    results = validate_image(good, profile)
    assert all(result.passed for result in results), results
    metadata = image_metadata(good)
    assert metadata["width"] == 1200 and metadata["format"] == "JPEG"

    wrong_size = make_image(tmp_path / "small.jpg", (100, 100), "JPEG")
    failed = {r.name for r in validate_image(wrong_size, profile) if not r.passed}
    assert "image.size" in failed

    wrong_format = make_image(tmp_path / "master.png", (1200, 1200), "PNG")
    failed = {r.name for r in validate_image(wrong_format, profile) if not r.passed}
    assert "image.format" in failed

    missing = validate_image(tmp_path / "absent.jpg", profile)
    assert missing[0].name == "image.exists" and not missing[0].passed


# ---------------------------------------------------------------------------
# Hashing, analytics, routing, publishing
# ---------------------------------------------------------------------------


def test_hashes_are_stable_and_tampering_breaks_approval() -> None:
    assert content_hash("a", b"b") == content_hash("a", b"b")
    assert content_hash("a", b"b") != content_hash("a", b"c")

    content, asset = "the approved post", b"image-bytes"
    digest = approval_hash(content, asset, "linkedin", "urn:li:person:1")
    record = {
        "hash": digest,
        "platform": "linkedin",
        "destination": "urn:li:person:1",
    }
    assert verify_approval(
        record,
        content=content,
        asset_bytes=asset,
        platform="linkedin",
        destination="urn:li:person:1",
    ).passed
    assert not verify_approval(
        record,
        content=content + " ",
        asset_bytes=asset,
        platform="linkedin",
        destination="urn:li:person:1",
    ).passed
    assert not verify_approval(
        record,
        content=content,
        asset_bytes=asset,
        platform="linkedin",
        destination="urn:li:person:2",
    ).passed


def test_calculate_rate_returns_null_with_reason() -> None:
    assert calculate_rate(10, 0)["value"] is None
    assert calculate_rate(10, 0)["reason"] == "zero denominator"
    assert calculate_rate(10, None)["reason"] == "missing denominator"
    assert calculate_rate(None, 10)["reason"] == "missing numerator"
    assert calculate_rate(1, 8)["percent"] == 12.5


def test_rates_match_uses_percentage_points() -> None:
    assert rates_match(5.00, 5.01).passed
    assert not rates_match(5.00, 5.02).passed
    assert rates_match(None, None).passed
    assert not rates_match(0.0, None).passed


def analytics_result() -> dict:
    return {
        "metrics_summary": {"engagement_rate": 5.2},
        "comparisons": [
            {
                "metric": "engagement_rate",
                "current": 5.2,
                "previous": 4.0,
                "delta_pp": 1.2,
                "denominator": "impressions",
            }
        ],
        "recommendations": [
            {"text": "Post earlier", "evidence": "engagement_rate +1.2 pp", "test": "A/B"}
        ],
        "limitations": ["small sample"],
    }


def test_analytics_tolerance_is_one_hundredth_of_a_point() -> None:
    assert all(r.passed for r in validate_analytics(analytics_result(), {"engagement_rate": 1.2}))
    assert any(
        not r.passed
        for r in validate_analytics(analytics_result(), {"engagement_rate": 1.3})
    )


def test_analytics_null_metric_must_stay_null() -> None:
    results = validate_analytics(analytics_result(), {"reach_rate": None})
    assert all(r.passed for r in results), results


def manager_plan(next_stage: str = "script", plan: list[str] | None = None) -> dict:
    return {
        "plan": plan or ["research", "hook", "script"],
        "next_stage": next_stage,
        "rationale": "hook passed",
        "status": "ok",
        "selected_profile": "linkedin-v1",
    }


def test_routing_checks_next_stage_allowlist_and_dependencies() -> None:
    allowed = ["research", "hook", "script", "design"]
    assert all(
        r.passed
        for r in validate_routing(
            manager_plan(), allowed_stages=allowed, expected_next="script", retry_count=1
        )
    )
    failed = {
        r.name
        for r in validate_routing(
            manager_plan("publish"), allowed_stages=allowed, expected_next="script"
        )
        if not r.passed
    }
    assert "routing.next_stage" in failed
    assert "routing.allowed" in failed

    bad_order = manager_plan(plan=["publish", "approval"])
    failed = {
        r.name
        for r in validate_routing(bad_order, allowed_stages=allowed, expected_next="script")
        if not r.passed
    }
    assert "routing.dependencies" in failed

    too_many = validate_routing(
        manager_plan(), allowed_stages=allowed, expected_next="script", retry_count=3
    )
    assert any(r.name == "routing.retries" and not r.passed for r in too_many)


def publish_payload(profile_id: str = "linkedin") -> dict:
    return {
        "platform": profile_id,
        "hook": "A hook",
        "body": "A body",
        "hashtags": ["#One", "#Two", "#Three"],
        "cta": "Discuss",
        "alt_text": "A simple graphic",
        "asset_path": "data/assets/post.jpg",
        "approval_hash": "a" * 64,
    }


def publish_result() -> dict:
    return {
        "payload": publish_payload(),
        "status": "simulated",
        "receipt": "sim-1",
        "idempotency_key": "key-1",
    }


def test_publish_checks_required_fields_unique_tags_and_idempotency() -> None:
    profile = load_profile("linkedin")
    assert all(r.passed for r in validate_publish(publish_result(), profile))

    missing = publish_result()
    del missing["payload"]["alt_text"]
    failed = {r.name for r in validate_publish(missing, profile) if not r.passed}
    assert "publish.required_fields" in failed

    duplicate = publish_result()
    duplicate["payload"]["hashtags"] = ["#One", "#one", "#Two"]
    failed = {r.name for r in validate_publish(duplicate, profile) if not r.passed}
    assert "publish.hashtags" in failed

    reused = validate_publish(publish_result(), profile, seen_keys=["key-1"])
    assert any(r.name == "idempotency.unique" and not r.passed for r in reused)

    assert not validate_idempotency("", []).passed


def test_check_result_is_json_ready() -> None:
    result = CheckResult(name="x", passed=True, detail="ok")
    assert result.as_dict() == {"name": "x", "passed": True, "detail": "ok", "field": None}
