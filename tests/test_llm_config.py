from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from langchain_openai import ChatOpenAI
from langchain_openrouter import ChatOpenRouter

from contentos import llm
from contentos.dev_cache import SQLiteCache

PROJECT_ROOT = Path(__file__).resolve().parents[1]

STRONG = "meta/muse-ember-1.1:free"
CHEAP = "liquid/lfm-3-1.7b:free"
JUDGE = "google/gemma-4-26b-a4b-it:free"
FALLBACK = "nvidia/nemotron-3.5-lightning:free"
VISION = "nvidia/nemotron-3.5-super-vl:free"


def configure(monkeypatch: pytest.MonkeyPatch, **overrides: str) -> None:
    values = {
        "LLM_PROVIDER": "omniroute",
        "OMNIROUTE_BASE_URL": "http://localhost:20128/v1",
        "OMNIROUTE_API_KEY": "omniroute-test-only",
        "OPENROUTER_API_KEY": "sk-or-v1-test-only",
        "MODEL_STRONG": STRONG,
        "MODEL_CHEAP": CHEAP,
        "MODEL_JUDGE": JUDGE,
        "MODEL_FALLBACK": FALLBACK,
        "MODEL_VISION": VISION,
        "LLM_REQUESTS_PER_SECOND": "100",
        "LLM_CACHE_ENABLED": "false",
        "LLM_USAGE_LOG_ENABLED": "false",
        "LLM_MAX_RETRIES": "0",
        "LLM_TIMEOUT_SECONDS": "5",
    }
    values.update(overrides)
    for key, value in values.items():
        monkeypatch.setenv(key, value)


def test_configured_models_reads_all_roles(monkeypatch: pytest.MonkeyPatch) -> None:
    configure(monkeypatch)
    models = llm.configured_models()
    assert models == {
        "strong": STRONG,
        "cheap": CHEAP,
        "judge": JUDGE,
        "fallback": FALLBACK,
        "vision": VISION,
    }


def test_missing_model_id_gives_actionable_error(monkeypatch: pytest.MonkeyPatch) -> None:
    configure(monkeypatch, MODEL_CHEAP="")
    with pytest.raises(llm.ConfigurationError, match="MODEL_CHEAP is not set"):
        llm.model_id_for("cheap")


def test_unknown_role_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    configure(monkeypatch)
    with pytest.raises(ValueError, match="Unknown model role"):
        llm.model_id_for("writer")  # type: ignore[arg-type]


def test_judge_must_differ_from_strong(monkeypatch: pytest.MonkeyPatch) -> None:
    configure(monkeypatch, MODEL_JUDGE=f"  {STRONG.upper()}  ")
    with pytest.raises(llm.ConfigurationError, match="MODEL_JUDGE must differ"):
        llm.validate_model_config()
    with pytest.raises(llm.ConfigurationError, match="MODEL_JUDGE must differ"):
        llm.get_model("cheap")


def test_judge_differing_only_by_case_is_still_rejected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    configure(monkeypatch, MODEL_JUDGE=STRONG.upper())
    with pytest.raises(llm.ConfigurationError, match="MODEL_JUDGE must differ"):
        llm.validate_model_config()


def test_require_all_reports_every_missing_setting(monkeypatch: pytest.MonkeyPatch) -> None:
    configure(monkeypatch, MODEL_FALLBACK="", MODEL_VISION="")
    with pytest.raises(llm.ConfigurationError) as excinfo:
        llm.validate_model_config(require_all=True)
    message = str(excinfo.value)
    assert "MODEL_FALLBACK" in message
    assert "MODEL_VISION" in message


def test_get_model_builds_omniroute_chat_model_offline(monkeypatch: pytest.MonkeyPatch) -> None:
    configure(monkeypatch)
    model = llm.get_model("cheap")

    assert isinstance(model, ChatOpenAI)
    assert model.model_name == CHEAP
    assert model.openai_api_base == "http://localhost:20128/v1"
    assert model.temperature == 0.0
    assert model.rate_limiter is llm.get_rate_limiter()
    assert model.cache in (None, False)
    assert "contentos:cheap" in (model.tags or [])
    assert model.callbacks in (None, [])


def test_get_model_requires_the_selected_gateway_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    configure(monkeypatch, OMNIROUTE_API_KEY="")
    with pytest.raises(llm.ConfigurationError, match="OMNIROUTE_API_KEY is empty"):
        llm.get_model("cheap")


def test_get_model_keeps_explicit_openrouter_compatibility(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    configure(monkeypatch, LLM_PROVIDER="openrouter")
    model = llm.get_model("cheap")

    assert isinstance(model, ChatOpenRouter)
    assert model.model_name == CHEAP


def test_get_model_attaches_usage_logger(monkeypatch: pytest.MonkeyPatch) -> None:
    configure(monkeypatch, LLM_USAGE_LOG_ENABLED="true")
    model = llm.get_model("judge")
    callbacks = model.callbacks or []
    assert len(callbacks) == 1
    logger = callbacks[0]
    assert logger.role == "judge"  # type: ignore[attr-defined]
    assert logger.model_id == JUDGE  # type: ignore[attr-defined]


def test_get_model_uses_sqlite_cache_when_enabled(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cache_path = tmp_path / "nested" / "cache.sqlite3"
    configure(
        monkeypatch,
        LLM_CACHE_ENABLED="true",
        LLM_CACHE_PATH=str(cache_path),
    )
    model = llm.get_model("strong")

    assert isinstance(model.cache, SQLiteCache)
    assert Path(model.cache.path) == cache_path  # type: ignore[union-attr]
    assert cache_path.exists()


def test_get_model_can_override_temperature_and_max_tokens(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    configure(monkeypatch)
    model = llm.get_model("strong", temperature=0.65, max_tokens=321)
    assert model.temperature == 0.65
    assert model.max_tokens == 321


def test_rate_limiter_requires_positive_rate(monkeypatch: pytest.MonkeyPatch) -> None:
    configure(monkeypatch, LLM_REQUESTS_PER_SECOND="0")
    with pytest.raises(llm.ConfigurationError, match="greater than zero"):
        llm.get_rate_limiter()


def test_rate_limiter_is_shared_across_roles(monkeypatch: pytest.MonkeyPatch) -> None:
    configure(monkeypatch, LLM_REQUESTS_PER_SECOND="2.5")
    cheap = llm.get_model("cheap")
    strong = llm.get_model("strong")
    assert cheap.rate_limiter is strong.rate_limiter
    assert cheap.rate_limiter is llm.get_rate_limiter()
    assert llm.get_rate_limiter().requests_per_second == 2.5


def test_cli_check_prints_roles(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    configure(monkeypatch)
    assert llm.main(["--check"]) == 0
    output = capsys.readouterr().out
    assert "MODEL_STRONG" in output
    assert STRONG in output


def test_cli_refuses_to_start_when_judge_equals_strong(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    configure(monkeypatch, MODEL_JUDGE=STRONG)
    assert llm.main(["--check"]) == 2
    error = capsys.readouterr().err
    assert "CONFIG ERROR" in error
    assert "MODEL_JUDGE must differ" in error


def test_module_startup_refuses_equal_judge_in_a_fresh_process() -> None:
    env = os.environ.copy()
    env.update(
        {
            "MODEL_STRONG": STRONG,
            "MODEL_JUDGE": STRONG,
            "LLM_PROVIDER": "omniroute",
            "OMNIROUTE_API_KEY": "omniroute-test-only",
            "OPENROUTER_API_KEY": "sk-or-v1-test-only",
            "PYTHONPATH": str(PROJECT_ROOT / "src"),
        }
    )
    completed = subprocess.run(
        [sys.executable, "-m", "contentos.llm", "--check"],
        cwd=PROJECT_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert completed.returncode == 2
    assert "MODEL_JUDGE must differ" in completed.stderr
