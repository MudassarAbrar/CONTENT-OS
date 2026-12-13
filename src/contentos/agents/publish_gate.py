"""Deterministic publishing checks and the publish gate.

Two gates exist because publishing has two halves:

* the **preflight** runs on the drafted payload before anything is sent.  A
  failure can be revised by the model (a past schedule, a duplicate hashtag) or
  is unrecoverable and goes straight to ``needs_review`` (a missing approval, a
  missing asset).  Nothing is sent while the preflight fails.
* the **postflight** runs on the :class:`PublishResult` after the guard has
  called the adapter.  It proves the reported status equals the adapter's own
  answer, the receipt rule holds, and the idempotency key is the one that was
  reserved.  A postflight failure is never retried: the side effect may already
  have happened, so the result is ``needs_review`` and the ledger keeps the
  truth.

The judge only runs after every deterministic check passes.  A judge error fails
closed.
"""

from __future__ import annotations

import re
from typing import Any, Callable, Mapping, Sequence

from contentos.contracts import PublishDraft, PublishResult
from contentos.evals.gate import GateContext, GateResult, Rubric, run_gate
from contentos.profiles import PlatformProfile
from contentos.validators import (
    CheckResult,
    find_prohibited_terms,
    normalize_hashtag,
    validate_contract,
    verify_approval,
    word_count,
)

RUBRIC_CRITERIA: tuple[str, ...] = ("faithfulness", "status_accuracy", "error_clarity")

#: Checks that a model cannot repair; a human must change the approval or asset.
UNRECOVERABLE: frozenset[str] = frozenset(
    {
        "approval.hash",
        "publish.approval",
        "publish.asset",
        "publish.asset_hash",
        "publish.destination",
        "publish.platform",
        "publish.alt_text_matches",
    }
)

#: Which draft fields a failed check may ask the model to change.
CHECK_FIELDS: Mapping[str, tuple[str, ...]] = {
    "publish.draft": (
        "caption",
        "hashtags",
        "cta",
        "alt_text",
        "asset_path",
        "schedule_utc",
    ),
    "publish.content": ("caption", "cta", "hashtags"),
    "publish.hashtags": ("hashtags",),
    "publish.cta": ("cta",),
    "publish.alt_text": ("alt_text",),
    "publish.prohibited": ("caption", "cta", "alt_text"),
    "publish.schedule": ("schedule_utc",),
    "publish.asset": ("asset_path",),
    "publish.asset_path": ("asset_path",),
    "publish.asset_hash": ("asset_path",),
    "approval.hash": (),
    "publish.approval": (),
    "publish.destination": (),
    "publish.platform": (),
    "publish.alt_text_matches": ("alt_text",),
}

#: A caption-field change also touches the canonical approved text.
COUPLED_FIELDS: Mapping[str, tuple[str, ...]] = {
    "caption": ("caption", "cta", "hashtags"),
    "cta": ("cta", "caption", "hashtags"),
    "hashtags": ("hashtags", "caption", "cta"),
}


def _ok(name: str, detail: str, field: str | None = None) -> CheckResult:
    return CheckResult(name=name, passed=True, detail=detail, field=field)


def _fail(name: str, detail: str, field: str | None = None) -> CheckResult:
    return CheckResult(name=name, passed=False, detail=detail, field=field)


def _prohibited(
    text: str, profile: PlatformProfile, *, field: str | None = None
) -> CheckResult:
    hits = find_prohibited_terms(text, profile.prohibited_terms)
    return (
        _ok("publish.prohibited", "no prohibited terms", field)
        if not hits
        else _fail("publish.prohibited", f"prohibited terms: {hits}", field)
    )


def preflight_publish(
    draft: Any,
    *,
    profile: PlatformProfile,
    approval: Mapping[str, Any],
    content: str,
    asset_path: str,
    asset_bytes: bytes | None,
    alt_text: str | None,
    schedule_utc: str | None,
    destination: str,
    now: Any = None,
) -> tuple[PublishDraft | None, list[CheckResult]]:
    """Check a drafted payload before the guard may send anything."""
    from contentos.publishing.guard import read_asset, validate_schedule

    parsed, results = validate_contract(draft, PublishDraft, name="publish.draft")
    checks: list[CheckResult] = list(results)
    if parsed is None or not isinstance(parsed, PublishDraft):
        return None, checks

    tags = [normalize_hashtag(str(tag)) for tag in parsed.hashtags]
    low, high = profile.hashtag_range
    checks.append(
        _ok(
            "publish.hashtags",
            f"{len(tags)} unique hashtags within {low}-{high}",
            "hashtags",
        )
        if low <= len(tags) <= high and len(tags) == len(set(tags)) and all(tags)
        else _fail(
            "publish.hashtags",
            f"need {low}-{high} unique non-empty hashtags, got {len(tags)}",
            "hashtags",
        )
    )
    checks.append(
        _ok("publish.cta", "call to action is present", "cta")
        if parsed.cta.strip()
        else _fail("publish.cta", "call to action is empty", "cta")
    )
    words = word_count(parsed.alt_text)
    checks.append(
        _ok(
            "publish.alt_text",
            f"alt text is {len(parsed.alt_text)} characters and {words} words",
            "alt_text",
        )
        if 8 <= len(parsed.alt_text.strip()) <= 300 and words >= 3
        else _fail(
            "publish.alt_text",
            f"alt text must be 8-300 characters and at least 3 words, got "
            f"{len(parsed.alt_text.strip())} characters / {words} words",
            "alt_text",
        )
    )
    checks.append(_prohibited(
        " ".join([parsed.caption, parsed.cta, parsed.alt_text]),
        profile,
    ))

    from contentos.publishing.guard import canonical_publish_content

    actual_content = canonical_publish_content(
        parsed.caption, parsed.cta, parsed.hashtags
    )
    checks.append(
        _ok("publish.content", "draft reproduces the approved text", "caption")
        if actual_content == content.strip()
        else _fail(
            "publish.content",
            "the draft changes the caption, call to action or hashtags; this "
            "voids the approval",
            "caption",
        )
    )

    if parsed.asset_path != asset_path:
        checks.append(
            _fail(
                "publish.asset_path",
                f"draft asset {parsed.asset_path!r} is not the approved asset",
                "asset_path",
            )
        )
    _, digest, asset_checks = read_asset(
        asset_path,
        asset_bytes=asset_bytes,
        max_bytes=profile.max_image_bytes,
    )
    checks.extend(asset_checks)
    if asset_bytes is None:
        checks.append(
            _fail(
                "publish.asset_hash",
                "no approved asset bytes were supplied",
                "asset_path",
            )
        )

    _, schedule_check = validate_schedule(schedule_utc, now=now)
    checks.append(schedule_check)

    approval_check = verify_approval(
        approval,
        content=content,
        asset_bytes=asset_bytes or b"",
        platform=profile.id,
        destination=destination,
    )
    checks.append(approval_check)
    checks.append(
        _ok("publish.destination", "destination was selected at runtime")
        if destination.strip()
        else _fail("publish.destination", "no destination was selected")
    )
    checks.append(
        _ok("publish.platform", f"profile is {profile.profile_version}")
        if profile.id
        else _fail("publish.platform", "no platform profile")
    )

    if alt_text is not None:
        checks.append(
            _ok("publish.alt_text_matches", "alt text matches the approved design", "alt_text")
            if parsed.alt_text.strip() == alt_text.strip()
            else _fail(
                "publish.alt_text_matches",
                "alt text differs from the approved design",
                "alt_text",
            )
        )
    return parsed, checks


def _postflight_checks(
    output: Any,
    *,
    expected_status: str,
    approval: Mapping[str, Any],
    content: str,
    asset_bytes: bytes,
    asset_path: str,
    asset_sha256: str,
    alt_text: str | None,
    platform: str,
    destination: str,
    schedule_utc: str | None,
    idempotency_key: str,
    ledger_reserved: bool,
    duplicate_refused: bool,
) -> list[CheckResult]:
    parsed, results = validate_contract(output, PublishResult, name="publish.schema")
    checks: list[CheckResult] = list(results)
    if parsed is None or not isinstance(parsed, PublishResult):
        return checks

    status = parsed.status
    success = status in {"simulated", "scheduled", "published"}
    checks.append(
        _ok(
            "publish.status_matches_adapter",
            f"reported {status!r}, adapter/guard said {expected_status!r}",
        )
        if status == expected_status
        else _fail(
            "publish.status_matches_adapter",
            f"reported {status!r}, but the adapter/guard said {expected_status!r}",
        )
    )
    if success:
        checks.append(
            _ok("publish.receipt", "a successful result carries a receipt")
            if bool(str(parsed.receipt or "").strip())
            else _fail("publish.receipt", "a successful result needs a receipt")
        )
    else:
        checks.append(
            _ok("publish.receipt", "a non-success carries an error, not a receipt")
            if bool(str(parsed.error or "").strip()) and not parsed.receipt
            else _fail(
                "publish.receipt",
                "a non-success needs an error and must not carry a success receipt",
            )
        )

    approval_check = verify_approval(
        approval,
        content=content,
        asset_bytes=asset_bytes,
        platform=platform,
        destination=destination,
    )
    payload_hash = str(parsed.payload.get("approval_hash") or "")
    if success:
        checks.append(
            _ok("publish.approval", "success is bound to the approved hash")
            if approval_check.passed and payload_hash == str(approval.get("hash") or "")
            else _fail(
                "publish.approval",
                "a successful result is not bound to the approved content",
            )
        )
    else:
        checks.append(
            _ok("publish.approval", "invalid or unused approval was refused safely")
            if not parsed.receipt
            else _fail("publish.approval", "a refusal must not carry a receipt")
        )

    checks.append(
        _ok("publish.idempotency", f"key {idempotency_key!r} is the reserved key")
        if parsed.idempotency_key == idempotency_key
        else _fail(
            "publish.idempotency",
            f"result key {parsed.idempotency_key!r} != reserved {idempotency_key!r}",
        )
    )
    if duplicate_refused:
        checks.append(
            _ok("publish.duplicate", "a duplicate key created no new post")
            if status == "rejected" and not parsed.receipt
            else _fail("publish.duplicate", "a duplicate key was not refused")
        )
    elif success:
        checks.append(
            _ok("publish.duplicate", "the key was reserved before the send")
            if ledger_reserved
            else _fail("publish.duplicate", "a success was reported without a reserved key")
        )
    elif ledger_reserved:
        checks.append(
            _ok("publish.duplicate", "the request was sent after reserving the key")
        )
    else:
        checks.append(
            _ok("publish.duplicate", "the request was refused before any send")
        )

    required = ["hook", "body", "hashtags", "cta", "alt_text", "asset_path", "approval_hash"]
    missing = [field for field in required if field not in parsed.payload]
    checks.append(
        _ok("publish.payload", "payload carries every required field")
        if not missing
        else _fail("publish.payload", f"payload missing: {missing}")
    )
    checks.append(
        _ok("publish.platform", f"payload platform is {platform}")
        if str(parsed.payload.get("platform") or "") == platform
        else _fail("publish.platform", "payload platform is not the approved platform")
    )
    checks.append(
        _ok("publish.asset", "payload points at the approved asset")
        if str(parsed.payload.get("asset_path") or "") == asset_path
        else _fail("publish.asset", "payload asset path is not the approved asset")
    )
    checks.append(
        _ok("publish.asset_hash", "payload asset hash matches the approved bytes")
        if not parsed.payload.get("asset_hash")
        or str(parsed.payload.get("asset_hash")) == asset_sha256
        else _fail("publish.asset_hash", "payload asset hash differs from the file")
    )
    if alt_text is not None:
        checks.append(
            _ok("publish.alt_text", "alt text matches the approved design")
            if str(parsed.payload.get("alt_text") or "") == alt_text
            else _fail("publish.alt_text", "alt text differs from the approved design")
        )
    if status == "scheduled":
        checks.append(
            _ok("publish.schedule", f"scheduled for {schedule_utc}")
            if schedule_utc
            else _fail("publish.schedule", "a scheduled result needs a schedule")
        )
    return checks


def publish_rubric(
    *,
    judge: Callable[..., Any] | None,
    brief: str = "",
    evidence: str = "",
    min_score: int = 4,
) -> Rubric:
    return Rubric(
        agent="publisher",
        criteria=RUBRIC_CRITERIA,
        min_score=min_score,
        brief=brief,
        evidence=evidence,
        judge=judge,
    )


def evaluate_publish(
    output: Any,
    *,
    expected_status: str,
    approval: Mapping[str, Any],
    content: str,
    asset_bytes: bytes,
    asset_path: str,
    asset_sha256: str,
    alt_text: str | None,
    platform: str,
    destination: str,
    schedule_utc: str | None,
    idempotency_key: str,
    ledger_reserved: bool,
    duplicate_refused: bool,
    judge: Callable[..., Any] | None,
    brief: str = "",
    evidence: str = "",
    min_score: int = 4,
) -> GateResult:
    """Postflight: code checks first, then the separate judge."""
    checks = _postflight_checks(
        output,
        expected_status=expected_status,
        approval=approval,
        content=content,
        asset_bytes=asset_bytes,
        asset_path=asset_path,
        asset_sha256=asset_sha256,
        alt_text=alt_text,
        platform=platform,
        destination=destination,
        schedule_utc=schedule_utc,
        idempotency_key=idempotency_key,
        ledger_reserved=ledger_reserved,
        duplicate_refused=duplicate_refused,
    )
    return run_gate(
        output,
        checks,
        publish_rubric(
            judge=judge,
            brief=brief,
            evidence=evidence,
            min_score=min_score,
        ),
        context=GateContext(inputs={"platform": platform, "destination": destination}),
    )


# ---------------------------------------------------------------------------
# Retry attribution
# ---------------------------------------------------------------------------


def failed_check_names(checks: Sequence[CheckResult]) -> list[str]:
    return list(dict.fromkeys(check.name for check in checks if not check.passed))


def _expand_coupled(fields: tuple[str, ...]) -> tuple[str, ...]:
    merged: list[str] = []
    for field in fields:
        for name in COUPLED_FIELDS.get(field, (field,)):
            if name not in merged:
                merged.append(name)
    return tuple(merged)


def failure_attribution(checks: Sequence[CheckResult]) -> tuple[str, ...]:
    """Return the exact draft fields a retry may change."""
    fields: list[str] = []
    for name in failed_check_names(checks):
        for field in _expand_coupled(CHECK_FIELDS.get(name, ())):
            if field not in fields:
                fields.append(field)
    return tuple(fields)


def is_unrecoverable(checks: Sequence[CheckResult]) -> bool:
    return any(name in UNRECOVERABLE for name in failed_check_names(checks))


def revision_instructions(checks: Sequence[CheckResult]) -> str:
    return "; ".join(
        f"{check.name}: {check.detail}" for check in checks if not check.passed
    )


def merge_revision(
    previous: PublishDraft | Mapping[str, Any] | None,
    new: PublishDraft | Mapping[str, Any] | None,
    fields: Sequence[str],
) -> PublishDraft | None:
    """Keep every draft field the gate did not name; change only ``fields``."""
    if new is None:
        return None
    if previous is None:
        return new if isinstance(new, PublishDraft) else PublishDraft.model_validate(new)
    old = previous.model_dump() if isinstance(previous, PublishDraft) else dict(previous)
    fresh = new.model_dump() if isinstance(new, PublishDraft) else dict(new)
    allowed = set(fields)
    merged = {key: (fresh[key] if key in allowed else old[key]) for key in old}
    for key in fresh:
        if key not in merged:
            merged[key] = fresh[key]
    return PublishDraft.model_validate(merged)


def needs_review_payload(reason: str) -> dict[str, Any]:
    return {
        "status": "needs_review",
        "reason": reason,
        "stage": "publisher",
        "safe_actions": [
            "did not publish",
            "kept the drafted payload for inspection",
            "left the idempotency key unused",
        ],
    }


def publish_summary(gate: GateResult | None) -> dict[str, Any] | None:
    if gate is None:
        return None
    return {
        "passed": gate.passed,
        "failure_kind": gate.failure_kind,
        "checks": [check.as_dict() for check in gate.code_results],
        "judge": gate.judge.model_dump(by_alias=True) if gate.judge else None,
    }


__all__ = [
    "CHECK_FIELDS",
    "COUPLED_FIELDS",
    "RUBRIC_CRITERIA",
    "UNRECOVERABLE",
    "evaluate_publish",
    "failed_check_names",
    "failure_attribution",
    "is_unrecoverable",
    "merge_revision",
    "needs_review_payload",
    "preflight_publish",
    "publish_rubric",
    "publish_summary",
    "revision_instructions",
]
