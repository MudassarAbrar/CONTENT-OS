"""The Python guard between a drafted payload and the outside world.

The model never calls this module.  The publisher runner does, after the code
checks pass and after a human approves the exact payload.  The order is fixed:

1. a non-empty idempotency key;
2. approval, asset and schedule checks;
3. reserve the key in SQLite (UNIQUE, so a race cannot publish twice);
4. call the adapter through :func:`publish_or_simulate`;
5. record the outcome in the ledger.

A duplicate key, a missing approval, a past schedule or an asset outside the
project is a refusal, and the adapter is never called.  A timeout is
``unknown``: the caller must reconcile before retrying, because the request may
already have reached the platform.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

from contentos.contracts import PublishResult
from contentos.profiles import ProfileError, load_profile
from contentos.publishing.adapters import Adapter, mock_adapter
from contentos.publishing.ledger import PublishLedger
from contentos.settings import PROJECT_ROOT, env_str, resolve_project_path
from contentos.tools.publish import publish_or_simulate
from contentos.validators import CheckResult, normalize_hashtag, verify_approval


def canonical_publish_content(
    caption: str,
    cta: str,
    hashtags: Sequence[str],
) -> str:
    """The exact text the creator approves: caption, call to action, tags.

    Every published element is bound.  A model that reorders a hashtag or
    rewrites the CTA produces a different string, so the approval hash no
    longer matches and the publish is refused.
    """
    tags = " ".join(
        f"#{normalize_hashtag(str(tag))}" for tag in hashtags if str(tag).strip()
    )
    return "\n\n".join(
        part.strip() for part in (str(caption), str(cta), tags) if part.strip()
    ).strip()


def _ok(name: str, detail: str, field: str | None = None) -> CheckResult:
    return CheckResult(name=name, passed=True, detail=detail, field=field)


def _fail(name: str, detail: str, field: str | None = None) -> CheckResult:
    return CheckResult(name=name, passed=False, detail=detail, field=field)


def read_asset(
    asset_path: str | Path,
    *,
    asset_bytes: bytes | None = None,
    max_bytes: int | None = None,
) -> tuple[bytes, str, list[CheckResult]]:
    """Read the approved asset and return ``(bytes, sha256, checks)``.

    The path must resolve inside the project.  A caller may pass the exact bytes
    that were approved; if the file on disk differs, that is a failure, not a
    silent substitution.
    """
    checks: list[CheckResult] = []
    try:
        path = resolve_project_path(asset_path)
    except (TypeError, ValueError):
        return b"", "", [_fail("publish.asset", "asset path is not a path", "asset_path")]
    if not path.is_absolute():
        path = (PROJECT_ROOT / path).resolve()
    try:
        path.resolve().relative_to(PROJECT_ROOT)
    except ValueError:
        return b"", "", [
            _fail("publish.asset", "asset path is outside the project", "asset_path")
        ]
    if not path.is_file():
        return b"", "", [
            _fail("publish.asset", f"asset file does not exist: {path}", "asset_path")
        ]

    data = path.read_bytes()
    if not data:
        return b"", "", [_fail("publish.asset", "asset file is empty", "asset_path")]
    if max_bytes is not None and len(data) > max_bytes:
        return b"", "", [
            _fail(
                "publish.asset",
                f"asset is {len(data)} bytes; the limit is {max_bytes}",
                "asset_path",
            )
        ]
    digest = hashlib.sha256(data).hexdigest()
    checks.append(
        _ok(
            "publish.asset",
            f"asset exists, {len(data)} bytes, sha256 {digest[:12]}",
            "asset_path",
        )
    )
    if asset_bytes is not None and bytes(asset_bytes) != data:
        checks.append(
            _fail(
                "publish.asset_hash",
                "the supplied asset bytes differ from the file on disk",
                "asset_path",
            )
        )
    else:
        checks.append(
            _ok("publish.asset_hash", "asset bytes match the approved file", "asset_path")
        )
    return data, digest, checks


def validate_schedule(
    schedule_utc: str | None,
    *,
    now: datetime | None = None,
) -> tuple[datetime | None, CheckResult]:
    """Return a UTC datetime or a readable failure.

    ``None`` means "publish now".  A supplied schedule must be an ISO 8601
    timestamp with a timezone and must be strictly in the future; a naive or
    past time is refused rather than guessed.
    """
    if schedule_utc is None or not str(schedule_utc).strip():
        return None, _ok("publish.schedule", "no schedule supplied; publish now")
    text = str(schedule_utc).strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None, _fail(
            "publish.schedule", f"schedule is not ISO 8601: {schedule_utc!r}", "schedule_utc"
        )
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None, _fail(
            "publish.schedule",
            "schedule must include a timezone, for example 2026-12-20T09:00:00Z",
            "schedule_utc",
        )
    moment = parsed.astimezone(timezone.utc)
    reference = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    if moment <= reference:
        return None, _fail(
            "publish.schedule",
            f"schedule {moment.isoformat()} is not in the future",
            "schedule_utc",
        )
    return moment, _ok(
        "publish.schedule", f"scheduled for {moment.isoformat()} UTC", "schedule_utc"
    )


@dataclass(frozen=True)
class PublishAttempt:
    """One guarded attempt: the result, the raw adapter answer and the ledger."""

    result: PublishResult
    expected_status: str
    adapter_response: Mapping[str, Any] | None = None
    adapter_called: bool = False
    ledger_reserved: bool = False
    checks: tuple[CheckResult, ...] = field(default_factory=tuple)

    @property
    def sent(self) -> bool:
        return self.adapter_called

    @property
    def posted(self) -> bool:
        return self.result.status in {"published", "scheduled"}

    def as_dict(self) -> dict[str, Any]:
        return {
            "result": self.result.model_dump(),
            "expected_status": self.expected_status,
            "adapter_response": dict(self.adapter_response or {}),
            "adapter_called": self.adapter_called,
            "ledger_reserved": self.ledger_reserved,
            "checks": [check.as_dict() for check in self.checks],
        }


def _refused(payload: Mapping[str, Any], key: str, detail: str) -> PublishAttempt:
    result = PublishResult(
        payload=dict(payload),
        status="rejected",
        receipt=None,
        idempotency_key=key or "missing",
        error=detail,
    )
    return PublishAttempt(
        result=result,
        expected_status="rejected",
        adapter_response=None,
        adapter_called=False,
        ledger_reserved=False,
        checks=(_fail("publish.guard", detail),),
    )


def publish_guarded(
    payload: Mapping[str, Any],
    *,
    content: str,
    asset_bytes: bytes,
    approval: Mapping[str, Any],
    destination: str,
    idempotency_key: str,
    schedule_utc: str | None = None,
    mode: str | None = None,
    adapter: Adapter | None = None,
    ledger: PublishLedger | None = None,
    campaign_id: str = "",
    now: datetime | None = None,
    seen_keys: Sequence[str] = (),
) -> PublishAttempt:
    """Check, reserve, send, record.  Refuse before the adapter on any doubt."""
    key = str(idempotency_key or "").strip()
    if not key:
        return _refused(payload, key, "idempotency key is empty")

    platform = str(payload.get("platform") or "")
    try:
        profile = load_profile(platform)  # type: ignore[arg-type]
    except (ProfileError, ValueError):
        return _refused(payload, key, f"unknown platform {platform!r}")

    checks: list[CheckResult] = []
    approval_check = verify_approval(
        approval,
        content=content,
        asset_bytes=asset_bytes,
        platform=profile.id,
        destination=destination,
    )
    checks.append(approval_check)

    missing = [field for field in profile.required_fields if field not in payload]
    checks.append(
        _ok("publish.required_fields", "payload has every required field")
        if not missing
        else _fail("publish.required_fields", f"payload missing: {missing}")
    )
    checks.append(
        _ok("publish.platform", f"payload platform is {profile.id}")
        if payload.get("platform") == profile.id
        else _fail(
            "publish.platform",
            f"payload platform {payload.get('platform')!r} != {profile.id!r}",
        )
    )
    hashtags = payload.get("hashtags")
    if isinstance(hashtags, list):
        normalized = [normalize_hashtag(str(tag)) for tag in hashtags]
        checks.append(
            _ok("publish.hashtags", "payload hashtags are unique")
            if len(normalized) == len(set(normalized))
            else _fail("publish.hashtags", "payload has duplicate hashtags")
        )

    if not approval_check.passed:
        return PublishAttempt(
            result=PublishResult(
                payload=dict(payload),
                status="rejected",
                receipt=None,
                idempotency_key=key,
                error=approval_check.detail,
            ),
            expected_status="rejected",
            checks=tuple(checks),
        )
    failed = [check for check in checks if not check.passed]
    if failed:
        return PublishAttempt(
            result=PublishResult(
                payload=dict(payload),
                status="rejected",
                receipt=None,
                idempotency_key=key,
                error="; ".join(f"{check.name}: {check.detail}" for check in failed),
            ),
            expected_status="rejected",
            checks=tuple(checks),
        )

    _, schedule_check = validate_schedule(schedule_utc, now=now)
    checks.append(schedule_check)
    if not schedule_check.passed:
        return PublishAttempt(
            result=PublishResult(
                payload=dict(payload),
                status="rejected",
                receipt=None,
                idempotency_key=key,
                error=schedule_check.detail,
            ),
            expected_status="rejected",
            checks=tuple(checks),
        )

    if key in set(seen_keys):
        # A campaign can know a key is used before this ledger has seen it (for
        # example after a database restore).  Refuse before reserving.
        return PublishAttempt(
            result=PublishResult(
                payload=dict(payload),
                status="rejected",
                receipt=None,
                idempotency_key=key,
                error=f"idempotency key {key!r} was already used; nothing was sent",
            ),
            expected_status="rejected",
            checks=tuple(checks)
            + (_fail("publish.idempotency", "the campaign already used this key"),),
        )

    active_ledger = ledger or PublishLedger()
    approval_hash = str(approval.get("hash") or "")
    reserved = active_ledger.reserve(
        key,
        campaign_id=campaign_id,
        platform=profile.id,
        destination=destination,
        payload=payload,
        approval_hash=approval_hash,
        scheduled_utc=schedule_utc,
    )
    if not reserved:
        return PublishAttempt(
            result=PublishResult(
                payload=dict(payload),
                status="rejected",
                receipt=None,
                idempotency_key=key,
                error=f"idempotency key {key!r} was already used; nothing was sent",
            ),
            expected_status="rejected",
            checks=tuple(checks) + (
                _fail("publish.idempotency", "the ledger already has this key"),
            ),
        )

    captured: dict[str, Any] = {}

    def capture(item: Mapping[str, Any]) -> Mapping[str, Any]:
        response = (adapter or mock_adapter)(dict(item))
        if isinstance(response, Mapping):
            captured.update(dict(response))
        return response

    selected_mode = (mode or env_str("PUBLISH_MODE", "mock") or "mock").strip().casefold()
    result = publish_or_simulate(
        payload,
        content=content,
        asset_bytes=asset_bytes,
        approval=approval,
        destination=destination,
        idempotency_key=key,
        seen_keys=[],
        mode=selected_mode,
        adapter=capture if selected_mode != "mock" else None,
    )
    active_ledger.finish(
        key,
        status=result.status,
        receipt=result.receipt,
        error=result.error,
    )

    if selected_mode == "mock":
        expected_status = "simulated"
        response: Mapping[str, Any] | None = {
            "status": "simulated",
            "receipt": result.receipt,
            "error": None,
        }
    elif captured:
        expected_status = str(captured.get("status") or "").casefold() or result.status
        response = captured
    elif result.status == "unknown":
        expected_status = "unknown"
        response = None
    else:
        expected_status = result.status
        response = None

    return PublishAttempt(
        result=result,
        expected_status=expected_status,
        adapter_response=response,
        adapter_called=selected_mode != "mock",
        ledger_reserved=True,
        checks=tuple(checks),
    )


__all__ = [
    "PublishAttempt",
    "canonical_publish_content",
    "publish_guarded",
    "read_asset",
    "validate_schedule",
]
