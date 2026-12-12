"""Create or refresh the demo metrics database.

Run: python scripts/seed_metrics_db.py
The MCP server itself never writes to this file.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from contentos.mcp.metrics import (  # noqa: E402
    DEFAULT_DB_PATH,
    resolve_db_path,
    sample_metrics_rows,
    seed_metrics_db,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--path",
        default=str(DEFAULT_DB_PATH),
        help="database file to create (default: data/metrics.db)",
    )
    args = parser.parse_args(argv)
    path = seed_metrics_db(resolve_db_path(args.path), sample_metrics_rows())
    print(f"seeded {path}")
    print("campaigns: campaign-2026-01 (10 rows)")
    print("open mode: read-only in the MCP server (mode=ro + PRAGMA query_only=ON)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
