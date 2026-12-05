#!/usr/bin/env python3
"""Hook: git_add_all_guard — blocks `git add -A/--all/-u/./*` and `git commit -a/-am` in shared repos.

Protected repo names can be customized via GIT_ADD_GUARD_REPOS (comma-separated, default: `_llm-wiki,_agent-backup`;
use `*` to protect every repository).
"""
from __future__ import annotations

import os
import posixpath
import re
import shlex
import sys
from typing import Any

from _common import allow, deny, emit_decision, get_normalized_action, norm_path, read_payload


def get_protected_repos() -> list[str]:
    raw = os.environ.get("GIT_ADD_GUARD_REPOS", "_llm-wiki,_agent-backup")
    return [x.strip().lower() for x in raw.split(",") if x.strip()]


def split_commands(cmd: str) -> list[str]:
    """Split shell command on &&, ||, ;, |, newline while respecting quotes."""
    out: list[str] = []
    buf: list[str] = []
    quote: str | None = None
    i = 0
    n = len(cmd)
    while i < n:
        ch = cmd[i]
        if quote:
            buf.append(ch)
            if ch == "\\" and quote == '"' and i + 1 < n:
                i += 1
                buf.append(cmd[i])
            elif ch == quote:
                quote = None
            i += 1
            continue
        if ch in ("'", '"'):
            quote = ch
            buf.append(ch)
            i += 1
            continue
        if ch in (";", "\n") or (ch == "&" and i + 1 < n and cmd[i + 1] == "&") or (ch == "|" and i + 1 < n and cmd[i + 1] == "|") or ch == "|":
            part = "".join(buf).strip()
            if part:
                out.append(part)
            buf = []
            if ch in ("&", "|") and i + 1 < n and cmd[i + 1] == ch:
                i += 2
            else:
                i += 1
            continue
        buf.append(ch)
        i += 1
    tail = "".join(buf).strip()
    if tail:
        out.append(tail)
    return out


def safe_tokenize(sub: str) -> list[str]:
    try:
        return shlex.split(sub, posix=True)
    except ValueError:
        return [tok.strip("\"'") for tok in sub.split() if tok.strip("\"'")]


def resolve_path(base: str, target: str) -> str:
    t = norm_path(target).strip("\"'")
    if not t:
        return norm_path(base)
    if t.startswith("/") or re.match(r"^[A-Za-z]:/", t):
        return posixpath.normpath(t)
    b = norm_path(base)
    if not b:
        return posixpath.normpath(t)
    return posixpath.normpath(f"{b.rstrip('/')}/{t}")


def is_protected_repo(path_str: str, protected: list[str]) -> bool:
    if "*" in protected:
        return True
    p = norm_path(path_str).lower().strip("\"'")
    if not p:
        return False
    parts = [part for part in p.split("/") if part]
    return any(repo in parts for repo in protected)


def check_git_tokens(tokens: list[str], effective_cwd: str, protected: list[str]) -> dict[str, Any] | None:
    # Skip leading env assignments (KEY=VAL)
    idx = 0
    while idx < len(tokens) and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", tokens[idx]):
        idx += 1
    if idx >= len(tokens):
        return None
    exe = norm_path(tokens[idx]).lower().rsplit("/", 1)[-1]
    if exe not in ("git", "git.exe"):
        return None
    idx += 1

    repo_dir = effective_cwd
    # Parse global git options before subcommand
    while idx < len(tokens):
        tok = tokens[idx]
        if tok == "-C" and idx + 1 < len(tokens):
            repo_dir = resolve_path(repo_dir, tokens[idx + 1])
            idx += 2
        elif tok.startswith("-C") and len(tok) > 2:
            repo_dir = resolve_path(repo_dir, tok[2:])
            idx += 1
        elif tok in ("-c", "--git-dir", "--work-tree", "--namespace") and idx + 1 < len(tokens):
            if tok == "--work-tree":
                repo_dir = resolve_path(repo_dir, tokens[idx + 1])
            idx += 2
        elif tok.startswith("--work-tree="):
            repo_dir = resolve_path(repo_dir, tok.split("=", 1)[1])
            idx += 1
        elif tok.startswith("-"):
            idx += 1
        else:
            break

    if idx >= len(tokens):
        return None
    subcmd = tokens[idx].lower()
    args = tokens[idx + 1 :]

    if not is_protected_repo(repo_dir, protected):
        return None

    if subcmd == "add":
        after_dd = False
        for arg in args:
            if not after_dd and arg == "--":
                after_dd = True
                continue
            if not after_dd and arg.startswith("-"):
                if arg in ("--all", "--update"):
                    return deny(
                        "git-add-all-guard: в защищённых репозиториях запрещены `git add -A / --all / -u / . / *`. "
                        "Добавляй файлы строго поимённо (`git add <пути>`) и сверяй `git diff --cached --name-only`."
                    )
                if not arg.startswith("--") and any(ch in arg[1:] for ch in ("A", "u")):
                    return deny(
                        "git-add-all-guard: в защищённых репозиториях запрещены `git add -A / --all / -u / . / *`. "
                        "Добавляй файлы строго поимённо (`git add <пути>`) и сверяй `git diff --cached --name-only`."
                    )
            else:
                norm_arg = arg.replace("\\", "/")
                if norm_arg in (".", "./", "*", ":/", ":/.", ":/*"):
                    return deny(
                        "git-add-all-guard: в защищённых репозиториях запрещены `git add -A / --all / -u / . / *`. "
                        "Добавляй файлы строго поимённо (`git add <пути>`) и сверяй `git diff --cached --name-only`."
                    )

    elif subcmd == "commit":
        i = 0
        while i < len(args):
            arg = args[i]
            if arg == "--":
                break
            if arg in ("-m", "--message", "-F", "--file", "--author", "--date", "-C", "-c"):
                i += 2
                continue
            if arg == "--all":
                return deny(
                    "git-add-all-guard: в защищённых репозиториях запрещён `git commit -a / -am`. "
                    "Сначала добавь свои файлы поимённо через `git add <пути>`."
                )
            if arg.startswith("-") and not arg.startswith("--"):
                # Short flag cluster (e.g. -a, -am, -amMsg): stop scanning cluster at 'm' because rest is message
                cluster = arg[1:]
                for ch in cluster:
                    if ch == "a":
                        return deny(
                            "git-add-all-guard: в защищённых репозиториях запрещён `git commit -a / -am`. "
                            "Сначала добавь свои файлы поимённо через `git add <пути>`."
                        )
                    if ch in ("m", "F", "C", "c"):
                        break
            i += 1

    return None


def evaluate(payload: dict[str, Any]) -> dict[str, Any]:
    action, fields = get_normalized_action(payload)
    if action != "shell":
        return allow()

    protected = get_protected_repos()
    if not protected:
        return allow()

    cwd = str(payload.get("cwd") or "")
    if not cwd:
        tc = payload.get("toolCall")
        if isinstance(tc, dict) and isinstance(tc.get("args"), dict):
            cwd = str(tc["args"].get("Cwd") or tc["args"].get("cwd") or "")
    if not cwd:
        ws = payload.get("workspacePaths")
        if isinstance(ws, list) and len(ws) == 1:
            cwd = str(ws[0])

    effective_cwd = norm_path(cwd)
    cmd = fields.get("command", "")
    for sub in split_commands(cmd):
        tokens = safe_tokenize(sub)
        if not tokens:
            continue
        head = tokens[0].lower()
        if head in ("cd", "set-location", "sl", "chdir", "pushd") and len(tokens) >= 2:
            target = next((t for t in tokens[1:] if not t.startswith("-")), "")
            if target:
                effective_cwd = resolve_path(effective_cwd, target)
            continue
        res = check_git_tokens(tokens, effective_cwd, protected)
        if res is not None:
            return res

    return allow()


if __name__ == "__main__":
    data = read_payload()
    sys.exit(emit_decision(evaluate(data), data))
