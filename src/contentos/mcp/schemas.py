"""Schema checks for MCP results and a small JSON-schema -> Pydantic helper.

Two different questions are answered here:

1. **Did the tool return a valid payload?**  The audit log records this.  It is
   not a business judgement; it catches a broken adapter, a missing key or a
   count that disagrees with the rows.
2. **What arguments does the model see?**  ``model_from_input_schema`` converts
   the MCP tool's JSON Schema into a Pydantic model so a LangChain
   ``StructuredTool`` can validate arguments before the call leaves the process.

The checks reuse the B05 output checks for ``search_topic`` and ``fetch_source``
so there is one definition of a healthy tool result, not two.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from pydantic import ConfigDict, Field, create_model

from contentos.tools.errors import ErrorCode
from contentos.tools.output_checks import check_tool_output

_JSON_TYPES: dict[str, Any] = {
    "string": str,
    "integer": int,
    "number": float,
    "boolean": bool,
    "object": dict,
    "array": list,
}


@dataclass(frozen=True)
class SchemaCheck:
    """Outcome of checking one tool payload."""

    valid: bool
    problems: tuple[str, ...] = ()


def _python_type(spec: Mapping[str, Any]) -> Any:
    if "anyOf" in spec and isinstance(spec["anyOf"], list):
        options = [item for item in spec["anyOf"] if item.get("type") != "null"]
        nullable = len(options) != len(spec["anyOf"])
        py_type = _python_type(options[0]) if len(options) == 1 else Any
        return py_type | None if nullable else py_type
    if spec.get("type") == "null":
        return type(None)
    return _JSON_TYPES.get(str(spec.get("type")), Any)


def model_from_input_schema(tool_name: str, schema: Mapping[str, Any]) -> type:
    """Build a Pydantic model that mirrors a simple MCP input schema."""
    required = set(schema.get("required") or ())
    properties = schema.get("properties") or {}
    fields: dict[str, tuple[Any, Any]] = {}
    for name, spec in properties.items():
        if not isinstance(spec, Mapping):
            spec = {}
        py_type = _python_type(spec)
        default = ... if name in required else spec.get("default", None)
        description = str(spec.get("description") or "") or None
        fields[name] = (py_type, Field(default, description=description))
    return create_model(
        f"{tool_name}_arguments",
        __config__=ConfigDict(extra="forbid"),
        **fields,
    )


def _envelope_problems(payload: Any) -> list[str]:
    if not isinstance(payload, Mapping):
        return ["result is not a JSON object"]
    if not isinstance(payload.get("ok"), bool):
        return ["result has no boolean 'ok'"]
    if payload["ok"]:
        if not isinstance(payload.get("data"), Mapping):
            return ["successful result has no data object"]
        return []
    error = payload.get("error")
    if not isinstance(error, Mapping):
        return ["failed result has no error object"]
    problems: list[str] = []
    if error.get("code") not in set(ErrorCode.__args__):  # type: ignore[attr-defined]
        problems.append(f"unknown error code {error.get('code')!r}")
    if not str(error.get("message") or "").strip():
        problems.append("error has no message")
    if not isinstance(error.get("retryable"), bool):
        problems.append("error has no boolean retryable")
    return problems


def _read_metrics_problems(payload: Mapping[str, Any], args: Mapping[str, Any]) -> list[str]:
    data = payload["data"]
    rows = data.get("rows")
    if not isinstance(rows, list):
        return ["rows is not a list"]
    problems: list[str] = []
    if data.get("campaign_id") != str(args.get("campaign_id", "")).strip():
        problems.append("campaign_id does not match the request")
    if data.get("count") != len(rows):
        problems.append("count does not match len(rows)")
    if data.get("empty") is not (len(rows) == 0):
        problems.append("empty flag contradicts the rows")
    provenance = data.get("provenance")
    if not isinstance(provenance, Mapping):
        problems.append("provenance is missing")
    else:
        if provenance.get("read_only") is not True:
            problems.append("provenance does not confirm read_only")
        if provenance.get("table") != "metrics":
            problems.append("provenance names the wrong table")
        if not str(provenance.get("database") or "").strip():
            problems.append("provenance has no database")
        if provenance.get("row_count") != len(rows):
            problems.append("provenance row_count does not match")
    for index, row in enumerate(rows):
        if not isinstance(row, Mapping):
            problems.append(f"row {index} is not an object")
            continue
        missing = [
            key
            for key in ("campaign_id", "platform", "metric", "value", "captured_at", "source")
            if key not in row
        ]
        if missing:
            problems.append(f"row {index} is missing {missing}")
    return problems


def validate_tool_result(
    tool_name: str,
    args: Mapping[str, Any],
    payload: Any,
) -> SchemaCheck:
    """Return whether one payload matches the contract for ``tool_name``."""
    try:
        envelope = _envelope_problems(payload)
        if envelope:
            return SchemaCheck(False, tuple(envelope))
        assert isinstance(payload, Mapping)
        if not payload["ok"]:
            return SchemaCheck(True)

        if tool_name in {"search_topic", "fetch_source"}:
            checks = check_tool_output(tool_name, args, payload)
            problems = tuple(
                f"{check.name}: {check.detail}" for check in checks if not check.passed
            )
            return SchemaCheck(not problems, problems)

        if tool_name == "read_metrics":
            problems = tuple(_read_metrics_problems(payload, args))
            return SchemaCheck(not problems, problems)

        return SchemaCheck(False, (f"no schema registered for {tool_name!r}",))
    except Exception as exc:  # a broken check must never crash the adapter
        return SchemaCheck(False, (f"schema check raised {type(exc).__name__}: {exc}",))
