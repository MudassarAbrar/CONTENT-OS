"""Shared test setup. Every test runs offline; no API key is required."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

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
