"""End-to-end checks for the offline smoke path. No network calls."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_smoke_script_runs_offline() -> None:
    completed = subprocess.run(
        [sys.executable, "scripts/smoke_messages.py", "--offline"],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    assert "PASS: offline reply received" in completed.stdout
    assert "SystemMessage" in completed.stdout
    assert ".content_blocks" in completed.stdout


def test_smoke_script_without_key_explains_the_problem() -> None:
    env = os.environ.copy()
    env["LLM_PROVIDER"] = "omniroute"
    env["OMNIROUTE_API_KEY"] = ""
    env["PYTHONPATH"] = str(PROJECT_ROOT / "src")
    completed = subprocess.run(
        [sys.executable, "scripts/smoke_messages.py"],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
        env=env,
    )
    assert completed.returncode == 2
    assert "OMNIROUTE_API_KEY is empty" in completed.stderr
