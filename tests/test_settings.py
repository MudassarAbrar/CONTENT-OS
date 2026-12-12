from __future__ import annotations

from pathlib import Path

import pytest

from contentos.settings import env_bool, env_float, env_int, env_str, resolve_project_path


def test_env_str_treats_blank_as_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CONTENTOS_TEST_VALUE", "   ")
    assert env_str("CONTENTOS_TEST_VALUE", "fallback") == "fallback"
    monkeypatch.setenv("CONTENTOS_TEST_VALUE", "  hello  ")
    assert env_str("CONTENTOS_TEST_VALUE") == "hello"


def test_env_bool_parses_known_values(monkeypatch: pytest.MonkeyPatch) -> None:
    for raw, expected in [("true", True), ("YES", True), ("1", True), ("off", False)]:
        monkeypatch.setenv("CONTENTOS_TEST_FLAG", raw)
        assert env_bool("CONTENTOS_TEST_FLAG", not expected) is expected


def test_env_bool_rejects_typo(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CONTENTOS_TEST_FLAG", "tru")
    with pytest.raises(ValueError, match="must be a boolean"):
        env_bool("CONTENTOS_TEST_FLAG")


def test_env_numbers(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CONTENTOS_TEST_FLOAT", "0.25")
    monkeypatch.setenv("CONTENTOS_TEST_INT", "7")
    assert env_float("CONTENTOS_TEST_FLOAT", 1.0) == 0.25
    assert env_int("CONTENTOS_TEST_INT", 1) == 7
    with pytest.raises(ValueError, match="must be an integer"):
        monkeypatch.setenv("CONTENTOS_TEST_INT", "seven")
        env_int("CONTENTOS_TEST_INT", 1)


def test_relative_paths_resolve_from_project_root() -> None:
    resolved = resolve_project_path("data/example.txt")
    assert resolved.is_absolute()
    assert resolved.as_posix().endswith("data/example.txt")
    absolute = Path.cwd() / "already-absolute.txt"
    assert resolve_project_path(absolute) == absolute
