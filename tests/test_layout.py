from __future__ import annotations

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PACKAGE = PROJECT_ROOT / "src" / "contentos"


def test_required_package_directories_exist() -> None:
    for name in [
        "agents",
        "graph",
        "tools",
        "evals",
        "memory",
        "rag",
        "mcp",
        "ui",
        "prompts",
        "profiles",
    ]:
        assert (PACKAGE / name).is_dir(), f"missing src/contentos/{name}"
        assert (PACKAGE / name / "__init__.py").is_file(), f"missing {name}/__init__.py"


def test_root_files_exist() -> None:
    for name in [".env.example", ".gitignore", "pyproject.toml", "PROGRESS.md"]:
        assert (PROJECT_ROOT / name).is_file(), f"missing {name}"


def test_data_and_test_directories_exist() -> None:
    assert (PROJECT_ROOT / "tests").is_dir()
    assert (PROJECT_ROOT / "data").is_dir()
    assert (PROJECT_ROOT / "data" / "cache" / ".gitkeep").is_file()
    assert (PROJECT_ROOT / "data" / "logs" / ".gitkeep").is_file()


def test_scripts_exist() -> None:
    assert (PROJECT_ROOT / "scripts" / "list_models.py").is_file()
    assert (PROJECT_ROOT / "scripts" / "smoke_messages.py").is_file()


def test_lab_files_exist() -> None:
    assert (PROJECT_ROOT / "labs" / "agent_loop.py").is_file()
    assert (PROJECT_ROOT / "labs" / "NOTES.md").is_file()
