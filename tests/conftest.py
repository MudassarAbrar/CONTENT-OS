"""Shared test setup. Every test runs offline; no API key is required."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

# NumPy/OpenBLAS allocate one large buffer per thread.  This machine runs many
# tools and has little free memory, so a default thread pool can make importing
# numpy (and therefore every subprocess, including the MCP server) fail with
# "Memory allocation still failed".  One BLAS thread per process is enough for
# these tests and keeps the subprocess imports reliable.
for _variable in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_variable, "1")

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from contentos import llm  # noqa: E402


@pytest.fixture(autouse=True)
def _reset_model_layer_caches(monkeypatch: pytest.MonkeyPatch):
    """Clear process-wide factories so tests cannot leak settings into each other."""
    # .env enables tracing for the app, but offline unit tests must not try to
    # contact LangSmith.
    monkeypatch.setenv("LANGSMITH_TRACING", "false")
    llm.get_rate_limiter.cache_clear()
    llm._cache_for_path.cache_clear()
    yield
    llm.get_rate_limiter.cache_clear()
    llm._cache_for_path.cache_clear()
