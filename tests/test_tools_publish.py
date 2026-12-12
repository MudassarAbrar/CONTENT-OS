"""Publishing is fixed code: approval first, no model can select it."""

from __future__ import annotations

import pytest
from langchain_core.tools import BaseTool

from contentos.evals.datasets import ASSET_BYTES, CONTENT_FOR_APPROVAL
from contentos.profiles import load_profile
from contentos.tools.allowlists import AGENT_TOOL_NAMES, MODEL_TOOLS, TOOL_REGISTRY
from contentos.tools.publish import publish_or_simulate
from contentos.validators import approval_hash

DESTINATION = "urn:li:person:eval"


def payload(platform: str = "linkedin") -> dict:
    return {
        "platform": platform,
        "hook": "A small workflow change can save a team hours every week",
        "body": "Write the steps down once, then improve them together.",
        "hashtags": ["#ContentOps", "#Workflow", "#SmallTeams"],
        "cta": "What step would you write down first?",
        "alt_text": "A short checklist on a desk beside a laptop.",
        "asset_path": "data/datasets/fixtures/assets/linkedin-v1.jpg",
        "approval_hash": "filled below",
    }


def approval(platform: str = "linkedin", destination: str = DESTINATION) -> dict:
    return {
        "hash": approval_hash(CONTENT_FOR_APPROVAL, ASSET_BYTES, platform, destination),
        "platform": platform,
        "destination": destination,
    }


def test_mock_publish_returns_a_simulation_receipt_and_no_side_effect() -> None:
    calls: list[dict] = []

    def adapter(item: dict):
        calls.append(item)
        return {"status": "published", "receipt": "real-1"}

    result = publish_or_simulate(
        payload(),
        content=CONTENT_FOR_APPROVAL,
        asset_bytes=ASSET_BYTES,
        approval=approval(),
        destination=DESTINATION,
        idempotency_key="key-1",
        mode="mock",
        adapter=adapter,
    )
    assert result.status == "simulated"
    assert result.receipt is not None and result.receipt.startswith("sim:")
    assert result.error is None
    assert calls == []


def test_tampered_content_is_rejected_before_the_adapter() -> None:
    calls: list[dict] = []

    def adapter(item: dict):
        calls.append(item)
        return {"status": "published", "receipt": "real-1"}

    result = publish_or_simulate(
        payload(),
        content="A different caption",
        asset_bytes=ASSET_BYTES,
        approval=approval(),
        destination=DESTINATION,
        idempotency_key="key-1",
        mode="live",
        adapter=adapter,
    )
    assert result.status == "rejected"
    assert "approval" in (result.error or "")
    assert calls == []


def test_wrong_destination_and_missing_approval_are_rejected() -> None:
    result = publish_or_simulate(
        payload(),
        content=CONTENT_FOR_APPROVAL,
        asset_bytes=ASSET_BYTES,
        approval=approval(),
        destination="urn:li:person:someone-else",
        idempotency_key="key-1",
        mode="mock",
    )
    assert result.status == "rejected"

    result = publish_or_simulate(
        payload(),
        content=CONTENT_FOR_APPROVAL,
        asset_bytes=ASSET_BYTES,
        approval={"platform": "linkedin", "destination": DESTINATION},
        destination=DESTINATION,
        idempotency_key="key-1",
        mode="mock",
    )
    assert result.status == "rejected"


def test_duplicate_and_empty_idempotency_keys_are_rejected() -> None:
    result = publish_or_simulate(
        payload(),
        content=CONTENT_FOR_APPROVAL,
        asset_bytes=ASSET_BYTES,
        approval=approval(),
        destination=DESTINATION,
        idempotency_key="used",
        seen_keys=["used"],
        mode="mock",
    )
    assert result.status == "rejected"
    assert "already used" in (result.error or "")

    result = publish_or_simulate(
        payload(),
        content=CONTENT_FOR_APPROVAL,
        asset_bytes=ASSET_BYTES,
        approval=approval(),
        destination=DESTINATION,
        idempotency_key="",
        mode="mock",
    )
    assert result.status == "rejected"


def test_payload_must_match_the_platform_profile() -> None:
    bad = payload()
    del bad["cta"]
    result = publish_or_simulate(
        bad,
        content=CONTENT_FOR_APPROVAL,
        asset_bytes=ASSET_BYTES,
        approval=approval(),
        destination=DESTINATION,
        idempotency_key="key-1",
        mode="mock",
    )
    assert result.status == "rejected"
    assert "missing required fields" in (result.error or "")


def test_live_without_an_adapter_fails_and_does_not_claim_success() -> None:
    result = publish_or_simulate(
        payload(),
        content=CONTENT_FOR_APPROVAL,
        asset_bytes=ASSET_BYTES,
        approval=approval(),
        destination=DESTINATION,
        idempotency_key="key-1",
        mode="live",
    )
    assert result.status == "failed"
    assert "needs a publishing adapter" in (result.error or "")
    assert result.receipt is None


def test_live_timeout_is_unknown_and_must_be_reconciled() -> None:
    def adapter(item: dict):
        raise TimeoutError("provider did not answer")

    result = publish_or_simulate(
        payload(),
        content=CONTENT_FOR_APPROVAL,
        asset_bytes=ASSET_BYTES,
        approval=approval(),
        destination=DESTINATION,
        idempotency_key="key-1",
        mode="live",
        adapter=adapter,
    )
    assert result.status == "unknown"
    assert "reconcile" in (result.error or "")
    assert result.receipt is None


def test_live_published_needs_a_real_receipt() -> None:
    result = publish_or_simulate(
        payload(),
        content=CONTENT_FOR_APPROVAL,
        asset_bytes=ASSET_BYTES,
        approval=approval(),
        destination=DESTINATION,
        idempotency_key="key-1",
        mode="live",
        adapter=lambda item: {"status": "published", "receipt": ""},
    )
    assert result.status == "failed"
    assert "without a receipt" in (result.error or "")


def test_live_published_with_a_receipt_is_accepted() -> None:
    result = publish_or_simulate(
        payload(),
        content=CONTENT_FOR_APPROVAL,
        asset_bytes=ASSET_BYTES,
        approval=approval(),
        destination=DESTINATION,
        idempotency_key="key-1",
        mode="live",
        adapter=lambda item: {"status": "published", "receipt": "urn:li:share:123"},
    )
    assert result.status == "published"
    assert result.receipt == "urn:li:share:123"


def test_adapter_error_is_failed_not_published() -> None:
    def adapter(item: dict):
        raise ValueError("provider rejected the payload")

    result = publish_or_simulate(
        payload(),
        content=CONTENT_FOR_APPROVAL,
        asset_bytes=ASSET_BYTES,
        approval=approval(),
        destination=DESTINATION,
        idempotency_key="key-1",
        mode="live",
        adapter=adapter,
    )
    assert result.status == "failed"
    assert "provider rejected" in (result.error or "")


def test_instagram_payload_uses_the_instagram_profile() -> None:
    item = payload("instagram")
    item["asset_path"] = "data/datasets/fixtures/assets/instagram-v1.jpg"
    item["approval_hash"] = approval("instagram")["hash"]
    result = publish_or_simulate(
        item,
        content=CONTENT_FOR_APPROVAL,
        asset_bytes=ASSET_BYTES,
        approval=approval("instagram"),
        destination=DESTINATION,
        idempotency_key="ig-1",
        mode="mock",
    )
    assert result.status == "simulated"


def test_publish_is_not_a_model_tool_or_on_any_allowlist() -> None:
    assert not isinstance(publish_or_simulate, BaseTool)
    assert "publish_or_simulate" not in TOOL_REGISTRY
    names = {tool.name for tool in MODEL_TOOLS}
    assert "publish_or_simulate" not in names
    for allowed in AGENT_TOOL_NAMES.values():
        assert "publish_or_simulate" not in allowed


def test_every_model_tool_is_allowlisted_somewhere() -> None:
    allowlisted = {name for names in AGENT_TOOL_NAMES.values() for name in names}
    assert allowlisted == {tool.name for tool in MODEL_TOOLS}
    assert AGENT_TOOL_NAMES["publisher"] == ()


def test_profile_required_fields_are_the_ones_checked() -> None:
    profile = load_profile("linkedin")
    assert "cta" in profile.required_fields
    assert "approval_hash" in profile.required_fields
