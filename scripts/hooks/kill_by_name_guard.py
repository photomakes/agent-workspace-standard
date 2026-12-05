#!/usr/bin/env python3
"""Hook: kill_by_name_guard — blocks killing processes by image/name; requires explicit PID."""
from __future__ import annotations

import re
import sys
from typing import Any

from _common import allow, deny, emit_decision, get_normalized_action, read_payload

# Check both direct commands and shell wrappers (bash -c "...", powershell -Command "...", cmd /c "...")
PATTERNS = [
    re.compile(r"\btaskkill(?:\.exe)?\b[^\n;&|]*(?:[/-]IM\b|[/-]FI\b[^\n;&|]*IMAGENAME)", re.IGNORECASE),
    re.compile(r"\b(?:Stop-Process|spps|kill)\b[^\n;&|]*-N(?:a(?:me?)?)?\b", re.IGNORECASE),
    re.compile(r"\b(?:Get-Process|gps|ps)\b[^\n;&]*\|\s*(?:Stop-Process|spps|kill)\b", re.IGNORECASE),
    re.compile(r"\bwmic\b[^\n;&|]*\bprocess\b[^\n;&|]*\bwhere\b[^\n;&|]*\b(?:delete|terminate)\b", re.IGNORECASE),
    re.compile(r"(?:^|[;&|\n\"']\s*)(?:sudo(?:\s+-\S+(?:\s+\S+)?)*\s+)?(?:[^\s\"']*[/\\])?(?:pkill|killall5?)\b", re.IGNORECASE),
]

BENIGN_ECHO_RE = re.compile(r"^\s*(?:echo|printf|Write-Output|Write-Host)\b", re.IGNORECASE)


def evaluate(payload: dict[str, Any]) -> dict[str, Any]:
    action, fields = get_normalized_action(payload)
    if action != "shell":
        return allow()
    cmd = fields.get("command", "")
    if BENIGN_ECHO_RE.match(cmd) and not re.search(r"[;&|\n]", cmd):
        return allow()
    for pat in PATTERNS:
        if pat.search(cmd):
            return deny(
                "kill-by-name-guard: завершение процессов по имени запрещено (можно задеть IDE, браузер или соседние сессии). "
                "Используй точный PID: `kill <pid>`, `taskkill /PID <pid> /F` или `Stop-Process -Id <pid>`."
            )
    return allow()


if __name__ == "__main__":
    data = read_payload()
    sys.exit(emit_decision(evaluate(data), data))
