#!/usr/bin/env python3
"""Tests for secret_guard.py (both Antigravity and Claude Code / DeepSeek dsh protocols)."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "secret_guard.py"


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
    # 1. Antigravity: deny reading .env (read_file & view_file), allow .env.example and id_ed25519.pub
    r = run_hook({"toolCall": {"name": "read_file", "args": {"Path": "/repo/.env"}}})
    assert r.returncode == 0 and json.loads(r.stdout)["decision"] == "deny", r.stdout

    r = run_hook({"toolCall": {"name": "view_file", "args": {"AbsolutePath": "/repo/.env"}}})
    assert r.returncode == 0 and json.loads(r.stdout)["decision"] == "deny", r.stdout

    r = run_hook({"toolCall": {"name": "read_file", "args": {"Path": "/repo/.env.example"}}})
    assert r.returncode == 0 and json.loads(r.stdout)["decision"] == "allow", r.stdout

    r = run_hook({"toolCall": {"name": "read_file", "args": {"Path": "/home/user/.ssh/id_ed25519.pub"}}})
    assert r.returncode == 0 and json.loads(r.stdout)["decision"] == "allow", r.stdout

    # 2. Compound command bypass MUST be blocked (P0 regression)
    r = run_hook({"toolCall": {"name": "run_command", "args": {"CommandLine": "ls .secrets && cat .secrets/key"}}})
    assert r.returncode == 0 and json.loads(r.stdout)["decision"] == "deny", r.stdout

    r = run_hook({"toolCall": {"name": "run_command", "args": {"CommandLine": "printenv # .Length"}}})
    assert r.returncode == 0 and json.loads(r.stdout)["decision"] == "deny", r.stdout

    # 3. Benign `ls env` must NOT be falsely blocked (P1 regression)
    r = run_hook({"toolCall": {"name": "run_command", "args": {"CommandLine": "ls env"}}})
    assert r.returncode == 0 and json.loads(r.stdout)["decision"] == "allow", r.stdout

    # 4. Raw PowerShell secret expression must be blocked, .Length allowed
    r = run_hook({"toolCall": {"name": "run_command", "args": {"CommandLine": "$env:API_KEY"}}})
    assert r.returncode == 0 and json.loads(r.stdout)["decision"] == "deny", r.stdout

    r = run_hook({"toolCall": {"name": "run_command", "args": {"CommandLine": "$env:API_KEY.Length"}}})
    assert r.returncode == 0 and json.loads(r.stdout)["decision"] == "allow", r.stdout

    # 5. Raw token in subagent prompt
    r = run_hook({"toolCall": {"name": "invoke_subagent", "args": {"Prompt": "Use token sk-1234567890abcdefghij1234"}}})
    assert r.returncode == 0 and json.loads(r.stdout)["decision"] == "deny", r.stdout

    # 6. Claude Code / DeepSeek dsh (exitcode protocol): block printenv with exit 2, allow git status
    r = run_hook({"tool_name": "Bash", "tool_input": {"command": "printenv"}})
    assert r.returncode == 2 and "secret-guard" in r.stderr, (r.returncode, r.stderr)

    r = run_hook({"tool_name": "Bash", "tool_input": {"command": "git status"}})
    assert r.returncode == 0, (r.returncode, r.stderr)

    # 7. DeepSeek dsh lowercase tools (pwsh, read, subagent)
    r = run_hook({"tool_name": "pwsh", "tool_input": {"command": "Get-Content .env"}})
    assert r.returncode == 2 and "secret-guard" in r.stderr, (r.returncode, r.stderr)

    r = run_hook({"tool_name": "read", "tool_input": {"path": ".env.local"}})
    assert r.returncode == 2 and "secret-guard" in r.stderr, (r.returncode, r.stderr)

    r = run_hook({"tool_name": "subagent", "tool_input": {"task": "Use token ghp_1234567890abcdefghij1234"}})
    assert r.returncode == 2 and "secret-guard" in r.stderr, (r.returncode, r.stderr)

    print("secret_guard.test.py: PASS (15 cases)")


if __name__ == "__main__":
    main()
