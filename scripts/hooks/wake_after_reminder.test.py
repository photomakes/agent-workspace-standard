#!/usr/bin/env python3
"""Tests for wake_after_reminder.py (both Antigravity and Claude Code / DeepSeek dsh protocols)."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "wake_after_reminder.py"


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
    with tempfile.TemporaryDirectory() as tmp:
        proj = Path(tmp)
        wiki = proj / "_wiki"
        wiki.mkdir()
        (wiki / "threads-parked.md").write_text(
            "# Parked\n\n"
            "## §1 Просроченная задача\n"
            "- wake_after: 2020-01-01\n\n"
            "## §2 Будущая задача\n"
            "- wake_after: 2099-01-01\n",
            encoding="utf-8",
            newline="\n",
        )

        # 1. Antigravity: injects reminder for overdue item, ignores future
        r = run_hook({"workspacePaths": [str(proj)], "lastUserInput": "Привет"})
        assert r.returncode == 0
        out = json.loads(r.stdout)
        msg = out["injectSteps"][0]["systemMessage"]["systemMessage"]
        assert "Просроченная задача" in msg and "Будущая задача" not in msg, msg

        # 2. Antigravity: skips subagents (empty lastUserInput)
        r = run_hook({"workspacePaths": [str(proj)], "lastUserInput": ""})
        assert r.returncode == 0 and json.loads(r.stdout) == {}, r.stdout

        # 3. Auto-detected Claude Code / DeepSeek dsh SessionStart (NO HOOK_PROTOCOL env needed!)
        r = run_hook({"cwd": str(proj), "hook_event_name": "SessionStart", "session_id": "abc"})
        assert r.returncode == 0 and "Просроченная задача" in r.stdout and "injectSteps" not in r.stdout, r.stdout

    print("wake_after_reminder.test.py: PASS (3 cases)")


if __name__ == "__main__":
    main()
