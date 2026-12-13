"""Publishing adapters.  Mock is the default; live needs an explicit opt-in.

Three adapters exist:

* ``mock_adapter`` returns a deterministic simulation receipt and has no side
  effect.  It is the default for the demo, the tests and the offline eval.
* ``export_adapter`` writes a manifest and a copy of the asset into a folder so
  a human can upload it.  The result is ``scheduled``: the post is queued, not
  claimed as published.
* ``live_adapter`` wraps a real official-API sender.  It refuses to be built
  without ``confirmed=True`` and an injected sender, so ``PUBLISH_MODE=live``
  alone cannot make the project post to a social network.

No adapter invents a receipt.  The guard turns a missing receipt into
``failed``; a timeout becomes ``unknown`` and must be reconciled.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping

from contentos.settings import PROJECT_ROOT, resolve_project_path

Adapter = Callable[[Mapping[str, Any]], Mapping[str, Any]]

DEFAULT_EXPORT_DIR = "data/exports"


class LivePublishDisabled(RuntimeError):
    """Live mode was requested without an explicit human confirmation."""


class LivePublishNotConfigured(RuntimeError):
    """Live mode was confirmed, but no official-API sender was supplied."""


def _digest(payload: Mapping[str, Any]) -> str:
    encoded = json.dumps(
        dict(payload), ensure_ascii=False, sort_keys=True, default=str
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def mock_adapter(payload: Mapping[str, Any]) -> dict[str, Any]:
    """A deterministic, side-effect-free adapter for tests and the demo."""
    return {
        "status": "simulated",
        "receipt": f"sim:{_digest(payload)[:16]}",
        "error": None,
    }


def export_adapter(
    folder: str | Path = DEFAULT_EXPORT_DIR,
    *,
    now: datetime | None = None,
) -> Adapter:
    """Return an adapter that queues a manifest and the asset in ``folder``.

    The manifest is the audit record a human uses to upload the post by hand.
    It contains no credential and no approval secret, only the payload and the
    hashes needed to prove what was approved.
    """
    root = resolve_project_path(folder)

    def adapter(payload: Mapping[str, Any]) -> Mapping[str, Any]:
        digest = _digest(payload)
        stamp = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        target = root / stamp.strftime("%Y%m%dT%H%M%SZ") / digest[:16]
        target.mkdir(parents=True, exist_ok=True)

        asset_path = resolve_project_path(str(payload.get("asset_path") or ""))
        asset_name: str | None = None
        if asset_path.is_file():
            asset_name = f"asset{asset_path.suffix or '.bin'}"
            (target / asset_name).write_bytes(asset_path.read_bytes())

        manifest = {
            "format": "content-os-publish-export-v1",
            "exported_at": stamp.isoformat(),
            "payload_sha256": digest,
            "payload": dict(payload),
            "asset_file": asset_name,
            "note": "Queued for a human upload; this is not a published post.",
        }
        (target / "manifest.json").write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        relative = target.relative_to(PROJECT_ROOT) if target.is_relative_to(
            PROJECT_ROOT
        ) else target
        return {
            "status": "scheduled",
            "receipt": f"export:{relative.as_posix()}",
            "error": None,
        }

    return adapter


def live_adapter(
    platform: str,
    *,
    confirmed: bool = False,
    sender: Adapter | None = None,
) -> Adapter:
    """Wrap an official-API sender, but only after an explicit confirmation.

    ``confirmed`` is deliberately a separate argument from ``PUBLISH_MODE``:
    a configuration typo cannot turn a demo into a public post.  The sender is
    injected by the deployment; this module never reads credentials.
    """
    if not confirmed:
        raise LivePublishDisabled(
            "live publishing is disabled; set PUBLISH_MODE=live and confirm the "
            "exact approved payload before building a live adapter"
        )
    if sender is None:
        raise LivePublishNotConfigured(
            f"no official-API sender is configured for {platform!r}"
        )

    def adapter(payload: Mapping[str, Any]) -> Mapping[str, Any]:
        return sender(dict(payload))

    return adapter


__all__ = [
    "Adapter",
    "DEFAULT_EXPORT_DIR",
    "LivePublishDisabled",
    "LivePublishNotConfigured",
    "export_adapter",
    "live_adapter",
    "mock_adapter",
]
