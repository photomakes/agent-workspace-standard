#!/usr/bin/env python3
"""Tests for run-hook.mjs cross-platform Python launcher."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAUNCHER = HERE / "run-hook.mjs"


def main() -> None:
    node = shutil.which("node")
    if not node:
        print("run_hook_launcher.test.py: SKIP (node not found in PATH)")
        return

    # 1. --check-python succeeds and prints an executable path
    r = subprocess.run(
        [node, str(LAUNCHER), "--check-python"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    assert r.returncode == 0 and r.stdout.strip(), (r.returncode, r.stdout, r.stderr)

    # 2. Blocking DSH payload via launcher returns exit 2 + stderr message
    payload = {"tool_name": "pwsh", "tool_input": {"command": "git reset --hard"}}
    r = subprocess.run(
        [node, str(LAUNCHER), "irreversible_guard.py"],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    assert r.returncode == 2 and "irreversible-guard" in r.stderr, (r.returncode, r.stdout, r.stderr)

    # 3. Safe DSH payload returns exit 0
    safe_payload = {"tool_name": "pwsh", "tool_input": {"command": "git status"}}
    r = subprocess.run(
        [node, str(LAUNCHER), "irreversible_guard.py"],
        input=json.dumps(safe_payload),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    assert r.returncode == 0, (r.returncode, r.stdout, r.stderr)

    # 4. Path traversal rejected with exit 1
    r = subprocess.run(
        [node, str(LAUNCHER), "../storage/check-storage.py"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    assert r.returncode == 1 and "invalid hook script name" in r.stderr, (r.returncode, r.stderr)

    # 5. Missing Python (empty PATH + bogus WS_PYTHON) fails loudly with exit 1
    env = {k: v for k, v in os.environ.items() if k.upper() not in ("PATH", "PYTHON", "WS_PYTHON")}
    env["PATH"] = ""
    env["WS_PYTHON"] = "nonexistent_python_binary_xyz"
    r = subprocess.run(
        [node, str(LAUNCHER), "--check-python"],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    assert r.returncode == 1 and "Python 3.10+ interpreter not found" in r.stderr, (r.returncode, r.stderr)

    print("run_hook_launcher.test.py: PASS (5 cases)")


if __name__ == "__main__":
    main()
