#!/usr/bin/env python3
"""Tests for kill_by_name_guard.py (both Antigravity and Claude Code / DeepSeek dsh protocols)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "kill_by_name_guard.py"


def run_hook(payload: dict) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env.pop("HOOK_PROTOCOL", None)
    return subprocess.run(
        [sys.executable, "-X", "utf8", str(SCRIPT)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        check=False,
    )


def main() -> None:
    # 1. Antigravity: deny pkill, killall, taskkill /IM and -IM, Stop-Process -N, pipeline Get-Process | Stop-Process, bash -c wrapper
    for cmd in (
        "pkill node",
        "sudo -u root killall chrome",
        "taskkill /IM python.exe /F",
        "taskkill -IM python.exe /F",
        "Stop-Process -N chrome -Force",
        "Get-Process chrome | Stop-Process -Force",
        'bash -c "pkill node"',
    ):
        r = run_hook({"toolCall": {"name": "run_command", "args": {"CommandLine": cmd}}})
        assert r.returncode == 0 and json.loads(r.stdout)["decision"] == "deny", (cmd, r.stdout)

    # 2. Antigravity: allow explicit PID and benign echo
    for cmd in ("kill -9 12345", "taskkill /PID 12345 /F", "Stop-Process -Id 12345", "echo pkill"):
        r = run_hook({"toolCall": {"name": "run_command", "args": {"CommandLine": cmd}}})
        assert r.returncode == 0 and json.loads(r.stdout)["decision"] == "allow", (cmd, r.stdout)

    # 3. Claude Code / DeepSeek dsh (exitcode protocol): block pkill with exit 2
    r = run_hook({"tool_name": "Bash", "tool_input": {"command": "pkill -f server.py"}})
    assert r.returncode == 2 and "kill-by-name-guard" in r.stderr, (r.returncode, r.stderr)

    print("kill_by_name_guard.test.py: PASS (12 cases)")


if __name__ == "__main__":
    main()
