"""Token and cost logging for model calls.

The logger writes one JSON object per model call to a local JSONL file.  It
records only metadata: role, model ID, token counts, provider-reported cost and
duration.  It never records prompts, completions, API keys, or message content,
so a log file is safe to show in a report or a viva.

B18 additions
─────────────
- ``agent_name`` tag (from ``AgentContext.agent_name``) lets the report
  attribute tokens to a stage rather than just a model tier.
- ``environment`` tag (``LANGSMITH_AGENT_ENVIRONMENT`` env var, default
  ``local``) lets the before/after report separate dev from live runs.
- ``event`` field: ``call`` (normal), ``error``, ``retry``, ``fallback``.
  The router and fallback hooks write ``retry`` / ``fallback`` / ``error``
  records with zero tokens so the before/after table can count them.
"""

from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import UUID

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.outputs import LLMResult

from contentos.settings import env_bool, env_str, resolve_project_path

DEFAULT_LOG_PATH = "data/logs/llm_calls.jsonl"


def usage_logging_enabled() -> bool:
    """Return whether model usage logging is switched on."""
    return env_bool("LLM_USAGE_LOG_ENABLED", True)


def usage_log_path() -> Path:
    """Return the resolved JSONL log path."""
    configured = env_str("LLM_USAGE_LOG_PATH", DEFAULT_LOG_PATH) or DEFAULT_LOG_PATH
    return resolve_project_path(configured)


def _agent_environment() -> str:
    """Return the deployment environment tag from .env (default ``local``)."""
    return env_str("LANGSMITH_AGENT_ENVIRONMENT", "local") or "local"


def _agent_id() -> str:
    """Return the agent/project ID tag from .env (default ``content-os``)."""
    return env_str("LANGSMITH_AGENT_ID", "content-os") or "content-os"


def _message_from_response(response: LLMResult | Any) -> Any | None:
    """Find the AIMessage inside an LLMResult or ChatResult, if there is one."""
    generations = getattr(response, "generations", None)
    if not generations:
        return None
    first = generations[0]
    if isinstance(first, (list, tuple)):
        if not first:
            return None
        first = first[0]
    return getattr(first, "message", None)


def _token_counts(response: LLMResult | Any, message: Any | None) -> dict[str, int | None]:
    usage = getattr(message, "usage_metadata", None) or {}
    input_tokens = usage.get("input_tokens")
    output_tokens = usage.get("output_tokens")
    total_tokens = usage.get("total_tokens")

    llm_output = getattr(response, "llm_output", None)
    if input_tokens is None and llm_output:
        token_usage = llm_output.get("token_usage") or {}
        input_tokens = token_usage.get("prompt_tokens")
        output_tokens = token_usage.get("completion_tokens")
        total_tokens = token_usage.get("total_tokens")

    return {
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": total_tokens,
    }


def _reported_cost(message: Any | None) -> tuple[float | None, str]:
    """Return the provider-reported cost, or ``None`` when it was not reported.

    Compatible gateways may expose cost in ``response_metadata["cost"]``. We never estimate
    a price from a hard-coded table: an unknown cost stays ``None``, which is
    honest and easy to audit.
    """
    metadata = getattr(message, "response_metadata", None) or {}
    candidates: list[Any] = [
        metadata.get("cost"),
        metadata.get("total_cost"),
    ]
    nested_usage = metadata.get("usage")
    if isinstance(nested_usage, dict):
        candidates.extend([nested_usage.get("cost"), nested_usage.get("total_cost")])
    usage_metadata = getattr(message, "usage_metadata", None) or {}
    candidates.append(usage_metadata.get("cost"))

    for candidate in candidates:
        if candidate is None:
            continue
        try:
            return float(candidate), "provider"
        except (TypeError, ValueError):
            continue
    return None, "not_reported"


class JsonlUsageLogger(BaseCallbackHandler):
    """Write one metadata-only record per chat model call.

    B18 fields added to every record
    ─────────────────────────────────
    - ``agent_name``  : from the constructor (set by ``get_model`` via policy
      role) or overridden by ``with_agent_name``.  Never from a model argument.
    - ``environment`` : ``LANGSMITH_AGENT_ENVIRONMENT`` env var.
    - ``agent_id``    : ``LANGSMITH_AGENT_ID`` env var.
    - ``event``       : ``"call"`` (default), ``"error"``, ``"retry"``,
      ``"fallback"``.
    """

    def __init__(
        self,
        *,
        role: str,
        model_id: str,
        agent_name: str | None = None,
        path: str | Path | None = None,
    ) -> None:
        super().__init__()
        self.role = role
        self.model_id = model_id
        self.agent_name = agent_name or role
        self.environment = _agent_environment()
        self.agent_id = _agent_id()
        self.path = Path(path).expanduser() if path is not None else usage_log_path()
        self._started: dict[str, float] = {}
        self._logged: set[str] = set()
        self._lock = threading.Lock()

    def with_agent_name(self, name: str) -> "JsonlUsageLogger":
        """Return a copy tagged with a specific agent/stage name."""
        clone = JsonlUsageLogger(
            role=self.role,
            model_id=self.model_id,
            agent_name=name,
            path=self.path,
        )
        return clone

    # -- callbacks ----------------------------------------------------------

    def on_chat_model_start(
        self,
        serialized: dict[str, Any],
        messages: list[list[Any]],
        *,
        run_id: UUID,
        **kwargs: Any,
    ) -> None:
        with self._lock:
            self._started[str(run_id)] = time.perf_counter()

    def on_llm_end(
        self,
        response: LLMResult,
        *,
        run_id: UUID | None = None,
        **kwargs: Any,
    ) -> None:
        self._write(response, run_id, event="call")

    def on_chat_model_end(self, response: Any, **kwargs: Any) -> None:
        # Some LangChain paths emit only on_chat_model_end; both methods may
        # fire for one call, so _write deduplicates by run_id.
        self._write(response, kwargs.get("run_id"), event="call")

    def on_llm_error(
        self,
        error: BaseException,
        *,
        run_id: UUID | None = None,
        **kwargs: Any,
    ) -> None:
        """Record a model-call error (never the exception message)."""
        key = str(run_id) if run_id is not None else f"err-{id(error)}"
        with self._lock:
            started = self._started.pop(key, None)
        duration_ms = (
            round((time.perf_counter() - started) * 1000, 1)
            if started is not None
            else None
        )
        self._append(self._base_record(event="error", duration_ms=duration_ms))

    # -- direct event writing (called by retry/fallback wrappers) ----------

    def log_retry(self, *, duration_ms: float | None = None) -> None:
        """Record that a model call was retried (called by retry middleware)."""
        self._append(self._base_record(event="retry", duration_ms=duration_ms))

    def log_fallback(self, *, duration_ms: float | None = None) -> None:
        """Record that a fallback model took over."""
        self._append(self._base_record(event="fallback", duration_ms=duration_ms))

    # -- writing ------------------------------------------------------------

    def _base_record(
        self,
        *,
        event: str = "call",
        duration_ms: float | None = None,
    ) -> dict[str, Any]:
        return {
            "ts": datetime.now(timezone.utc).isoformat(),
            "role": self.role,
            "agent_name": self.agent_name,
            "agent_id": self.agent_id,
            "environment": self.environment,
            "model": self.model_id,
            "event": event,
            "input_tokens": None,
            "output_tokens": None,
            "total_tokens": None,
            "cost_usd": None,
            "cost_source": "not_reported",
            "duration_ms": duration_ms,
        }

    def _write(self, response: Any, run_id: UUID | None, *, event: str = "call") -> None:
        key = str(run_id) if run_id is not None else f"no-run-id-{id(response)}"
        with self._lock:
            if key in self._logged:
                return
            self._logged.add(key)
            started = self._started.pop(key, None)

        # on_chat_model_end may wrap the LLMResult in another object.
        result = response
        message = _message_from_response(result)
        tokens = _token_counts(result, message)
        cost, cost_source = _reported_cost(message)
        model_name = (
            (getattr(message, "response_metadata", None) or {}).get("model_name")
            or self.model_id
        )
        duration_ms = (
            round((time.perf_counter() - started) * 1000, 1)
            if started is not None
            else None
        )

        record = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "role": self.role,
            "agent_name": self.agent_name,
            "agent_id": self.agent_id,
            "environment": self.environment,
            "model": model_name,
            "event": event,
            **tokens,
            "cost_usd": cost,
            "cost_source": cost_source,
            "duration_ms": duration_ms,
            "run_id": key,
        }
        self._append(record)

    def _append(self, record: dict[str, Any]) -> None:
        line = json.dumps(record, ensure_ascii=False, sort_keys=True)
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(line + "\n")


def read_usage_log(path: str | Path | None = None) -> list[dict[str, Any]]:
    """Read the JSONL usage log, skipping malformed lines."""
    log_path = Path(path).expanduser() if path is not None else usage_log_path()
    if not log_path.exists():
        return []
    records: list[dict[str, Any]] = []
    for line in log_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return records
