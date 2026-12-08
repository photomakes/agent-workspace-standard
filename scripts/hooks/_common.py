#!/usr/bin/env python3
"""Shared stdin/stdout/protocol helpers for cross-harness Python hooks.

Supports both:
- Antigravity JSON protocol (`toolCall` input -> JSON `decision` on stdout, exit 0)
- Exit-code protocol for Claude Code / Codex / DeepSeek Harness (`dsh`)
  (`tool_name`/`tool_input` or `hook_event_name`/`session_id`/`cwd` -> reason on stderr + exit 2 on block, exit 0 on allow)
"""
from __future__ import annotations

import json
import os
import sys
from typing import Any


def configure_utf8() -> None:
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def read_payload() -> dict[str, Any]:
    configure_utf8()
    raw = sys.stdin.read()
    if not raw.strip():
        return {}
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def detect_protocol(payload: dict[str, Any]) -> str:
    env_proto = os.environ.get("HOOK_PROTOCOL", "").strip().lower()
    if env_proto in ("antigravity", "exitcode"):
        return env_proto
    if "toolCall" in payload or "workspacePaths" in payload or "lastUserInput" in payload:
        return "antigravity"
    if (
        "tool_name" in payload
        or "tool_input" in payload
        or "hook_event_name" in payload
        or "session_id" in payload
        or ("cwd" in payload and "workspacePaths" not in payload)
    ):
        return "exitcode"
    return "antigravity"


def get_normalized_action(payload: dict[str, Any]) -> tuple[str, dict[str, str]]:
    """Normalize tool calls from Antigravity / Claude Code / Codex / DeepSeek dsh.

    Returns (action_kind, fields) where action_kind is one of:
    'shell', 'read_file', 'subagent', or ''.
    """
    tc = payload.get("toolCall")
    if isinstance(tc, dict):
        name = str(tc.get("name") or "")
        args = tc.get("args") if isinstance(tc.get("args"), dict) else {}
        if name == "run_command":
            return "shell", {"command": str(args.get("CommandLine") or "")}
        if name in ("read_file", "view_file"):
            return "read_file", {"path": str(args.get("Path") or args.get("AbsolutePath") or "")}
        if name == "invoke_subagent":
            return "subagent", {"prompt": str(args.get("Prompt") or "")}
        return "", {}

    tool_name = str(payload.get("tool_name") or "").lower()
    tool_input = payload.get("tool_input") if isinstance(payload.get("tool_input"), dict) else {}
    if tool_name in ("bash", "pwsh", "powershell", "shell", "run_command", "exec", "terminal"):
        cmd = (
            tool_input.get("command")
            or tool_input.get("CommandLine")
            or tool_input.get("cmd")
            or tool_input.get("script")
            or ""
        )
        return "shell", {"command": str(cmd)}
    if tool_name in ("read", "read_file", "view_file"):
        path = tool_input.get("file_path") or tool_input.get("path") or tool_input.get("Path") or ""
        return "read_file", {"path": str(path)}
    if tool_name in ("agent", "task", "subagent", "invoke_subagent"):
        prompt = tool_input.get("prompt") or tool_input.get("Prompt") or tool_input.get("task") or ""
        return "subagent", {"prompt": str(prompt)}

    return "", {}


def allow() -> dict[str, Any]:
    return {"decision": "allow"}


def deny(reason: str) -> dict[str, Any]:
    return {"decision": "deny", "reason": reason}


def force_ask(reason: str) -> dict[str, Any]:
    return {"decision": "force_ask", "reason": reason}


def emit_decision(result: dict[str, Any], payload: dict[str, Any]) -> int:
    configure_utf8()
    proto = detect_protocol(payload)
    if proto == "exitcode":
        decision = str(result.get("decision") or "allow")
        if decision in ("deny", "force_ask"):
            reason = str(result.get("reason") or "Blocked by hook.")
            sys.stderr.write(reason + "\n")
            sys.stderr.flush()
            return 2
        return 0

    sys.stdout.write(json.dumps(result, ensure_ascii=False) + "\n")
    sys.stdout.flush()
    return 0


def norm_path(p: str) -> str:
    return p.replace("\\", "/").strip()
