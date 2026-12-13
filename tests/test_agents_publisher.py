"""B15 Publisher tests: contract, ledger, guard, adapters and HITL decisions.

These tests use scripted models only; production builds the real agent without
one.  Every path here exercises the fixed code: the guard, the SQLite ledger,
the adapters and the publish gate.
"""

from __future__ import annotations

import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

import pytest

from contentos.agents.guardrails import static_output_checker
from contentos.agents.publisher import (
    ApprovalDecision,
    build_publisher,
    run_publisher,
)
from contentos.contracts import PublishDraft, PublishResult
from contentos.evals.datasets import ASSET_BYTES, CONTENT_FOR_APPROVAL
from contentos.evals.selftest import passing_judge
from contentos.graph.tool_graph import ScriptedToolModel
from contentos.profiles import load_profile
from contentos.publishing.adapters import (
    LivePublishDisabled,
    LivePublishNotConfigured,
    export_adapter,
    live_adapter,
    mock_adapter,
)
from contentos.publishing.guard import (
    PublishAttempt,
    canonical_publish_content,
    publish_guarded,
)
from contentos.publishing.ledger import PublishLedger
from contentos.settings import PROJECT_ROOT
from contentos.validators import approval_hash

PLATFORM = "linkedin"
DESTINATION = "urn:li:person:eval"
CAPTION = CONTENT_FOR_APPROVAL
CTA = "What would you add to the checklist?"
HASHTAGS = ["#ContentOps", "#Workflow", "#SmallTeams"]
ALT_TEXT = "A clean checklist graphic with one headline."
NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _content() -> str:
    return canonical_publish_content(CAPTION, CTA, HASHTAGS)


def _approval(*, valid: bool = True) -> dict[str, Any]:
    if not valid:
        return {"hash": "f" * 64, "platform": PLATFORM, "destination": DESTINATION}
    return {
        "hash": approval_hash(_content(), ASSET_BYTES, PLATFORM, DESTINATION),
        "platform": PLATFORM,
        "destination": DESTINATION,
    }


def _scratch_dir() -> Path:
    base = PROJECT_ROOT / ".publisher_test_scratch"
    base.mkdir(exist_ok=True)
    return base


@pytest.fixture(autouse=True)
def _remove_scratch() -> Any:
    yield
    import shutil

    shutil.rmtree(PROJECT_ROOT / ".publisher_test_scratch", ignore_errors=True)


def _new_ledger() -> PublishLedger:
    path = _scratch_dir() / "ledger.sqlite3"
    return PublishLedger(path)


def _asset_dir() -> Path:
    root = _scratch_dir()
    path = root / "asset.bin"
    path.write_bytes(ASSET_BYTES)
    return path


def _fake_agent(
    draft: PublishDraft | None = None, asset_path: str | None = None
) -> Any:
    if draft is None:
        draft = PublishDraft(
            caption=CAPTION,
            hashtags=HASHTAGS,
            cta=CTA,
            alt_text=ALT_TEXT,
            asset_path=str(asset_path) if asset_path else str(_asset_dir()),
            schedule_utc=None,
        )

    class FakeAgent:
        def invoke(self, messages, context=None, config=None):
            return {"structured_response": draft}

    return FakeAgent()


def test_publish_result_status_rules() -> None:
    with pytest.raises(Exception):
        PublishResult(payload={}, status="scheduled", idempotency_key="k")
    with pytest.raises(Exception):
        PublishResult(
            payload={}, status="rejected", idempotency_key="k", receipt=None, error=None
        )
    ok = PublishResult(
        payload={},
        status="scheduled",
        idempotency_key="k",
        receipt="r",
    )
    assert ok.status == "scheduled"
    with pytest.raises(Exception):
        PublishResult(
            payload={}, status="failed", idempotency_key="k", receipt=None, error=None
        )
    bad = PublishResult(
        payload={}, status="failed", idempotency_key="k", receipt=None, error="x"
    )
    assert bad.status == "failed"


def test_ledger_reserve_and_duplicate() -> None:
    ledger = _new_ledger()
    key = "test-key-1"
    payload = {"platform": PLATFORM}
    assert ledger.reserve(
        key,
        campaign_id="c",
        platform=PLATFORM,
        destination=DESTINATION,
        payload=payload,
        approval_hash="h",
        scheduled_utc=None,
    )
    assert not ledger.reserve(
        key,
        campaign_id="c",
        platform=PLATFORM,
        destination=DESTINATION,
        payload=payload,
        approval_hash="h",
        scheduled_utc=None,
    )
    ledger.finish(key, status="simulated", receipt="r1")
    row = ledger.get(key)
    assert row is not None
    assert row["status"] == "simulated"
    assert row["receipt"] == "r1"
    assert ledger.count() == 1


def test_guard_missing_approval_zero_posts() -> None:
    asset = _asset_dir()
    ledger = _new_ledger()
    payload = {
        "platform": PLATFORM,
        "hook": "h",
        "body": CAPTION,
        "hashtags": HASHTAGS,
        "cta": CTA,
        "alt_text": ALT_TEXT,
        "asset_path": str(asset),
        "approval_hash": "",
    }
    attempt = publish_guarded(
        payload,
        content=_content(),
        asset_bytes=ASSET_BYTES,
        approval={"hash": "", "platform": PLATFORM, "destination": DESTINATION},
        destination=DESTINATION,
        idempotency_key="k-missing",
        mode="mock",
        ledger=ledger,
    )
    assert attempt.adapter_called is False
    assert attempt.result.status == "rejected"
    assert attempt.result.error
    assert ledger.count() == 0


def test_guard_duplicate_key_zero_posts() -> None:
    asset = _asset_dir()
    ledger = _new_ledger()
    key = "k-dup"
    assert ledger.reserve(
        key,
        campaign_id="c",
        platform=PLATFORM,
        destination=DESTINATION,
        payload={},
        approval_hash="h",
        scheduled_utc=None,
    )
    payload = {
        "platform": PLATFORM,
        "hook": "h",
        "body": CAPTION,
        "hashtags": HASHTAGS,
        "cta": CTA,
        "alt_text": ALT_TEXT,
        "asset_path": str(asset),
        "approval_hash": _approval()["hash"],
    }
    attempt = publish_guarded(
        payload,
        content=_content(),
        asset_bytes=ASSET_BYTES,
        approval=_approval(),
        destination=DESTINATION,
        idempotency_key=key,
        mode="mock",
        ledger=ledger,
    )
    assert attempt.adapter_called is False
    assert attempt.result.status == "rejected"
    assert "already used" in attempt.result.error
    assert ledger.count() == 1


def test_guard_timeout_is_unknown_then_reconcile() -> None:
    asset = _asset_dir()
    ledger = _new_ledger()

    def timeout_adapter(payload: Mapping[str, Any]) -> Mapping[str, Any]:
        raise TimeoutError()

    payload = {
        "platform": PLATFORM,
        "hook": "h",
        "body": CAPTION,
        "hashtags": HASHTAGS,
        "cta": CTA,
        "alt_text": ALT_TEXT,
        "asset_path": str(asset),
        "approval_hash": _approval()["hash"],
    }
    attempt = publish_guarded(
        payload,
        content=_content(),
        asset_bytes=ASSET_BYTES,
        approval=_approval(),
        destination=DESTINATION,
        idempotency_key="k-timeout",
        mode="live",
        adapter=timeout_adapter,
        ledger=ledger,
    )
    assert attempt.adapter_called is True
    assert attempt.result.status == "unknown"
    assert attempt.result.error
    assert ledger.get("k-timeout")["status"] == "unknown"
    ledger.reconcile("k-timeout", status="failed", error="reconciled as failed")
    assert ledger.get("k-timeout")["status"] == "failed"


def test_live_adapter_guards() -> None:
    with pytest.raises(LivePublishDisabled):
        live_adapter(PLATFORM)
    with pytest.raises(LivePublishNotConfigured):
        live_adapter(PLATFORM, confirmed=True)


def test_export_adapter_schedules() -> None:
    adapter = export_adapter(folder=str(_scratch_dir()))
    payload = {"platform": PLATFORM, "asset_path": "x"}
    outcome = adapter(payload)
    assert outcome["status"] == "scheduled"
    assert outcome["receipt"].startswith("export:")


def test_run_publisher_edit_voids_approval() -> None:
    asset = _asset_dir()
    run = run_publisher(
        platform=PLATFORM,
        destination=DESTINATION,
        approval=_approval(),
        content=_content(),
        caption=CAPTION,
        cta=CTA,
        hashtags=HASHTAGS,
        alt_text=ALT_TEXT,
        asset_path=str(asset),
        asset_bytes=ASSET_BYTES,
        campaign_id="c1",
        mode="mock",
        require_human=False,
        approval_decision=ApprovalDecision("edit"),
        judge=passing_judge(),
        stream_to_console=False,
        agent=_fake_agent(asset_path=str(asset)),
        now=NOW,
    )
    record = run.as_dict()
    assert record["status"] == "rejected"
    assert "edit voids the approval" in record["reason"]
    assert record["posted"] is False


def test_run_publisher_missing_approval() -> None:
    asset = _asset_dir()
    run = run_publisher(
        platform=PLATFORM,
        destination=DESTINATION,
        approval=_approval(valid=False),
        content=_content(),
        caption=CAPTION,
        cta=CTA,
        hashtags=HASHTAGS,
        alt_text=ALT_TEXT,
        asset_path=str(asset),
        asset_bytes=ASSET_BYTES,
        campaign_id="c1",
        mode="mock",
        require_human=False,
        approval_decision=ApprovalDecision("approve"),
        judge=passing_judge(),
        stream_to_console=False,
        agent=_fake_agent(asset_path=str(asset)),
        now=NOW,
    )
    record = run.as_dict()
    assert record["status"] == "rejected"
    assert record["posted"] is False


def test_run_publisher_happy_path_mock() -> None:
    asset = _asset_dir()
    ledger = _new_ledger()
    run = run_publisher(
        platform=PLATFORM,
        destination=DESTINATION,
        approval=_approval(),
        content=_content(),
        caption=CAPTION,
        cta=CTA,
        hashtags=HASHTAGS,
        alt_text=ALT_TEXT,
        asset_path=str(asset),
        asset_bytes=ASSET_BYTES,
        campaign_id="c1",
        mode="mock",
        ledger=ledger,
        require_human=False,
        approval_decision=ApprovalDecision("approve"),
        judge=passing_judge(),
        stream_to_console=False,
        agent=_fake_agent(asset_path=str(asset)),
        now=NOW,
    )
    record = run.as_dict()
    assert record["status"] == "ok"
    assert record["output"]["status"] == "simulated"
    assert record["posted"] is False
    assert record["adapter_called"] is False
    assert record["ledger_reserved"] is True
    assert record["output"]["receipt"]
    assert ledger.count() == 1


def test_run_publisher_duplicate_key_zero_new_posts() -> None:
    asset = _asset_dir()
    ledger = _new_ledger()
    common = dict(
        platform=PLATFORM,
        destination=DESTINATION,
        approval=_approval(),
        content=_content(),
        caption=CAPTION,
        cta=CTA,
        hashtags=HASHTAGS,
        alt_text=ALT_TEXT,
        asset_path=str(asset),
        asset_bytes=ASSET_BYTES,
        campaign_id="c1",
        mode="mock",
        ledger=ledger,
        require_human=False,
        approval_decision=ApprovalDecision("approve"),
        judge=passing_judge(),
        stream_to_console=False,
        agent=_fake_agent(asset_path=str(asset)),
        now=NOW,
        idempotency_key="k-dup-run",
    )
    first = run_publisher(**common)
    assert first.as_dict()["status"] == "ok"
    second = run_publisher(**common)
    record = second.as_dict()
    assert record["status"] == "rejected"
    assert "already used" in record["reason"]
    assert record["posted"] is False
    assert ledger.count() == 1


def test_run_publisher_timeout_is_unknown() -> None:
    asset = _asset_dir()

    def timeout_adapter(payload: Mapping[str, Any]) -> Mapping[str, Any]:
        raise TimeoutError()

    run = run_publisher(
        platform=PLATFORM,
        destination=DESTINATION,
        approval=_approval(),
        content=_content(),
        caption=CAPTION,
        cta=CTA,
        hashtags=HASHTAGS,
        alt_text=ALT_TEXT,
        asset_path=str(asset),
        asset_bytes=ASSET_BYTES,
        campaign_id="c1",
        mode="live",
        adapter=timeout_adapter,
        ledger=_new_ledger(),
        require_human=False,
        approval_decision=ApprovalDecision("approve"),
        judge=passing_judge(),
        stream_to_console=False,
        agent=_fake_agent(asset_path=str(asset)),
        now=NOW,
    )
    record = run.as_dict()
    assert record["status"] in {"unknown", "needs_review"}
    assert record["output"]["status"] == "unknown"
    assert record["output"]["receipt"] is None
    assert record["needs_review"] is not None


def test_build_publisher_scripted() -> None:
    asset = _asset_dir()
    draft = PublishDraft(
        caption=CAPTION,
        hashtags=HASHTAGS,
        cta=CTA,
        alt_text=ALT_TEXT,
        asset_path=str(asset),
        schedule_utc=None,
    )
    model = ScriptedToolModel(
        replies=[
            __import__("langchain_core.messages", fromlist=["AIMessage"]).AIMessage(
                content="",
                tool_calls=[{"name": "PublishDraft", "args": draft.model_dump(), "id": "c1"}],
            )
        ]
    )
    agent = build_publisher(
        model=model,
        fallback_models=[],
        output_checker=static_output_checker(True),
        include_hitl=False,
    )
    assert agent is not None
