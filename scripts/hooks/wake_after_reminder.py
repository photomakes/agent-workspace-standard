#!/usr/bin/env python3
"""Hook: wake_after_reminder (SessionStart) — scans project _wiki/threads-*.md for due wake_after dates."""
from __future__ import annotations

import datetime as dt
import json
import re
import sys
from pathlib import Path
from typing import Any

from _common import configure_utf8, detect_protocol, read_payload

WAKE_RE = re.compile(r"wake_after\*{0,2}:\*{0,2}\s*~?(\d{4}-\d{2}-\d{2})", re.IGNORECASE)
HEADING_RE = re.compile(r"^#{1,4}\s+(.+)$")
TARGET_FILES = ("threads-open.md", "threads-parked.md", "threads-delegated.md")
MAX_ITEMS = 8


def collect_due(project_dir: Path, today: dt.date | None = None) -> list[tuple[dt.date, str]]:
    if today is None:
        today = dt.date.today()
    wiki_dir = project_dir / "_wiki"
    if not wiki_dir.is_dir():
        return []

    due: list[tuple[dt.date, str]] = []
    for fname in TARGET_FILES:
        fpath = wiki_dir / fname
        if not fpath.is_file():
            continue
        current_heading = fname
        in_fence = False
        for line in fpath.read_text(encoding="utf-8", errors="replace").splitlines():
            stripped = line.strip()
            if stripped.startswith("```"):
                in_fence = not in_fence
                continue
            if in_fence:
                continue
            hm = HEADING_RE.match(stripped)
            if hm:
                current_heading = hm.group(1).strip()
                continue
            if "✅" in current_heading or "~~" in current_heading or "✅" in line or "~~" in line:
                continue
            wm = WAKE_RE.search(line)
            if not wm:
                continue
            try:
                due_date = dt.date.fromisoformat(wm.group(1))
            except ValueError:
                continue
            if due_date <= today:
                due.append((due_date, f"- `{fname}` ({due_date.isoformat()}): {current_heading}"))
    return due


def resolve_project_dirs(payload: dict[str, Any]) -> list[Path]:
    dirs: list[Path] = []
    ws = payload.get("workspacePaths")
    if isinstance(ws, list):
        for w in ws:
            p = Path(str(w))
            if p.is_dir() and p not in dirs:
                dirs.append(p)
    cwd = payload.get("cwd")
    if cwd:
        p = Path(str(cwd))
        if p.is_dir() and p not in dirs:
            dirs.append(p)
    return dirs


def build_message(payload: dict[str, Any], today: dt.date | None = None) -> str:
    # In Antigravity, subagent SessionStart fires with empty lastUserInput — skip subagents.
    if "lastUserInput" in payload and not str(payload.get("lastUserInput") or "").strip():
        return ""

    all_due: list[tuple[dt.date, str]] = []
    for pdir in resolve_project_dirs(payload):
        all_due.extend(collect_due(pdir, today=today))

    if not all_due:
        return ""

    all_due.sort(key=lambda pair: pair[0])
    top_lines = [line for _, line in all_due[:MAX_ITEMS]]
    return (
        "[Будильник] Подошли сроки `wake_after` в `_wiki/` (озвучь в начале ответа):\n"
        + "\n".join(top_lines)
    )


def evaluate(payload: dict[str, Any], today: dt.date | None = None) -> dict[str, Any]:
    msg = build_message(payload, today=today)
    if not msg:
        return {}
    return {"injectSteps": [{"systemMessage": {"systemMessage": msg}}]}


if __name__ == "__main__":
    configure_utf8()
    data = read_payload()
    proto = detect_protocol(data)
    if proto == "exitcode":
        msg = build_message(data)
        if msg:
            sys.stdout.write(msg + "\n")
            sys.stdout.flush()
    else:
        sys.stdout.write(json.dumps(evaluate(data), ensure_ascii=False) + "\n")
        sys.stdout.flush()
    sys.exit(0)
