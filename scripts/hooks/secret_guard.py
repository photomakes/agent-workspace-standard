#!/usr/bin/env python3
"""Hook: secret_guard — blocks reading .env/.secrets/private keys, env dumps, and raw tokens in subagent prompts."""
from __future__ import annotations

import re
import sys
from typing import Any

from _common import allow, deny, emit_decision, get_normalized_action, norm_path, read_payload

# Allow benign templates like .env.example / .env.sample / .env.template and public SSH keys (*.pub)
SAFE_TEMPLATE_FILE_RE = re.compile(r"(^|/)(\.env\.(example|sample|template)|[^/]+\.pub)$", re.IGNORECASE)
SECRET_FILE_RE = re.compile(
    r"(^|/)(\.env(\.[^/\s\"']+)?|\.secrets(/|$)|id_rsa(\.pem)?$|id_ed25519(\.pem)?$|\.ssh/id_[^/\s\"']+$)",
    re.IGNORECASE,
)

# Split compound shell commands so safe subcommands cannot bypass checks on dangerous siblings
SUBCMD_SPLIT_RE = re.compile(r"(?:&&|\|\||[;|\n])+")

DANGEROUS_SUBCMD_PATTERNS = [
    (
        re.compile(
            r"^\s*(cat|type|head|tail|more|less|Get-Content|gc)\s+[^\n]*(\.env(\b|\.(?!example\b|sample\b|template\b))|\.secrets[/\\]|id_rsa(?!\.pub)|id_ed25519(?!\.pub))",
            re.IGNORECASE,
        ),
        "Чтение .env/.secrets/приватных ключей в контекст запрещено. Проверяй только имена или длину переменной.",
    ),
    (
        re.compile(r"^\s*(printenv|env|set)\s*($|>)", re.IGNORECASE),
        "Дамп всех переменных окружения запрещён. Используй проверку длины (${#VAR} / $env:VAR.Length).",
    ),
    (
        re.compile(r"^\s*(Get-ChildItem|gci|dir|ls)\s+env:\s*$", re.IGNORECASE),
        "Дамп env: запрещён. Используй (Get-ChildItem env:).Name или $env:VAR.Length.",
    ),
    (
        re.compile(r"\breg\s+query\s+[^\n]*\\Environment", re.IGNORECASE),
        "Прямой reg query Environment запрещён. Проверяй длину переменной без печати значения.",
    ),
    (
        re.compile(
            r"^\s*(?:(?:echo|printf|Write-Output|Write-Host)\s+)?['\"]?"
            r"(\$env:[A-Z0-9_]*(TOKEN|KEY|SECRET|PASS|PWD|CRED|AUTH)[A-Z0-9_]*|"
            r"\$\{?[A-Z0-9_]*(TOKEN|KEY|SECRET|PASS|PWD|CRED|AUTH)[A-Z0-9_]*\}?)(?!\s*\.Length)\s*['\"]?\s*$",
            re.IGNORECASE,
        ),
        "Печать значения секретной переменной запрещена. Используй проверку длины (${#VAR} / $env:VAR.Length).",
    ),
]

RAW_SECRET_IN_PROMPT_RE = re.compile(
    r"(\bsk-[A-Za-z0-9_-]{20,}|\bghp_[A-Za-z0-9]{20,}|\bgithub_pat_[A-Za-z0-9_]{20,}|"
    r"\bAIza[0-9A-Za-z\-_]{30,}|\bxox[baprs]-[A-Za-z0-9-]{15,}|"
    r"\b(password|passwd|api_key|secret_key|access_token)\s*[:=]\s*['\"]?[A-Za-z0-9_\-./+]{8,})",
    re.IGNORECASE,
)


def evaluate(payload: dict[str, Any]) -> dict[str, Any]:
    action, fields = get_normalized_action(payload)

    if action == "read_file":
        path = norm_path(fields.get("path", ""))
        if not SAFE_TEMPLATE_FILE_RE.search(path) and SECRET_FILE_RE.search(path):
            return deny(
                "secret-guard: чтение .env, .secrets/ и приватных ключей в контекст запрещено. "
                "Проверяй только имена ключей или длину переменной."
            )

    elif action == "shell":
        cmd = fields.get("command", "")
        for sub in SUBCMD_SPLIT_RE.split(cmd):
            sub_clean = re.sub(r"#.*$", "", sub).strip()
            if not sub_clean:
                continue
            for pat, msg in DANGEROUS_SUBCMD_PATTERNS:
                if pat.search(sub_clean):
                    return deny(f"secret-guard: {msg}")
            if re.search(r"GetEnvironmentVariable\s*\([^)]+\)(?!\s*\.Length)", sub_clean, re.IGNORECASE):
                return deny(
                    "secret-guard: чтение значения через GetEnvironmentVariable запрещено. "
                    "Используй GetEnvironmentVariable('VAR','User').Length."
                )

    elif action == "subagent":
        prompt = fields.get("prompt", "")
        if RAW_SECRET_IN_PROMPT_RE.search(prompt):
            return deny(
                "secret-guard: в промпте субагента обнаружена строка, похожая на секрет/токен. "
                "Передавай только имя переменной окружения, а не её значение."
            )

    return allow()


if __name__ == "__main__":
    data = read_payload()
    sys.exit(emit_decision(evaluate(data), data))
