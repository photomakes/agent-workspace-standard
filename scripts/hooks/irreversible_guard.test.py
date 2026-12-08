#!/usr/bin/env python3
"""Tests for irreversible_guard.py (both Antigravity and Claude Code / DeepSeek dsh protocols)."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "irreversible_guard.py"


def run_hook(payload: dict) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-X", "utf8", str(SCRIPT)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


def main() -> None:
    # 1. Antigravity: force_ask on rm -rf, rm -r -f, git reset HEAD~1 --hard, rmdir /s /q
    for cmd in (
        "rm -rf ./build",
        "rm -r -f ./build",
        "git reset HEAD~1 --hard",
        "git clean --force",
        "rmdir /s /q dist",
    ):
        r = run_hook({"toolCall": {"name": "run_command", "args": {"CommandLine": cmd}}})
        assert r.returncode == 0 and json.loads(r.stdout)["decision"] == "force_ask", (cmd, r.stdout)

    # 2. Antigravity: allow multiline SQL DELETE with WHERE (P1 regression)
    r = run_hook({"toolCall": {"name": "run_command", "args": {"CommandLine": "psql -c \"DELETE FROM sessions\nWHERE id = 1;\""}}})
    assert r.returncode == 0 and json.loads(r.stdout)["decision"] == "allow", r.stdout

    # 3. Claude Code / DeepSeek dsh: block DROP TABLE with exit 2, allow ls
    r = run_hook({"tool_name": "Bash", "tool_input": {"command": "psql -c 'DROP TABLE users;'"}})
    assert r.returncode == 2 and "irreversible-guard" in r.stderr, (r.returncode, r.stderr)

    r = run_hook({"tool_name": "Bash", "tool_input": {"command": "ls -la"}})
    assert r.returncode == 0, (r.returncode, r.stderr)

    # 4. DeepSeek dsh Windows shell tool (pwsh): block git reset --hard with exit 2
    r = run_hook({"tool_name": "pwsh", "tool_input": {"command": "git reset --hard"}})
    assert r.returncode == 2 and "irreversible-guard" in r.stderr, (r.returncode, r.stderr)

    print("irreversible_guard.test.py: PASS (9 cases)")


if __name__ == "__main__":
    main()
