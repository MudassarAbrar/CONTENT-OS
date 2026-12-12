"""Read-only campaign metrics for the MCP server.

The server never hands a writable SQLite connection to a tool.  ``read_metrics``
opens the file with ``mode=ro`` (SQLite URI) and also sets ``PRAGMA
query_only=ON``.  A write attempt therefore fails inside SQLite, even if a future
refactor accidentally exposes one.

The database is deliberately small and boring: one ``metrics`` table, one row per
campaign/platform/metric.  Provenance travels with every read so the Analyst can
say where a number came from instead of inventing one.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any, Iterable, Mapping

from contentos.settings import PROJECT_ROOT, env_str
from contentos.tools.errors import ToolError, fail, ok

DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "metrics.db"
TABLE = "metrics"
SCHEMA_VERSION = 1
MAX_LIMIT = 200

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS metrics (
    id INTEGER PRIMARY KEY,
    campaign_id TEXT NOT NULL,
    platform TEXT NOT NULL,
    metric TEXT NOT NULL,
    value REAL NOT NULL,
    captured_at TEXT NOT NULL,
    source TEXT NOT NULL,
    window_start TEXT,
    window_end TEXT
);
CREATE INDEX IF NOT EXISTS idx_metrics_campaign ON metrics (campaign_id);
"""

_COLUMNS = (
    "campaign_id",
    "platform",
    "metric",
    "value",
    "captured_at",
    "source",
    "window_start",
    "window_end",
)

_QUERY = (
    "SELECT campaign_id, platform, metric, value, captured_at, source, "
    "window_start, window_end FROM metrics WHERE campaign_id = ? "
    "ORDER BY platform, metric LIMIT ?"
)


def resolve_db_path(path: str | Path | None = None) -> Path:
    """Resolve the metrics database, honouring ``CONTENTOS_METRICS_DB``."""
    candidate = path or env_str("CONTENTOS_METRICS_DB") or DEFAULT_DB_PATH
    resolved = Path(candidate).expanduser()
    if not resolved.is_absolute():
        resolved = PROJECT_ROOT / resolved
    return resolved.resolve()


def _display_path(path: Path) -> str:
    try:
        return path.relative_to(PROJECT_ROOT).as_posix()
    except ValueError:
        return path.as_posix()


def seed_metrics_db(
    db_path: str | Path,
    rows: Iterable[Mapping[str, Any]],
    *,
    replace: bool = True,
) -> Path:
    """Create the schema and insert rows.  Used by the seed script and tests.

    This is the only function here that opens a writable connection.  It is not
    reachable from the MCP server.
    """
    path = resolve_db_path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    prepared: list[tuple[Any, ...]] = []
    campaign_ids: set[str] = set()
    for row in rows:
        missing = [column for column in _COLUMNS if column not in row]
        if missing:
            raise ValueError(f"metric row is missing {missing}")
        campaign_ids.add(str(row["campaign_id"]))
        prepared.append(tuple(row[column] for column in _COLUMNS))

    with sqlite3.connect(path) as connection:
        connection.executescript(SCHEMA_SQL)
        connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        if replace:
            for campaign_id in sorted(campaign_ids):
                connection.execute(
                    f"DELETE FROM metrics WHERE campaign_id = ?", (campaign_id,)
                )
        connection.executemany(
            f"INSERT INTO metrics ({', '.join(_COLUMNS)}) "
            f"VALUES ({', '.join('?' for _ in _COLUMNS)})",
            prepared,
        )
        connection.commit()
    return path


def sample_metrics_rows() -> list[dict[str, Any]]:
    """Deterministic demo rows for ``campaign-2026-01``."""
    common = {
        "captured_at": "2026-12-01T09:00:00Z",
        "source": "seed:fixture-metrics-01",
        "window_start": "2026-11-01",
        "window_end": "2026-12-01",
    }
    rows = [
        ("linkedin", "impressions", 5000.0),
        ("linkedin", "clicks", 120.0),
        ("linkedin", "likes", 80.0),
        ("linkedin", "comments", 12.0),
        ("linkedin", "shares", 6.0),
        ("instagram", "impressions", 8200.0),
        ("instagram", "likes", 410.0),
        ("instagram", "saves", 95.0),
        ("instagram", "comments", 30.0),
        ("instagram", "shares", 22.0),
    ]
    return [
        {"campaign_id": "campaign-2026-01", "platform": platform, "metric": metric, "value": value, **common}
        for platform, metric, value in rows
    ]


def open_read_only(path: str | Path | None = None) -> sqlite3.Connection:
    """Open an existing database in read-only mode.

    Raises:
        FileNotFoundError: the database does not exist.
        sqlite3.Error: the URI cannot be opened read-only.
    """
    db_path = resolve_db_path(path)
    if not db_path.is_file():
        raise FileNotFoundError(str(db_path))
    connection = sqlite3.connect(f"{db_path.as_uri()}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA query_only = ON")
    return connection


def _clean_campaign_id(campaign_id: str) -> str:
    clean = (campaign_id or "").strip()
    if not clean:
        raise ValueError("campaign_id must not be empty")
    if len(clean) > 100:
        raise ValueError("campaign_id must be at most 100 characters")
    if any(character < " " for character in clean):
        raise ValueError("campaign_id must not contain control characters")
    return clean


def read_metrics(
    campaign_id: str,
    limit: int = 50,
    *,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Return rows and provenance for one campaign, or a typed error envelope."""
    try:
        clean_id = _clean_campaign_id(campaign_id)
    except ValueError as exc:
        return fail(ToolError("invalid_input", str(exc)))
    if not 1 <= limit <= MAX_LIMIT:
        return fail(
            ToolError("invalid_input", f"limit must be between 1 and {MAX_LIMIT}")
        )

    path = resolve_db_path(db_path)
    if not path.is_file():
        return fail(
            ToolError(
                "not_found",
                "metrics database not found; run scripts/seed_metrics_db.py",
                details={"database": _display_path(path)},
            )
        )

    try:
        connection = open_read_only(path)
    except sqlite3.Error as exc:
        return fail(
            ToolError(
                "database_error",
                f"could not open the metrics database: {exc}",
                details={"database": _display_path(path)},
            )
        )

    try:
        rows = [dict(row) for row in connection.execute(_QUERY, (clean_id, limit))]
        schema_version = int(
            connection.execute("PRAGMA user_version").fetchone()[0]
        )
    except sqlite3.Error as exc:
        return fail(
            ToolError(
                "database_error",
                f"could not read metrics: {exc}",
                details={"database": _display_path(path)},
            )
        )
    finally:
        connection.close()

    return ok(
        {
            "campaign_id": clean_id,
            "rows": rows,
            "count": len(rows),
            "empty": not rows,
            "provenance": {
                "database": _display_path(path),
                "table": TABLE,
                "read_only": True,
                "schema_version": schema_version,
                "query": _QUERY,
                "requested_limit": limit,
                "row_count": len(rows),
            },
        }
    )
