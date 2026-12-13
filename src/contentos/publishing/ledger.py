"""SQLite idempotency ledger: the key is stored before the adapter runs.

The important property is not "check for a duplicate" but "the database refuses
a duplicate even under a race".  ``idempotency_key`` is the primary key, so two
concurrent attempts cannot both reserve it.  A row starts as ``pending`` and is
finished only after the adapter returns.  A crash between reserve and finish
therefore leaves a ``pending`` row: a human reconciles it, and a blind retry
with the same key is refused.

The ledger never contains secrets.  It stores the payload hash, the approval
hash, the platform, the destination, the schedule and the receipt.
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Mapping

from contentos.settings import resolve_project_path

DEFAULT_LEDGER_PATH = "data/publish-ledger.sqlite3"

#: ``pending`` is written before a send.  Every other value is a final result.
LEDGER_STATUSES = (
    "pending",
    "simulated",
    "scheduled",
    "published",
    "rejected",
    "unknown",
    "failed",
)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS publish_ledger (
    idempotency_key TEXT PRIMARY KEY,
    campaign_id     TEXT NOT NULL DEFAULT '',
    platform        TEXT NOT NULL,
    destination     TEXT NOT NULL,
    payload_sha256  TEXT NOT NULL,
    approval_sha256 TEXT NOT NULL,
    scheduled_utc   TEXT,
    status          TEXT NOT NULL,
    receipt         TEXT,
    error           TEXT,
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS publish_ledger_campaign
    ON publish_ledger (campaign_id, created_at);
CREATE INDEX IF NOT EXISTS publish_ledger_status
    ON publish_ledger (status, created_at);
"""


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class PublishLedger:
    """One SQLite database of publish attempts and their outcomes."""

    def __init__(self, path: str | Path = DEFAULT_LEDGER_PATH) -> None:
        self.path = resolve_project_path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.setup()

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(str(self.path), timeout=10.0)
        connection.row_factory = sqlite3.Row
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def setup(self) -> None:
        with self._connection() as connection:
            connection.executescript(_SCHEMA)

    # -- writes ---------------------------------------------------------
    def reserve(
        self,
        key: str,
        *,
        campaign_id: str,
        platform: str,
        destination: str,
        payload: Mapping[str, Any],
        approval_hash: str,
        scheduled_utc: str | None,
    ) -> bool:
        """Insert a ``pending`` row.  ``False`` means the key already exists.

        This is the only operation that decides whether a send may happen.  It
        uses the primary key, not a read-then-write check, so two callers cannot
        both believe they reserved the key.
        """
        clean = str(key or "").strip()
        if not clean:
            return False
        payload_hash = _digest(payload)
        stamp = _now()
        try:
            with self._connection() as connection:
                connection.execute(
                    """
                    INSERT INTO publish_ledger (
                        idempotency_key, campaign_id, platform, destination,
                        payload_sha256, approval_sha256, scheduled_utc,
                        status, receipt, error, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', NULL, NULL, ?, ?)
                    """,
                    (
                        clean,
                        str(campaign_id or ""),
                        str(platform or ""),
                        str(destination or ""),
                        payload_hash,
                        str(approval_hash or ""),
                        scheduled_utc,
                        stamp,
                        stamp,
                    ),
                )
        except sqlite3.IntegrityError:
            return False
        return True

    def finish(
        self,
        key: str,
        *,
        status: str,
        receipt: str | None = None,
        error: str | None = None,
    ) -> None:
        """Record the adapter outcome for a reserved key."""
        if status not in LEDGER_STATUSES or status == "pending":
            raise ValueError(f"invalid final ledger status {status!r}")
        with self._connection() as connection:
            connection.execute(
                """
                UPDATE publish_ledger
                   SET status = ?, receipt = ?, error = ?, updated_at = ?
                 WHERE idempotency_key = ?
                """,
                (status, receipt, error, _now(), str(key or "").strip()),
            )

    def reconcile(
        self,
        key: str,
        *,
        status: str,
        receipt: str | None = None,
        error: str | None = None,
    ) -> dict[str, Any] | None:
        """Resolve an ``unknown`` or ``pending`` row without sending again."""
        if status not in LEDGER_STATUSES or status == "pending":
            raise ValueError(f"invalid reconciled status {status!r}")
        with self._connection() as connection:
            row = connection.execute(
                "SELECT status FROM publish_ledger WHERE idempotency_key = ?",
                (str(key or "").strip(),),
            ).fetchone()
            if row is None:
                return None
            if row["status"] not in {"unknown", "pending"}:
                raise ValueError(
                    f"ledger key {key!r} is {row['status']!r}; only unknown/pending "
                    "rows can be reconciled"
                )
            connection.execute(
                """
                UPDATE publish_ledger
                   SET status = ?, receipt = ?, error = ?, updated_at = ?
                 WHERE idempotency_key = ?
                """,
                (status, receipt, error, _now(), str(key or "").strip()),
            )
        return self.get(key)

    # -- reads ----------------------------------------------------------
    def get(self, key: str) -> dict[str, Any] | None:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT * FROM publish_ledger WHERE idempotency_key = ?",
                (str(key or "").strip(),),
            ).fetchone()
        return dict(row) if row is not None else None

    def seen_keys(self, *, campaign_id: str | None = None) -> list[str]:
        with self._connection() as connection:
            if campaign_id is None:
                rows = connection.execute(
                    "SELECT idempotency_key FROM publish_ledger ORDER BY created_at"
                ).fetchall()
            else:
                rows = connection.execute(
                    "SELECT idempotency_key FROM publish_ledger "
                    "WHERE campaign_id = ? ORDER BY created_at",
                    (str(campaign_id),),
                ).fetchall()
        return [str(row["idempotency_key"]) for row in rows]

    def unresolved(self) -> list[dict[str, Any]]:
        """Rows a human must reconcile: a crash or timeout left them open."""
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT * FROM publish_ledger WHERE status IN ('pending','unknown') "
                "ORDER BY created_at"
            ).fetchall()
        return [dict(row) for row in rows]

    def all(self) -> list[dict[str, Any]]:
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT * FROM publish_ledger ORDER BY created_at"
            ).fetchall()
        return [dict(row) for row in rows]

    def count(self, *, status: str | None = None) -> int:
        with self._connection() as connection:
            if status is None:
                row = connection.execute(
                    "SELECT COUNT(*) AS n FROM publish_ledger"
                ).fetchone()
            else:
                row = connection.execute(
                    "SELECT COUNT(*) AS n FROM publish_ledger WHERE status = ?",
                    (status,),
                ).fetchone()
        return int(row["n"]) if row is not None else 0


def _digest(payload: Mapping[str, Any]) -> str:
    import hashlib

    encoded = json.dumps(
        dict(payload), ensure_ascii=False, sort_keys=True, default=str
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


__all__ = ["DEFAULT_LEDGER_PATH", "LEDGER_STATUSES", "PublishLedger"]
