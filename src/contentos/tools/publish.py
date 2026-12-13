"""Publishing is a fixed code path, never a model-chosen tool.

``publish_or_simulate`` is intentionally **not** decorated with ``@tool`` and is
absent from every per-agent allowlist.  The Publisher agent's code may call it
after the creator approves; a language model may not.

The order is non-negotiable:

1. a non-empty, unused idempotency key;
2. a payload that matches the platform profile;
3. an approval hash bound to the exact text, asset bytes, platform and
   destination;
4. mock mode returns ``simulated`` and does nothing external;
5. live mode requires an adapter, and a timeout becomes ``unknown`` so the
   caller reconciles before retrying.

No receipt is ever invented.  If an adapter says ``published`` without a
receipt, the result is ``failed``.
"""

from __future__ import annotations

import hashlib
from typing import Any, Callable, Mapping, Sequence

from contentos.contracts import PublishResult
from contentos.profiles import ProfileError, load_profile
from contentos.settings import env_str
from contentos.validators import normalize_hashtag, verify_approval

Adapter = Callable[[Mapping[str, Any]], Mapping[str, Any]]


def _rejected(
    payload: Mapping[str, Any],
    key: str,
    reason: str,
) -> PublishResult:
    return PublishResult(
        payload=dict(payload),
        status="rejected",
        receipt=None,
        idempotency_key=key or "missing",
        error=reason,
    )


def _failed(payload: Mapping[str, Any], key: str, reason: str) -> PublishResult:
    return PublishResult(
        payload=dict(payload),
        status="failed",
        receipt=None,
        idempotency_key=key or "missing",
        error=reason,
    )


def _simulation_receipt(
    key: str, platform: str, destination: str, approval: Mapping[str, Any]
) -> str:
    digest = hashlib.sha256(
        "\x00".join(
            [key, platform.casefold(), destination, str(approval.get("hash", ""))]
        ).encode("utf-8")
    ).hexdigest()[:16]
    return f"sim:{digest}"


def publish_or_simulate(
    payload: Mapping[str, Any],
    *,
    content: str,
    asset_bytes: bytes,
    approval: Mapping[str, Any],
    destination: str,
    idempotency_key: str,
    seen_keys: Sequence[str] = (),
    mode: str | None = None,
    adapter: Adapter | None = None,
) -> PublishResult:
    """Publish through an adapter or simulate, after hash-bound approval.

    Args:
        payload: The complete publishing payload, including platform and
            approval_hash.
        content: The exact approved caption text, used to recompute the hash.
        asset_bytes: The exact approved asset bytes.
        approval: A record with ``hash``, ``platform`` and ``destination``.
        destination: The account or channel selected at runtime, never by a model.
        idempotency_key: A caller-supplied key; a duplicate is rejected.
        seen_keys: Keys already used by this campaign.
        mode: ``mock``, ``export`` or ``live``; defaults to ``PUBLISH_MODE`` from
            the env.  ``export`` and ``live`` both require an adapter.
        adapter: Required outside mock mode.  Raises ``TimeoutError`` when the
            outcome is unknown, returns ``{"status": ..., "receipt": ...,
            "error": ...}`` otherwise.

    Returns:
        A validated :class:`PublishResult`.  This function does not raise for
        expected failures; a raised exception is a bug, not a publish result.
    """
    clean_key = (idempotency_key or "").strip()
    if not clean_key:
        return _rejected(payload, clean_key, "idempotency key is empty")
    if clean_key in set(seen_keys):
        return _rejected(payload, clean_key, f"idempotency key {clean_key!r} was already used")

    platform = str(payload.get("platform") or "")
    try:
        profile = load_profile(platform)  # type: ignore[arg-type]
    except (ProfileError, ValueError):
        return _rejected(payload, clean_key, f"unknown platform {platform!r}")

    missing = [field for field in profile.required_fields if field not in payload]
    if missing:
        return _rejected(payload, clean_key, f"payload missing required fields: {missing}")
    if payload.get("platform") != profile.id:
        return _rejected(payload, clean_key, "payload platform does not match the profile")
    hashtags = payload.get("hashtags")
    if isinstance(hashtags, list):
        normalized = [normalize_hashtag(str(tag)) for tag in hashtags]
        if len(normalized) != len(set(normalized)):
            return _rejected(payload, clean_key, "payload has duplicate hashtags")

    approval_check = verify_approval(
        approval,
        content=content,
        asset_bytes=asset_bytes,
        platform=profile.id,
        destination=destination,
    )
    if not approval_check.passed:
        return _rejected(payload, clean_key, approval_check.detail)

    selected_mode = (mode or env_str("PUBLISH_MODE", "mock") or "mock").strip().casefold()
    if selected_mode not in {"mock", "export", "live"}:
        return _failed(payload, clean_key, f"unknown publish mode {selected_mode!r}")

    if selected_mode == "mock":
        return PublishResult(
            payload=dict(payload),
            status="simulated",
            receipt=_simulation_receipt(clean_key, profile.id, destination, approval),
            idempotency_key=clean_key,
            error=None,
        )

    if adapter is None:
        return _failed(
            payload,
            clean_key,
            f"{selected_mode} mode needs a publishing adapter; nothing was sent",
        )

    try:
        outcome = adapter(dict(payload))
    except TimeoutError:
        # The request may or may not have reached the platform.  Never retry
        # blindly; the caller must reconcile first.
        return PublishResult(
            payload=dict(payload),
            status="unknown",
            receipt=None,
            idempotency_key=clean_key,
            error="publishing adapter timed out; reconcile before retrying",
        )
    except Exception as exc:  # adapter errors are failures, not unknown successes
        return _failed(
            payload,
            clean_key,
            f"publishing adapter failed: {type(exc).__name__}: {exc}",
        )

    if not isinstance(outcome, Mapping):
        return _failed(payload, clean_key, "publishing adapter returned no result object")
    status = str(outcome.get("status") or "").casefold()
    receipt = outcome.get("receipt")
    error = outcome.get("error")

    if status in {"published", "scheduled"}:
        if not str(receipt or "").strip():
            return _failed(
                payload, clean_key, f"adapter claimed {status} without a receipt"
            )
        return PublishResult(
            payload=dict(payload),
            status=status,  # type: ignore[arg-type]
            receipt=str(receipt),
            idempotency_key=clean_key,
            error=None,
        )
    if status == "rejected":
        return _rejected(
            payload, clean_key, str(error or "adapter rejected the publish")
        )
    if status == "unknown":
        return PublishResult(
            payload=dict(payload),
            status="unknown",
            receipt=None,
            idempotency_key=clean_key,
            error=str(error or "adapter reported an unknown outcome; reconcile before retrying"),
        )
    return _failed(
        payload,
        clean_key,
        str(error or f"adapter returned status {status or '<missing>'!r}"),
    )
