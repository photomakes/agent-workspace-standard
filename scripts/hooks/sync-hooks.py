#!/usr/bin/env python3
"""Generate or verify harness-specific hook configs from scripts/hooks/hooks-manifest.json.

Targets:
  - hooks.json           (Antigravity)
  - hooks/hooks.json     (Claude Code)
  - hooks/dsh-hooks.json (DeepSeek Harness via @deepseek-ai/dsh-hooks-claude-code)

Usage:
  python3 scripts/hooks/sync-hooks.py --write
  python3 scripts/hooks/sync-hooks.py --check
  python3 scripts/hooks/sync-hooks.py --selftest
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from collections import OrderedDict
from pathlib import Path
from typing import Any


def configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def render_antigravity(manifest: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    default_timeout = int(manifest.get("default_timeout", 15))
    for item in manifest["hooks"]:
        event = item["event"]
        timeout = int(item.get("timeout", default_timeout))
        handler = {
            "type": "command",
            "command": f"python3 ./scripts/hooks/{item['script']}",
            "timeout": timeout,
        }
        if event in ("PreToolUse", "PostToolUse"):
            entry: dict[str, Any] = {"hooks": [handler]}
            matcher = item.get("matchers", {}).get("antigravity")
            if matcher:
                entry = {"matcher": matcher, **entry}
            event_payload: list[dict[str, Any]] = [entry]
        else:
            # Antigravity expects a flat handler list for SessionStart / PreInvocation / Stop
            event_payload = [handler]
        out[item["id"]] = {
            "enabled": True,
            event: event_payload,
        }
    return out


def render_claude_or_dsh(manifest: dict[str, Any], target: str) -> dict[str, Any]:
    assert target in ("claude_code", "dsh")
    default_timeout = int(manifest.get("default_timeout", 15))
    events: OrderedDict[str, list[dict[str, Any]]] = OrderedDict()

    for item in manifest["hooks"]:
        event = item["event"]
        matcher = item.get("matchers", {}).get(target)
        timeout = int(item.get("timeout", default_timeout))
        handler = {
            "type": "command",
            "command": f'node "${{CLAUDE_PLUGIN_ROOT}}/scripts/hooks/run-hook.mjs" {item["script"]}',
            "timeout": timeout,
        }
        event_list = events.setdefault(event, [])
        if matcher:
            existing = next((g for g in event_list if g.get("matcher") == matcher), None)
            if existing is not None:
                existing["hooks"].append(handler)
            else:
                event_list.append({"matcher": matcher, "hooks": [handler]})
        else:
            existing = next((g for g in event_list if "matcher" not in g), None)
            if existing is not None:
                existing["hooks"].append(handler)
            else:
                event_list.append({"hooks": [handler]})

    desc = manifest.get("description", "Agent Workspace Standard hooks")
    if target == "dsh":
        desc = f"{desc} (DeepSeek Harness)"
    return {
        "description": desc,
        "hooks": dict(events),
    }


def render_all(manifest: dict[str, Any]) -> dict[str, str]:
    files = {
        "hooks.json": render_antigravity(manifest),
        "hooks/hooks.json": render_claude_or_dsh(manifest, "claude_code"),
        "hooks/dsh-hooks.json": render_claude_or_dsh(manifest, "dsh"),
    }
    return {rel: json.dumps(obj, ensure_ascii=False, indent=2) + "\n" for rel, obj in files.items()}


def run_sync(root: Path, write: bool) -> int:
    manifest_path = root / "scripts" / "hooks" / "hooks-manifest.json"
    if not manifest_path.is_file():
        print(f"ERROR: missing {manifest_path}", file=sys.stderr)
        return 1
    manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    rendered = render_all(manifest)

    drifted: list[str] = []
    for rel, content in rendered.items():
        dest = root / rel
        current = dest.read_text(encoding="utf-8-sig") if dest.is_file() else None
        if current != content:
            drifted.append(rel)
            if write:
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(content, encoding="utf-8", newline="\n")

    if write:
        if drifted:
            print("Updated: " + ", ".join(drifted))
        else:
            print("All hook configs are already up to date.")
        return 0

    if drifted:
        print("DRIFT detected in hook configs (run sync-hooks.py --write): " + ", ".join(drifted), file=sys.stderr)
        return 1
    print("OK: all 3 hook configs match scripts/hooks/hooks-manifest.json")
    return 0


def selftest() -> int:
    sample = {
        "description": "Test hooks",
        "default_timeout": 15,
        "hooks": [
            {
                "id": "ws-test-guard",
                "event": "PreToolUse",
                "script": "secret_guard.py",
                "timeout": 15,
                "matchers": {
                    "antigravity": "run_command",
                    "claude_code": "Bash",
                    "dsh": "bash|pwsh",
                },
            },
            {
                "id": "ws-test-start",
                "event": "SessionStart",
                "script": "wake_after_reminder.py",
                "timeout": 15,
                "matchers": {
                    "antigravity": None,
                    "claude_code": None,
                    "dsh": None,
                },
            },
        ],
    }
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        mpath = root / "scripts" / "hooks" / "hooks-manifest.json"
        mpath.parent.mkdir(parents=True, exist_ok=True)
        mpath.write_text(json.dumps(sample), encoding="utf-8", newline="\n")

        # 1. Fresh dir must detect drift
        assert run_sync(root, write=False) == 1, "Expected drift before --write"
        # 2. --write generates all 3 files
        assert run_sync(root, write=True) == 0, "Expected --write to succeed"
        # 3. --check now passes
        assert run_sync(root, write=False) == 0, "Expected --check to pass after --write"
        # 4. Verify DSH matcher/launcher and Antigravity flat SessionStart
        dsh_data = json.loads((root / "hooks" / "dsh-hooks.json").read_text(encoding="utf-8"))
        grp = dsh_data["hooks"]["PreToolUse"][0]
        assert grp["matcher"] == "bash|pwsh"
        assert "run-hook.mjs" in grp["hooks"][0]["command"]
        assert grp["hooks"][0]["timeout"] == 15
        ag_data = json.loads((root / "hooks.json").read_text(encoding="utf-8"))
        assert "hooks" not in ag_data["ws-test-start"]["SessionStart"][0]
        # 5. Tampering triggers drift
        (root / "hooks" / "dsh-hooks.json").write_text("{}\n", encoding="utf-8", newline="\n")
        assert run_sync(root, write=False) == 1, "Expected drift after tampering"

    print("sync-hooks.py --selftest: OK")
    return 0


def main() -> int:
    configure_stdio()
    parser = argparse.ArgumentParser(description="Sync harness hook configs from hooks-manifest.json")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--write", action="store_true", help="Write generated hook configs")
    group.add_argument("--check", action="store_true", help="Check that hook configs match manifest")
    group.add_argument("--selftest", action="store_true", help="Run built-in self-test")
    args = parser.parse_args()

    if args.selftest:
        return selftest()
    return run_sync(args.root.resolve(), write=args.write)


if __name__ == "__main__":
    sys.exit(main())
