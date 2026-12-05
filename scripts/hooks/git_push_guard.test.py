#!/usr/bin/env python3
"""Tests for git_push_guard.py (both Antigravity and Claude Code / DeepSeek dsh protocols)."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "git_push_guard.py"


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
    # 1. Antigravity: force_ask on standard, quoted -C, env-prefixed, and git.exe push
    for cmd in (
        "git push origin main",
        'git -C "C:\\My Repo" push',
        "GIT_SSH_COMMAND='ssh -i k' git --no-pager push",
        "git.exe push",
    ):
        r = run_hook({"toolCall": {"name": "run_command", "args": {"CommandLine": cmd}}})
        assert r.returncode == 0 and json.loads(r.stdout)["decision"] == "force_ask", (cmd, r.stdout)

    # 2. Antigravity: allow git commit mentioning push
    r = run_hook({"toolCall": {"name": "run_command", "args": {"CommandLine": "git commit -m 'push docs'"}}})
    assert r.returncode == 0 and json.loads(r.stdout)["decision"] == "allow", r.stdout

    # 3. Claude Code / DeepSeek dsh: block git push with exit 2, allow git diff
    r = run_hook({"tool_name": "Bash", "tool_input": {"command": "git push"}})
    assert r.returncode == 2 and "git-push-guard" in r.stderr, (r.returncode, r.stderr)

    r = run_hook({"tool_name": "Bash", "tool_input": {"command": "git diff"}})
    assert r.returncode == 0, (r.returncode, r.stderr)

    print("git_push_guard.test.py: PASS (7 cases)")


if __name__ == "__main__":
    main()
