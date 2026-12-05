#!/usr/bin/env python3
"""Tests for git_add_all_guard.py (both Antigravity and Claude Code / DeepSeek dsh protocols)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "git_add_all_guard.py"


def run_hook(payload: dict, extra_env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env.pop("HOOK_PROTOCOL", None)
    env.pop("GIT_ADD_GUARD_REPOS", None)
    if extra_env:
        env.update(extra_env)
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
    # 1. Antigravity: deny git add -A, relative -C ., quoted ".", cd chain, and git commit -am in _llm-wiki
    for payload in (
        {"toolCall": {"name": "run_command", "args": {"CommandLine": "git -C /ws/_llm-wiki add -A"}}},
        {"cwd": "/ws/_llm-wiki", "toolCall": {"name": "run_command", "args": {"CommandLine": "git -C . add -A"}}},
        {"cwd": "/ws/_llm-wiki", "toolCall": {"name": "run_command", "args": {"CommandLine": 'git add "."'}}},
        {"cwd": "/ws", "toolCall": {"name": "run_command", "args": {"CommandLine": "cd _llm-wiki && git add ./"}}},
        {"cwd": "/ws/_llm-wiki", "toolCall": {"name": "run_command", "args": {"CommandLine": "git commit -am123"}}},
    ):
        r = run_hook(payload)
        assert r.returncode == 0 and json.loads(r.stdout)["decision"] == "deny", (payload, r.stdout)

    # 2. Antigravity: allow named git add, commit message with ; and -A, and multi-root non-protected cwd
    for payload in (
        {"cwd": "/ws/_llm-wiki", "toolCall": {"name": "run_command", "args": {"CommandLine": "git add wiki/index.md"}}},
        {"cwd": "/ws/_llm-wiki", "toolCall": {"name": "run_command", "args": {"CommandLine": 'git commit -m "ban; git add -A"'}}},
        {
            "cwd": "/ws/my-app",
            "workspacePaths": ["/ws/my-app", "/ws/_llm-wiki"],
            "toolCall": {"name": "run_command", "args": {"CommandLine": "git add ."}},
        },
    ):
        r = run_hook(payload)
        assert r.returncode == 0 and json.loads(r.stdout)["decision"] == "allow", (payload, r.stdout)

    # 3. Protect all repos when GIT_ADD_GUARD_REPOS=*
    r = run_hook(
        {"cwd": "/ws/my-app", "toolCall": {"name": "run_command", "args": {"CommandLine": "git add ."}}},
        extra_env={"GIT_ADD_GUARD_REPOS": "*"},
    )
    assert r.returncode == 0 and json.loads(r.stdout)["decision"] == "deny", r.stdout

    # 4. Claude Code / DeepSeek dsh (exitcode protocol): block with exit 2
    r = run_hook({"cwd": "/ws/_llm-wiki", "tool_name": "Bash", "tool_input": {"command": "git add ."}})
    assert r.returncode == 2 and "git-add-all-guard" in r.stderr, (r.returncode, r.stderr)

    print("git_add_all_guard.test.py: PASS (10 cases)")


if __name__ == "__main__":
    main()
