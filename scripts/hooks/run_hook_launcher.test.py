#!/usr/bin/env python3
"""Tests for run-hook.mjs cross-platform Python launcher."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAUNCHER = HERE / "run-hook.mjs"


def main() -> None:
    node = shutil.which("node")
    if not node:
        print("run_hook_launcher.test.py: SKIP (node not found in PATH)")
        return

    with tempfile.TemporaryDirectory(prefix="ws-launcher-test-") as td:
        log_path = Path(td) / "ws-hooks.log"
        # Isolate positive cases from host PATH by pinning WS_PYTHON to the running interpreter
        base_env = dict(os.environ)
        base_env["WS_PYTHON"] = sys.executable
        base_env["WS_HOOK_LOG"] = str(log_path)

        # 1. --check-python succeeds and prints an executable path
        r = subprocess.run(
            [node, str(LAUNCHER), "--check-python"],
            env=base_env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        assert r.returncode == 0 and r.stdout.strip(), (r.returncode, r.stdout, r.stderr)

        # 2. Blocking DSH payload via launcher returns exit 2 + stderr message + logs entry
        payload = {"tool_name": "pwsh", "tool_input": {"command": "git reset --hard"}}
        r = subprocess.run(
            [node, str(LAUNCHER), "irreversible_guard.py"],
            input=json.dumps(payload),
            env=base_env,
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
            env=base_env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        assert r.returncode == 0, (r.returncode, r.stdout, r.stderr)

        # 4. Live hook log captured both invocations
        log_txt = log_path.read_text(encoding="utf-8")
        assert "irreversible_guard.py | exit=2" in log_txt, log_txt
        assert "irreversible_guard.py | exit=0" in log_txt, log_txt

        # 5. Path traversal rejected with exit 1
        r = subprocess.run(
            [node, str(LAUNCHER), "../storage/check-storage.py"],
            env=base_env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        assert r.returncode == 1 and "invalid hook script name" in r.stderr, (r.returncode, r.stderr)

        # 6. Invalid explicit WS_PYTHON fails loudly with exit 1 even when valid PYTHON is set (no silent fallback)
        bad_env = dict(os.environ)
        bad_env["PYTHON"] = sys.executable
        bad_env["WS_PYTHON"] = "nonexistent_python_binary_xyz"
        bad_env["WS_HOOK_LOG"] = "off"
        r = subprocess.run(
            [node, str(LAUNCHER), "--check-python"],
            env=bad_env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        assert r.returncode == 1 and "Python 3.10+ interpreter not found" in r.stderr, (r.returncode, r.stderr)

    print("run_hook_launcher.test.py: PASS (6 cases)")


if __name__ == "__main__":
    main()
