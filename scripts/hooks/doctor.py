#!/usr/bin/env python3
"""Diagnostic smoke-checker (ws-doctor) for Agent Workspace Standard hooks.

Verifies on the user's actual machine that:
  1. Python 3 runtime is working with UTF-8.
  2. Cross-platform launcher scripts/hooks/run-hook.mjs finds a real Python 3 (not Windows Store stub).
  3. Harness hook configs match scripts/hooks/hooks-manifest.json.
  4. Every safety guard actually blocks a known-bad DSH/Claude Code payload (exit 2)
     and allows a safe payload (exit 0).

Usage:
  python3 scripts/hooks/doctor.py
  python3 scripts/hooks/doctor.py --json
  python3 scripts/hooks/doctor.py --selftest
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
LAUNCHER = HERE / "run-hook.mjs"

SMOKE_CASES: list[tuple[str, dict[str, Any], int, str]] = [
    ("secret_guard.py", {"tool_name": "read", "tool_input": {"path": ".env.test"}}, 2, "read .env.test -> block"),
    ("secret_guard.py", {"tool_name": "pwsh", "tool_input": {"command": "Get-Content .env"}}, 2, "pwsh .env -> block"),
    ("secret_guard.py", {"tool_name": "bash", "tool_input": {"command": "git status"}}, 0, "bash git status -> allow"),
    ("irreversible_guard.py", {"tool_name": "pwsh", "tool_input": {"command": "git reset --hard"}}, 2, "pwsh git reset --hard -> block"),
    ("git_push_guard.py", {"tool_name": "bash", "tool_input": {"command": "git push origin main"}}, 2, "bash git push -> block"),
    ("git_add_all_guard.py", {"tool_name": "bash", "tool_input": {"command": "git add -A"}, "cwd": "/tmp/_llm-wiki"}, 2, "bash git add -A in _llm-wiki -> block"),
    ("kill_by_name_guard.py", {"tool_name": "pwsh", "tool_input": {"command": "taskkill /IM python.exe /F"}}, 2, "pwsh taskkill /IM -> block"),
    ("wake_after_reminder.py", {"cwd": "__ROOT__"}, 0, "SessionStart wake_after -> allow"),
]


def configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def run_check(root: Path, use_launcher: bool = True) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    here = root / "scripts" / "hooks"
    launcher = here / "run-hook.mjs"

    # 1. Python runtime
    checks.append({
        "name": "python_runtime",
        "ok": sys.version_info >= (3, 10),
        "detail": f"{sys.executable} (Python {sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro})",
    })

    # 2. Node launcher check
    node = shutil.which("node")
    launcher_ok = False
    if not node:
        checks.append({
            "name": "node_launcher",
            "ok": True,
            "skipped": True,
            "detail": "node not in PATH (only required for Claude Code / DeepSeek Harness)",
        })
    else:
        proc = subprocess.run(
            [node, str(launcher), "--check-python"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        launcher_ok = proc.returncode == 0 and bool(proc.stdout.strip())
        checks.append({
            "name": "node_launcher",
            "ok": launcher_ok,
            "detail": proc.stdout.strip() if launcher_ok else (proc.stderr.strip() or f"exit {proc.returncode}"),
        })

    # 3. Hook config sync check
    sync_script = here / "sync-hooks.py"
    if sync_script.is_file():
        proc = subprocess.run(
            [sys.executable, "-X", "utf8", str(sync_script), "--root", str(root), "--check"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        checks.append({
            "name": "hooks_manifest_sync",
            "ok": proc.returncode == 0,
            "detail": (proc.stdout or proc.stderr).strip(),
        })

    # 4. Smoke-test every hook (via launcher when available, otherwise direct Python)
    via_node = bool(use_launcher and node and launcher_ok)
    mode = "node-launcher" if via_node else "direct-python"
    for script_name, raw_payload, expected_rc, label in SMOKE_CASES:
        payload = {k: (str(root) if v == "__ROOT__" else v) for k, v in raw_payload.items()}
        cmd = (
            [node, str(launcher), script_name]
            if via_node and node
            else [sys.executable, "-X", "utf8", str(here / script_name)]
        )
        proc = subprocess.run(
            cmd,
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        ok = proc.returncode == expected_rc
        stderr_line = proc.stderr.strip().splitlines()[0] if proc.stderr.strip() else ""
        detail = stderr_line or ("ok" if ok else f"expected exit {expected_rc}, got {proc.returncode}")
        checks.append({
            "name": f"smoke:{script_name}:{label}",
            "ok": ok,
            "mode": mode,
            "expected_exit": expected_rc,
            "actual_exit": proc.returncode,
            "detail": detail,
        })

    overall_ok = all(c["ok"] for c in checks)
    return {"ok": overall_ok, "mode": mode, "checks": checks}


def selftest() -> int:
    report = run_check(ROOT)
    assert report["ok"], f"doctor.py --selftest failed: {json.dumps(report, ensure_ascii=False, indent=2)}"
    assert len(report["checks"]) >= len(SMOKE_CASES) + 2
    print("doctor.py --selftest: OK")
    return 0


def main() -> int:
    configure_stdio()
    parser = argparse.ArgumentParser(description="Smoke-check Agent Workspace Standard hooks installation")
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--json", action="store_true", help="Output JSON report")
    parser.add_argument("--selftest", action="store_true", help="Run built-in self-test")
    args = parser.parse_args()

    if args.selftest:
        return selftest()

    report = run_check(args.root.resolve())
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        for c in report["checks"]:
            mark = "SKIP" if c.get("skipped") else ("PASS" if c["ok"] else "FAIL")
            print(f"[{mark}] {c['name']}: {c['detail']}")
        print("RESULT:", "OK" if report["ok"] else "FAIL")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
