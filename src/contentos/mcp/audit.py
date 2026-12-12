"""Metadata-only audit log for MCP calls.

One JSON line per call.  It records *how* the call behaved, never what it said:
tool name, agent, success, error category, latency, schema validity and output
size.  Arguments and returned text are deliberately absent, so a page or a
metrics row can never leak a secret into the log.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

from contentos.settings import PROJECT_ROOT

DEFAULT_AUDIT_LOG = PROJECT_ROOT / "data" / "logs" / "mcp_calls.jsonl"


@dataclass(frozen=True)
class AuditRecord:
    tool: str
    agent: str | None
    ok: bool
    error_category: str
    latency_ms: float
    schema_valid: bool
    schema_problems: tuple[str, ...] = ()
    output_chars: int = 0
    ts: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="milliseconds")
    )

    def as_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["schema_problems"] = list(self.schema_problems[:3])
        payload["latency_ms"] = round(float(self.latency_ms), 2)
        return payload


def append_audit(path: str | Path, record: AuditRecord) -> None:
    """Append one record, creating the log directory on first use."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record.as_dict(), ensure_ascii=False) + "\n")


def read_audit(path: str | Path) -> list[dict[str, Any]]:
    """Read the audit log back; a missing file is an empty log."""
    target = Path(path)
    if not target.is_file():
        return []
    records: list[dict[str, Any]] = []
    for line in target.read_text(encoding="utf-8").splitlines():
        if line.strip():
            records.append(json.loads(line))
    return records


def classify(
    *,
    payload: Any,
    error: BaseException | None,
    schema_valid: bool,
) -> str:
    """Map one call to a short, secret-free error category."""
    if error is not None:
        if isinstance(error, (TimeoutError,)) or "timeout" in type(error).__name__.casefold():
            return "timeout"
        return "transport"
    if not isinstance(payload, Mapping):
        return "schema_invalid"
    if payload.get("ok") is False:
        code = payload.get("error", {}).get("code", "unknown") if isinstance(payload.get("error"), Mapping) else "unknown"
        return f"tool_error:{code}"
    if not schema_valid:
        return "schema_invalid"
    return "ok"


def summarize(records: Iterable[Mapping[str, Any]]) -> dict[str, int]:
    """Small helper for the demo: count calls by error category."""
    counts: dict[str, int] = {}
    for record in records:
        category = str(record.get("error_category") or "unknown")
        counts[category] = counts.get(category, 0) + 1
    return dict(sorted(counts.items()))
