"""Deterministic analytics tools for the B14 Analyst.

Every number that reaches an ``AnalystResult`` is supposed to come from one of
these tools, not from the model:

* ``read_metrics`` is the same read-only SQLite reader that the MCP server in
  ``mcp/server.py`` exposes (``contentos.mcp.metrics.read_metrics``); it opens
  the file with ``mode=ro`` and ``PRAGMA query_only=ON``.
* ``load_metrics_csv`` ingests a creator-uploaded CSV from ``data/uploads`` and
  returns rows plus provenance: the file hash, byte count, row count, columns,
  campaigns, platforms and windows.  A path outside that folder, a non-CSV file
  or a malformed table is rejected.
* ``compare_metrics`` does the arithmetic with pandas: ``delta_pp`` is
  ``current - previous`` rounded to four decimals.  A rate whose denominator is
  zero or missing is skipped with a reason instead of being silently dropped.

The Analyst's sandbox (``CodeInterpreterMiddleware``) is limited to these tools
through programmatic tool calling.  It has no filesystem, network or process
access; that is proved in the test suite.
"""

from __future__ import annotations

import hashlib
import math
from pathlib import Path
from typing import TYPE_CHECKING, Any, Mapping, Sequence

from langchain_core.tools import tool

from contentos.settings import PROJECT_ROOT
from contentos.tools.errors import ToolError, fail, ok

if TYPE_CHECKING:  # pragma: no cover - typing only
    import pandas as pd

#: Uploads live in one folder so the path check is narrow, not "anywhere in the
#: project".  A CSV tool that accepted an arbitrary path could read ``.env``.
UPLOAD_ROOT = PROJECT_ROOT / "data" / "uploads"

MAX_CSV_BYTES = 2_000_000
MAX_CSV_ROWS = 5_000

REQUIRED_COLUMNS: tuple[str, ...] = (
    "campaign_id",
    "platform",
    "metric",
    "value",
    "captured_at",
    "source",
    "window_start",
    "window_end",
)

#: A rate is only meaningful with the right denominator.  The fixtures and the
#: MCP demo use impressions as the denominator for engagement, save and reach.
METRIC_DENOMINATORS: dict[str, str] = {
    "engagement_rate": "impressions",
    "save_rate": "impressions",
    "reach_rate": "impressions",
    "click_rate": "impressions",
    "comment_rate": "impressions",
    "share_rate": "impressions",
}

RATE_SUFFIX = "_rate"


def resolve_upload_path(path: str | Path) -> Path:
    """Resolve a CSV under ``data/uploads`` or raise ``ValueError``."""
    raw = Path(str(path or "")).expanduser()
    if not str(raw).strip():
        raise ValueError("path must not be empty")
    candidate = raw if raw.is_absolute() else PROJECT_ROOT / raw
    resolved = candidate.resolve()
    root = UPLOAD_ROOT.resolve()
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"CSV path is outside {UPLOAD_ROOT.as_posix()}") from exc
    if resolved.suffix.casefold() != ".csv":
        raise ValueError("only .csv files are accepted")
    return resolved


def _json_scalar(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    if hasattr(value, "item"):
        try:
            value = value.item()
        except (TypeError, ValueError):
            pass
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def _csv_problems(frame: pd.DataFrame) -> list[str]:
    import pandas as pd  # local: the tool registry must not import pandas

    missing = [column for column in REQUIRED_COLUMNS if column not in frame.columns]
    if missing:
        return [f"missing columns: {missing}"]
    if frame.empty:
        return ["the CSV has no data rows"]
    if len(frame) > MAX_CSV_ROWS:
        return [f"the CSV has {len(frame)} rows; the limit is {MAX_CSV_ROWS}"]
    problems: list[str] = []
    for index, row in frame.iterrows():
        where = f"row {index + 2}"
        for column in REQUIRED_COLUMNS:
            value = row.get(column)
            if value is None or (isinstance(value, float) and math.isnan(value)):
                problems.append(f"{where}: {column} is empty")
            elif column != "value" and not str(value).strip():
                problems.append(f"{where}: {column} is empty")
        value = pd.to_numeric(pd.Series([row.get("value")]), errors="coerce").iloc[0]
        if pd.isna(value) or not math.isfinite(float(value)) or float(value) < 0:
            problems.append(f"{where}: value must be a non-negative finite number")
        if problems and len(problems) >= 5:
            break
    duplicates = frame.duplicated(
        subset=["campaign_id", "platform", "metric", "window_start", "window_end"]
    )
    if bool(duplicates.any()):
        problems.append("duplicate campaign/platform/metric/window rows")
    return problems[:5]


def load_metrics_csv_value(path: str | Path) -> dict[str, Any]:
    """Load one uploaded CSV and return rows plus provenance."""
    import pandas as pd  # local: keep pandas out of the tool registry import

    try:
        resolved = resolve_upload_path(path)
    except ValueError as exc:
        return fail(ToolError("invalid_input", str(exc)))
    if not resolved.is_file():
        return fail(
            ToolError(
                "not_found",
                "CSV file not found",
                details={"path": _display_path(resolved)},
            )
        )
    size = resolved.stat().st_size
    if size > MAX_CSV_BYTES:
        return fail(
            ToolError(
                "invalid_input",
                f"CSV is {size} bytes; the limit is {MAX_CSV_BYTES}",
                details={"path": _display_path(resolved)},
            )
        )

    try:
        frame = pd.read_csv(resolved)
    except Exception as exc:  # pandas raises several parser types
        return fail(
            ToolError(
                "decode_error",
                f"could not parse the CSV: {type(exc).__name__}",
                details={"path": _display_path(resolved)},
            )
        )

    problems = _csv_problems(frame)
    if problems:
        return fail(
            ToolError(
                "invalid_input",
                "; ".join(problems),
                details={"path": _display_path(resolved)},
            )
        )

    frame = frame.copy()
    frame["value"] = pd.to_numeric(frame["value"], errors="coerce")
    rows: list[dict[str, Any]] = []
    for record in frame.to_dict(orient="records"):
        rows.append(
            {
                "campaign_id": str(record["campaign_id"]).strip(),
                "platform": str(record["platform"]).strip(),
                "metric": str(record["metric"]).strip(),
                "value": _json_scalar(record["value"]),
                "captured_at": str(record["captured_at"]).strip(),
                "source": str(record["source"]).strip(),
                "window_start": str(record["window_start"]).strip(),
                "window_end": str(record["window_end"]).strip(),
            }
        )

    digest = hashlib.sha256(resolved.read_bytes()).hexdigest()
    provenance = {
        "path": _display_path(resolved),
        "sha256": digest,
        "bytes": size,
        "row_count": len(rows),
        "columns": list(frame.columns),
        "campaigns": sorted({row["campaign_id"] for row in rows}),
        "platforms": sorted({row["platform"] for row in rows}),
        "windows": sorted(
            {f"{row['window_start']}..{row['window_end']}" for row in rows}
        ),
        "sources": sorted({row["source"] for row in rows}),
        "read_only": True,
        "upload": True,
    }
    return ok({"rows": rows, "count": len(rows), "provenance": provenance})


def _display_path(path: Path) -> str:
    try:
        return path.relative_to(PROJECT_ROOT).as_posix()
    except ValueError:
        return path.as_posix()


def comparison_frame(rows: Sequence[Mapping[str, Any]]) -> pd.DataFrame:
    """Validate metric rows and return a typed frame; raises ``ValueError``."""
    import pandas as pd  # local: keep pandas out of the tool registry import

    if not rows:
        raise ValueError("at least one metric row is required")
    frame = pd.DataFrame(list(rows))
    missing = [column for column in ("metric", "current", "previous") if column not in frame.columns]
    if missing:
        raise ValueError(f"metric rows are missing {missing}")
    if frame.empty:
        raise ValueError("metric rows are empty")
    if len(frame) > MAX_CSV_ROWS:
        raise ValueError(f"too many metric rows: {len(frame)} > {MAX_CSV_ROWS}")

    frame = frame.copy()
    frame["metric"] = frame["metric"].astype(str).str.strip()
    frame["current"] = pd.to_numeric(frame["current"], errors="coerce")
    frame["previous"] = pd.to_numeric(frame["previous"], errors="coerce")
    if frame["metric"].eq("").any():
        raise ValueError("every row needs a metric name")
    for column in ("current", "previous"):
        values = frame[column]
        if values.isna().any():
            raise ValueError(f"{column} must be numeric")
        if not values.map(lambda value: math.isfinite(float(value))).all():
            raise ValueError(f"{column} must be finite")
        if (values < 0).any():
            raise ValueError(f"{column} must not be negative")
    if "denominator" not in frame.columns:
        frame["denominator"] = frame["metric"].map(
            lambda metric: METRIC_DENOMINATORS.get(metric, "impressions")
        )
    else:
        frame["denominator"] = frame.apply(
            lambda row: row["denominator"]
            if row["denominator"] not in (None, "", float("nan"))
            else METRIC_DENOMINATORS.get(str(row["metric"]), "impressions"),
            axis=1,
        )
    return frame


def compare_metric_rows(
    rows: Sequence[Mapping[str, Any]],
    *,
    window: str = "",
) -> dict[str, Any]:
    """Compute per-metric deltas with pandas, skipping undefined rates."""
    try:
        frame = comparison_frame(rows)
    except (TypeError, ValueError) as exc:
        return fail(ToolError("invalid_input", str(exc)))

    comparisons: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    for record in frame.to_dict(orient="records"):
        metric = str(record["metric"])
        denominator = record.get("denominator")
        zero_or_missing = denominator in (None, "") or (
            isinstance(denominator, (int, float))
            and not isinstance(denominator, bool)
            and float(denominator) == 0
        ) or str(denominator).strip().casefold() in {"0", "0.0"}
        if str(metric).endswith(RATE_SUFFIX) and zero_or_missing:
            skipped.append(
                {
                    "metric": metric,
                    "reason": "zero or missing denominator",
                    "denominator": denominator,
                }
            )
            continue
        delta = round(float(record["current"]) - float(record["previous"]), 4)
        comparisons.append(
            {
                "metric": metric,
                "current": _json_scalar(record["current"]),
                "previous": _json_scalar(record["previous"]),
                "delta_pp": delta,
                "denominator": str(denominator),
                "unit": "pp" if str(metric).endswith(RATE_SUFFIX) else "count",
            }
        )

    return ok(
        {
            "window": window,
            "comparisons": comparisons,
            "skipped": skipped,
            "provenance": {
                "method": "pandas current - previous, rounded to 4 decimals",
                "row_count": len(frame),
                "compared": len(comparisons),
                "skipped": len(skipped),
                "read_only": True,
            },
        }
    )


@tool(parse_docstring=True)
def read_metrics(campaign_id: str, limit: int = 50) -> dict:
    """Read campaign metric rows and provenance from the read-only SQLite file.

    Use when the Analyst needs the creator's real campaign rows instead of an
    invented number.
    Do not use to write, update or delete metrics, and do not treat a row as a
    fact until its provenance is shown.

    Args:
        campaign_id: The campaign identifier, 1-100 characters.
        limit: Maximum rows to return, 1-200.
    """
    # Imported lazily: ``contentos.mcp.metrics`` imports ``contentos.tools.errors``,
    # so a module-level import here would initialise the ``contentos.tools``
    # package and try to re-enter this module while it is still loading.
    from contentos.mcp.metrics import read_metrics as _read_metrics_payload

    return _read_metrics_payload(campaign_id, limit)


@tool(parse_docstring=True)
def load_metrics_csv(path: str) -> dict:
    """Load an uploaded metrics CSV and return rows plus provenance.

    Use when the creator supplies a CSV export for a campaign.
    Do not use to read any other file type or a path outside data/uploads.

    Args:
        path: A path inside data/uploads, ending in .csv.
    """
    return load_metrics_csv_value(path)


@tool(parse_docstring=True)
def compare_metrics(rows: list[dict], window: str = "") -> dict:
    """Compute per-metric deltas with pandas and skip undefined rates.

    Use when two time windows need an exact comparison in percentage points.
    Do not use to compare different denominators or windows, and do not add a
    causal explanation to the result.

    Args:
        rows: Metric rows with metric, current, previous and an optional denominator.
        window: The shared time window, such as last 30 days vs previous 30 days.
    """
    return compare_metric_rows(rows, window=window)


__all__ = [
    "MAX_CSV_BYTES",
    "MAX_CSV_ROWS",
    "METRIC_DENOMINATORS",
    "REQUIRED_COLUMNS",
    "UPLOAD_ROOT",
    "compare_metric_rows",
    "compare_metrics",
    "comparison_frame",
    "load_metrics_csv",
    "load_metrics_csv_value",
    "read_metrics",
    "resolve_upload_path",
]
