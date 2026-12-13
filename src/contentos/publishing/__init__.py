"""B15 publishing: a fixed, approval-gated path with an idempotency ledger.

A language model may draft a payload, but it never sends it.  The guard in
:mod:`contentos.publishing.guard` checks the approval, the asset and the
schedule, reserves the idempotency key in SQLite *before* the adapter runs, and
records the outcome.  Adapters are explicit: mock (no side effect), export (a
folder a human uploads) or a confirmed live sender.
"""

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
    read_asset,
    validate_schedule,
)
from contentos.publishing.ledger import PublishLedger

__all__ = [
    "LivePublishDisabled",
    "LivePublishNotConfigured",
    "PublishAttempt",
    "PublishLedger",
    "canonical_publish_content",
    "export_adapter",
    "live_adapter",
    "mock_adapter",
    "publish_guarded",
    "read_asset",
    "validate_schedule",
]
