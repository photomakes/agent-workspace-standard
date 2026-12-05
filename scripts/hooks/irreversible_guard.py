#!/usr/bin/env python3
"""Hook: irreversible_guard — stops destructive shell/git/SQL operations."""
from __future__ import annotations

import re
import sys
from typing import Any

from _common import allow, emit_decision, force_ask, get_normalized_action, read_payload

PATTERNS = [
    (
        re.compile(
            r"\brm\b(?=[^\n;|&]*(?:-[a-zA-Z]*r|--recursive))(?=[^\n;|&]*(?:-[a-zA-Z]*f|--force))",
            re.IGNORECASE,
        ),
        "рекурсивное принудительное удаление (rm -rf)",
    ),
    (
        re.compile(
            r"\b(?:Remove-Item|ri|del|rm)\b(?=[^\n;|&]*-Rec(?:urse)?)(?=[^\n;|&]*-Fo(?:rce)?)",
            re.IGNORECASE,
        ),
        "рекурсивное принудительное удаление (Remove-Item -Recurse -Force)",
    ),
    (
        re.compile(r"\b(?:rmdir|rd)\b(?=[^\n;|&]*/s\b)(?=[^\n;|&]*/q\b)", re.IGNORECASE),
        "рекурсивное удаление папки (rmdir /s /q)",
    ),
    (
        re.compile(r"\bgit(?:\.exe)?\b[^\n;|&]*\breset\b[^\n;|&]*--hard\b", re.IGNORECASE),
        "жёсткий сброс git (git reset --hard)",
    ),
    (
        re.compile(r"\bgit(?:\.exe)?\b[^\n;|&]*\bclean\b[^\n;|&]*(?:-[a-zA-Z]*f|--force)", re.IGNORECASE),
        "удаление неотслеживаемых файлов (git clean -f)",
    ),
    (
        re.compile(r"\b(DROP\s+(TABLE|DATABASE|SCHEMA)|TRUNCATE\s+TABLE)\b", re.IGNORECASE),
        "необратимая SQL-операция DROP/TRUNCATE",
    ),
    (
        re.compile(r"\bDELETE\s+FROM\s+[`\"'\w.]+(?![^;]*\bWHERE\b)", re.IGNORECASE | re.DOTALL),
        "SQL DELETE FROM без условия WHERE",
    ),
]


def evaluate(payload: dict[str, Any]) -> dict[str, Any]:
    action, fields = get_normalized_action(payload)
    if action != "shell":
        return allow()
    cmd = fields.get("command", "")
    for pat, label in PATTERNS:
        if pat.search(cmd):
            return force_ask(
                f"irreversible-guard: обнаружена потенциально необратимая операция — {label}. Подтверди выполнение."
            )
    return allow()


if __name__ == "__main__":
    data = read_payload()
    sys.exit(emit_decision(evaluate(data), data))
