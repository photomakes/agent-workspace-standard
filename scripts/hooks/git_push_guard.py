#!/usr/bin/env python3
"""Hook: git_push_guard — requires confirmation (or blocks in exitcode mode) before any git push."""
from __future__ import annotations

import re
import sys
from typing import Any

from _common import allow, emit_decision, force_ask, get_normalized_action, read_payload

SUBCMD_SPLIT_RE = re.compile(r"(?:&&|\|\||[;|\n])+")
GIT_OPT = r"(?:-(?:C|c)\s+(?:\"[^\"]+\"|'[^']+'|\S+)|--(?:git-dir|work-tree|namespace)[=\s](?:\"[^\"]+\"|'[^']+'|\S+)|--no-pager|--bare|--paginate|-p|-P)"
GIT_PUSH_RE = re.compile(
    rf"^\s*(?:[A-Za-z_][A-Za-z0-9_]*=(?:\"[^\"]*\"|'[^']*'|\S+)\s+)*"
    rf"(?:[^\s;&|]*[/\\])?git(?:\.exe)?(?:\s+{GIT_OPT})*\s+push\b",
    re.IGNORECASE,
)


def evaluate(payload: dict[str, Any]) -> dict[str, Any]:
    action, fields = get_normalized_action(payload)
    if action != "shell":
        return allow()
    cmd = fields.get("command", "")
    for sub in SUBCMD_SPLIT_RE.split(cmd):
        if GIT_PUSH_RE.search(sub):
            return force_ask(
                "git-push-guard: команда `git push` требует явного подтверждения владельца. "
                "Если менялся исполняемый код — убедись, что пройдено ревью."
            )
    return allow()


if __name__ == "__main__":
    data = read_payload()
    sys.exit(emit_decision(evaluate(data), data))
