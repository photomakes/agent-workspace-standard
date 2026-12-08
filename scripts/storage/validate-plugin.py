#!/usr/bin/env python3
"""Validator for the multi-harness Agent Workspace Standard plugin.

Checks Antigravity (plugin.json + hooks.json), Claude Code (.claude-plugin/plugin.json + hooks/hooks.json),
and DeepSeek Harness (package.json + cordis.patch.yml), plus ws-* isolation, CHANGELOG.md, and local links.

Usage:
  python3 scripts/storage/validate-plugin.py --selftest
  python3 scripts/storage/validate-plugin.py [--root /path/to/repo]
Проверка: python3 scripts/storage/validate-plugin.py --selftest
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import unquote

ANTIGRAVITY_ALLOWED_FIELDS = {
    "name",
    "displayName",
    "version",
    "description",
    "logo",
    "suggestedPrompts",
    "author",
    "homepage",
    "repository",
    "disabled",
}
SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$")
AG_SCRIPT_RE = re.compile(r"(?:^|[\s\"'])\./(scripts/hooks/[A-Za-z0-9_.-]+\.py)(?:[\s\"']|$)")
CC_SCRIPT_RE = re.compile(r"\$\{CLAUDE_PLUGIN_ROOT\}/(scripts/hooks/[A-Za-z0-9_.-]+\.py)")
CC_LAUNCHER_RE = re.compile(r"\$\{CLAUDE_PLUGIN_ROOT\}/scripts/hooks/run-hook\.mjs[\"']?\s+([A-Za-z0-9_.-]+\.py)")
DSH_KNOWN_TOOLS = {"*", "bash", "pwsh", "read", "write", "edit", "subagent", "workflow"}
MD_LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")
INLINE_CODE_RE = re.compile(r"`[^`\n]+`")


def configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def _write_utf8(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def _read_utf8(path: Path, errors: list[str]) -> str | None:
    try:
        return path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        errors.append(f"Ошибка чтения UTF-8 файла {path.as_posix()}: {exc}")
        return None


def _check_no_bom(path: Path, root: Path, errors: list[str]) -> None:
    try:
        head = path.read_bytes()[:3]
    except OSError:
        return
    if head == b"\xef\xbb\xbf":
        rel = path.relative_to(root).as_posix() if path.is_relative_to(root) else path.as_posix()
        errors.append(f"{rel}: обнаружен UTF-8 BOM — сохраните файл без BOM (мосты JSON/YAML могут молча отказать)")


def load_json(path: Path, errors: list[str], root: Path | None = None) -> dict[str, Any] | None:
    if not path.is_file():
        errors.append(f"Отсутствует файл: {path.as_posix()}")
        return None
    if root is not None:
        _check_no_bom(path, root, errors)
    raw = _read_utf8(path, errors)
    if raw is None:
        return None
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        errors.append(f"Ошибка JSON в {path.as_posix()}: {exc}")
        return None
    if not isinstance(data, dict):
        errors.append(f"Корень JSON должен быть объектом: {path.as_posix()}")
        return None
    return data


def _strip_yaml_scalar(val: str) -> str:
    s = val.strip()
    if not s:
        return ""
    if s[0] in ('"', "'") and len(s) >= 2 and s[-1] == s[0]:
        return s[1:-1].strip()
    # Strip trailing inline YAML comment for unquoted scalars
    if " #" in s:
        s = s.split(" #", 1)[0].strip()
    return s


def parse_frontmatter(text: str) -> dict[str, str]:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}
    end_idx = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break
    if end_idx is None:
        return {}
    meta: dict[str, str] = {}
    i = 1
    while i < end_idx:
        line = lines[i]
        if ":" in line and not line.startswith((" ", "\t", "-", "#")):
            k, v = line.split(":", 1)
            key = k.strip()
            val = v.strip()
            if val in ("|", ">", "|-", ">-"):
                block: list[str] = []
                i += 1
                while i < end_idx and (lines[i].startswith((" ", "\t")) or not lines[i].strip()):
                    block.append(lines[i].strip())
                    i += 1
                meta[key] = " ".join(x for x in block if x).strip()
                continue
            meta[key] = _strip_yaml_scalar(val)
        i += 1
    return meta


def strip_code_and_fences(text: str) -> str:
    out: list[str] = []
    in_fence = False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if not in_fence:
            out.append(INLINE_CODE_RE.sub("", line))
    return "\n".join(out)


def _check_hook_handler(
    h: Any,
    pattern: re.Pattern[str],
    expected_prefix: str,
    context: str,
    root: Path,
    scripts_out: set[str],
    errors: list[str],
    allow_launcher: bool = False,
) -> None:
    if not isinstance(h, dict):
        errors.append(f"{context}: обработчик хука должен быть объектом")
        return
    cmd = h.get("command")
    if not isinstance(cmd, str) or not cmd.strip():
        errors.append(f"{context}: отсутствует или пустое поле 'command'")
        return
    matches = pattern.findall(cmd)
    if not matches and allow_launcher:
        launcher_matches = CC_LAUNCHER_RE.findall(cmd)
        if launcher_matches:
            if not (root / "scripts" / "hooks" / "run-hook.mjs").is_file():
                errors.append(f"{context}: отсутствует лаунчер scripts/hooks/run-hook.mjs")
            matches = [f"scripts/hooks/{name}" for name in launcher_matches]
    if not matches:
        errors.append(f"{context}: команда должна ссылаться на '{expected_prefix}scripts/hooks/<name>.py' (получено: {cmd})")
        return
    for rel in matches:
        scripts_out.add(rel)
        if not (root / rel).is_file():
            errors.append(f"{context}: скрипт не найден: {rel}")


def _extract_patch_config_path(raw_val: str) -> str | None:
    val = raw_val.strip()
    if val.startswith("!!js"):
        # Extract joined path segments after resolve(...), e.g. ), 'hooks', 'dsh-hooks.json')
        m = re.search(r"\)\s*,\s*(['\"][^'\"]+['\"](?:\s*,\s*['\"][^'\"]+['\"])*)\s*\)\s*$", val)
        if m:
            parts = re.findall(r"['\"]([^'\"]+)['\"]", m.group(1))
            if parts:
                return "/".join(parts)
        return None
    return _strip_yaml_scalar(val) or None


def validate_plugin(root: Path) -> list[str]:
    root = root.resolve()
    errors: list[str] = []

    # 1. Three manifests
    ag = load_json(root / "plugin.json", errors, root)
    cc = load_json(root / ".claude-plugin" / "plugin.json", errors, root)
    pkg = load_json(root / "package.json", errors, root)

    names: set[str] = set()
    versions: set[str] = set()

    if ag is not None:
        unknown = set(ag.keys()) - ANTIGRAVITY_ALLOWED_FIELDS
        if unknown:
            errors.append(f"plugin.json: неизвестные top-level поля для Antigravity: {sorted(unknown)}")
        for req in ("name", "version", "description"):
            if not isinstance(ag.get(req), str) or not ag[req].strip():
                errors.append(f"plugin.json: отсутствует обязательное поле '{req}'")
        if isinstance(ag.get("name"), str) and ag["name"].strip():
            names.add(ag["name"])
        if isinstance(ag.get("version"), str) and ag["version"].strip():
            versions.add(ag["version"])

    if cc is not None:
        for req in ("name", "version", "description"):
            if not isinstance(cc.get(req), str) or not cc[req].strip():
                errors.append(f".claude-plugin/plugin.json: отсутствует обязательное поле '{req}'")
        if isinstance(cc.get("name"), str) and cc["name"].strip():
            names.add(cc["name"])
        if isinstance(cc.get("version"), str) and cc["version"].strip():
            versions.add(cc["version"])

    if pkg is not None:
        for req in ("name", "version"):
            if not isinstance(pkg.get(req), str) or not pkg[req].strip():
                errors.append(f"package.json: отсутствует обязательное поле '{req}'")
        if isinstance(pkg.get("name"), str) and pkg["name"].strip():
            names.add(pkg["name"])
        if isinstance(pkg.get("version"), str) and pkg["version"].strip():
            versions.add(pkg["version"])
        dsh_obj = pkg.get("dsh")
        bundle_obj = dsh_obj.get("bundle") if isinstance(dsh_obj, dict) else None
        patch_rel = bundle_obj.get("patch") if isinstance(bundle_obj, dict) else None
        if not isinstance(patch_rel, str) or not patch_rel.strip():
            errors.append("package.json: отсутствует корректный dsh.bundle.patch")
        else:
            patch_path = (root / patch_rel).resolve()
            if not patch_path.is_file():
                errors.append(f"package.json: файл dsh.bundle.patch не найден: {patch_rel}")
            else:
                _check_no_bom(patch_path, root, errors)
                patch_text = _read_utf8(patch_path, errors)
                if patch_text is not None:
                    cfg_val: str | None = None
                    patch_pkg_names: list[str] = []
                    for raw_line in patch_text.splitlines():
                        stripped = raw_line.strip()
                        if not stripped or stripped.startswith("#"):
                            continue
                        m_cfg = re.match(r"^configPath:\s*(.+)$", stripped)
                        if m_cfg and cfg_val is None:
                            cfg_val = _extract_patch_config_path(m_cfg.group(1))
                        m_name = re.match(r"^name:\s*(.+)$", stripped)
                        if m_name:
                            pname = _strip_yaml_scalar(m_name.group(1))
                            if pname:
                                patch_pkg_names.append(pname)
                    pkg_name = str(pkg.get("name") or "").strip()
                    uses_native_plugin = bool(pkg_name and pkg_name in patch_pkg_names)
                    if uses_native_plugin:
                        main_rel = pkg.get("main")
                        if not isinstance(main_rel, str) or not main_rel.strip():
                            errors.append(f"package.json: {patch_rel} ссылается на '{pkg_name}', но отсутствует поле 'main'")
                        else:
                            main_target = (root / main_rel).resolve()
                            if not main_target.is_file():
                                errors.append(f"package.json: файл 'main' не найден: {main_rel}")
                            else:
                                _check_no_bom(main_target, root, errors)
                    elif not cfg_val:
                        errors.append(f"{patch_rel}: не найден configPath для моста хуков")
                    else:
                        cfg_target = (patch_path.parent / cfg_val).resolve()
                        if not cfg_target.is_file():
                            errors.append(f"{patch_rel}: configPath указывает на несуществующий файл: {cfg_val}")
                    deps = pkg.get("dependencies") if isinstance(pkg.get("dependencies"), dict) else {}
                    if "@deepseek-ai/dsh-hooks-claude-code" in patch_pkg_names:
                        for req_dep in ("@deepseek-ai/dsh-hooks-claude-code", "@deepseek-ai/dsh-hook-protocol"):
                            if req_dep not in deps:
                                errors.append(f"package.json: отсутствует зависимость '{req_dep}', требуемая в {patch_rel}")

    if len(names) > 1:
        errors.append(f"Рассинхрон 'name' между манифестами: {sorted(names)}")
    if len(versions) > 1:
        errors.append(f"Рассинхрон 'version' между манифестами: {sorted(versions)}")

    changelog_path = root / "CHANGELOG.md"
    changelog_text: str | None = None
    if not changelog_path.is_file():
        errors.append("Отсутствует CHANGELOG.md")
    else:
        changelog_text = _read_utf8(changelog_path, errors)

    for v in sorted(versions):
        if not SEMVER_RE.match(v):
            errors.append(f"Версия не соответствует SemVer: {v}")
        elif changelog_text is not None and f"## [{v}]" not in changelog_text:
            errors.append(f"В CHANGELOG.md нет записи для текущей версии '## [{v}]'")

    # 2. Hooks (Antigravity root hooks.json vs Claude Code/dsh hooks/hooks.json)
    ag_hooks = load_json(root / "hooks.json", errors, root)
    cc_hooks = load_json(root / "hooks" / "hooks.json", errors, root)

    ag_scripts: set[str] = set()
    if ag_hooks is not None:
        for hook_name, spec in ag_hooks.items():
            if not hook_name.startswith("ws-"):
                errors.append(f"hooks.json: имя хука должно начинаться с 'ws-': {hook_name}")
            if not isinstance(spec, dict):
                errors.append(f"hooks.json: значение для '{hook_name}' должно быть объектом")
                continue
            for ev in ("PreToolUse", "PostToolUse"):
                groups = spec.get(ev)
                if groups is None:
                    continue
                if not isinstance(groups, list):
                    errors.append(f"hooks.json ({hook_name}.{ev}): ожидался список групп")
                    continue
                for grp in groups:
                    if not isinstance(grp, dict) or not isinstance(grp.get("hooks"), list):
                        errors.append(f"hooks.json ({hook_name}.{ev}): группа должна быть объектом со списком 'hooks'")
                        continue
                    for h in grp["hooks"]:
                        _check_hook_handler(h, AG_SCRIPT_RE, "./", f"hooks.json ({hook_name}.{ev})", root, ag_scripts, errors)
            for ev in ("SessionStart", "PreInvocation", "PostInvocation", "Stop"):
                handlers = spec.get(ev)
                if handlers is None:
                    continue
                if not isinstance(handlers, list):
                    errors.append(f"hooks.json ({hook_name}.{ev}): ожидался плоский список обработчиков")
                    continue
                for h in handlers:
                    if isinstance(h, dict) and "hooks" in h:
                        errors.append(f"hooks.json ({hook_name}.{ev}): Antigravity ожидает плоский список обработчиков без 'hooks'-обёртки")
                        continue
                    _check_hook_handler(h, AG_SCRIPT_RE, "./", f"hooks.json ({hook_name}.{ev})", root, ag_scripts, errors)

    cc_scripts: set[str] = set()
    if cc_hooks is not None:
        hooks_map = cc_hooks.get("hooks")
        if not isinstance(hooks_map, dict):
            errors.append("hooks/hooks.json: отсутствует объект 'hooks'")
        else:
            for ev, groups in hooks_map.items():
                if not isinstance(groups, list):
                    errors.append(f"hooks/hooks.json: '{ev}' должен быть списком")
                    continue
                for grp in groups:
                    if not isinstance(grp, dict) or not isinstance(grp.get("hooks"), list):
                        errors.append(f"hooks/hooks.json ({ev}): элемент должен быть объектом со списком 'hooks'")
                        continue
                    for h in grp["hooks"]:
                        _check_hook_handler(
                            h,
                            CC_SCRIPT_RE,
                            "${CLAUDE_PLUGIN_ROOT}/",
                            f"hooks/hooks.json ({ev})",
                            root,
                            cc_scripts,
                            errors,
                            allow_launcher=True,
                        )

    dsh_hooks_path = root / "hooks" / "dsh-hooks.json"
    dsh_hooks = load_json(dsh_hooks_path, errors, root) if dsh_hooks_path.is_file() else None
    dsh_scripts: set[str] = set()
    if dsh_hooks is not None:
        dsh_map = dsh_hooks.get("hooks")
        if not isinstance(dsh_map, dict):
            errors.append("hooks/dsh-hooks.json: отсутствует объект 'hooks'")
        else:
            for ev, groups in dsh_map.items():
                if not isinstance(groups, list):
                    errors.append(f"hooks/dsh-hooks.json: '{ev}' должен быть списком")
                    continue
                for grp in groups:
                    if not isinstance(grp, dict) or not isinstance(grp.get("hooks"), list):
                        errors.append(f"hooks/dsh-hooks.json ({ev}): элемент должен быть объектом со списком 'hooks'")
                        continue
                    matcher = grp.get("matcher")
                    if ev == "PreToolUse" and isinstance(matcher, str) and matcher.strip():
                        tokens = [t.strip() for t in matcher.split("|") if t.strip()]
                        unknown_tools = [t for t in tokens if t not in DSH_KNOWN_TOOLS]
                        if unknown_tools:
                            errors.append(
                                f"hooks/dsh-hooks.json ({ev}): неизвестные или неверного регистра инструменты DSH в matcher '{matcher}': {unknown_tools}"
                            )
                    for h in grp["hooks"]:
                        _check_hook_handler(
                            h,
                            CC_SCRIPT_RE,
                            "${CLAUDE_PLUGIN_ROOT}/",
                            f"hooks/dsh-hooks.json ({ev})",
                            root,
                            dsh_scripts,
                            errors,
                            allow_launcher=True,
                        )

    if ag_hooks is not None and cc_hooks is not None and ag_scripts != cc_scripts:
        errors.append(
            f"Набор скриптов в hooks.json и hooks/hooks.json расходится: "
            f"только в AG={sorted(ag_scripts - cc_scripts)}, только в CC={sorted(cc_scripts - ag_scripts)}"
        )
    if ag_hooks is not None and dsh_hooks is not None and ag_scripts != dsh_scripts:
        errors.append(
            f"Набор скриптов в hooks.json и hooks/dsh-hooks.json расходится: "
            f"только в AG={sorted(ag_scripts - dsh_scripts)}, только в DSH={sorted(dsh_scripts - ag_scripts)}"
        )

    # 2b. Verify generated hook configs match scripts/hooks/hooks-manifest.json (single source of truth)
    manifest_path = root / "scripts" / "hooks" / "hooks-manifest.json"
    sync_path = root / "scripts" / "hooks" / "sync-hooks.py"
    if manifest_path.is_file() and sync_path.is_file():
        manifest_data = load_json(manifest_path, errors)
        if manifest_data is not None:
            spec_mod = importlib.util.spec_from_file_location("_ws_sync_hooks", sync_path)
            if spec_mod and spec_mod.loader:
                sync_mod = importlib.util.module_from_spec(spec_mod)
                spec_mod.loader.exec_module(sync_mod)
                rendered = sync_mod.render_all(manifest_data)
                for rel_cfg, expected_text in rendered.items():
                    actual_path = root / rel_cfg
                    actual_text = _read_utf8(actual_path, errors) if actual_path.is_file() else None
                    if actual_text != expected_text:
                        errors.append(
                            f"{rel_cfg}: рассинхрон с scripts/hooks/hooks-manifest.json (запустите sync-hooks.py --write)"
                        )

    # 3. Skills, agents, ownership boundary, no legacy duplicates
    if (root / "rules" / "AGENTS.md").exists():
        errors.append("Граница владения нарушена: плагин не должен содержать rules/AGENTS.md")
    if (root / "templates" / "skills").exists():
        errors.append("Найден старый дубль templates/skills/ — навыки должны жить только в skills/")
    for legacy in ("reviewer-subagent.md", "blind-reader-subagent.md", "extractor-subagent.md"):
        if (root / "templates" / legacy).exists():
            errors.append(f"Найден старый дубль templates/{legacy} — субагенты должны жить только в agents/")

    skills_dir = root / "skills"
    if not skills_dir.is_dir():
        errors.append("Отсутствует папка skills/")
    else:
        skill_dirs = [p for p in skills_dir.iterdir() if p.is_dir()]
        if not skill_dirs:
            errors.append("Папка skills/ пуста")
        for sdir in sorted(skill_dirs):
            if not sdir.name.startswith("ws-"):
                errors.append(f"Навык без префикса изоляции 'ws-': {sdir.name}")
            sfile = sdir / "SKILL.md"
            if not sfile.is_file():
                errors.append(f"Отсутствует SKILL.md в skills/{sdir.name}/")
                continue
            txt = _read_utf8(sfile, errors)
            if txt is None:
                continue
            if len(txt.splitlines()) > 500:
                errors.append(f"skills/{sdir.name}/SKILL.md превышает лимит 500 строк")
            fm = parse_frontmatter(txt)
            if fm.get("name") != sdir.name:
                errors.append(f"skills/{sdir.name}/SKILL.md: frontmatter name='{fm.get('name')}' != '{sdir.name}'")
            if not fm.get("description"):
                errors.append(f"skills/{sdir.name}/SKILL.md: пустой description")

    agents_dir = root / "agents"
    if not agents_dir.is_dir():
        errors.append("Отсутствует папка agents/")
    else:
        agent_files = sorted(agents_dir.glob("*.md"))
        if not agent_files:
            errors.append("Папка agents/ пуста")
        for afile in agent_files:
            if not afile.stem.startswith("ws-"):
                errors.append(f"Субагент без префикса изоляции 'ws-': {afile.name}")
            txt = _read_utf8(afile, errors)
            if txt is None:
                continue
            fm = parse_frontmatter(txt)
            if fm.get("name") != afile.stem:
                errors.append(f"agents/{afile.name}: frontmatter name='{fm.get('name')}' != '{afile.stem}'")
            if not fm.get("description"):
                errors.append(f"agents/{afile.name}: пустой description")
            if fm.get("inheritCustomizations") != "false" or fm.get("inheritMcp") != "false":
                errors.append(f"agents/{afile.name}: чистый субагент должен иметь inheritCustomizations: false и inheritMcp: false")

    # 4. Relative markdown links check
    md_files: list[Path] = []
    for rel in ("README.md", "PLUGIN.md", "CHANGELOG.md"):
        p = root / rel
        if p.is_file():
            md_files.append(p)
    for sub in ("standard", "adapters", "scripts", "examples", "skills", "agents"):
        s = root / sub
        if s.is_dir():
            md_files.extend(sorted(s.rglob("*.md")))

    for mdf in md_files:
        raw_md = _read_utf8(mdf, errors)
        if raw_md is None:
            continue
        clean = strip_code_and_fences(raw_md)
        for target in MD_LINK_RE.findall(clean):
            target = target.strip()
            if not target or target.startswith(("http://", "https://", "mailto:", "#")):
                continue
            # Strip optional Markdown title: [text](path "title")
            path_part = target.split()[0].split("#", 1)[0].split("?", 1)[0].strip()
            if not path_part:
                continue
            if "\\" in path_part:
                errors.append(f"Обратный слеш в ссылке {mdf.relative_to(root).as_posix()}: {target}")
                continue
            decoded = unquote(path_part)
            resolved = (mdf.parent / decoded).resolve()
            if not resolved.is_relative_to(root):
                errors.append(f"Ссылка выходит за пределы репозитория в {mdf.relative_to(root).as_posix()}: {target}")
                continue
            if not resolved.exists():
                errors.append(f"Битая ссылка в {mdf.relative_to(root).as_posix()}: {target}")

    return errors


def _make_valid_sandbox(root: Path) -> None:
    _write_utf8(root / "scripts" / "hooks" / "demo_guard.py", "# demo\n")
    _write_utf8(root / "scripts" / "hooks" / "start_hook.py", "# start\n")
    _write_utf8(root / "scripts" / "hooks" / "run-hook.mjs", "// launcher\n")
    _write_utf8(
        root / "plugin.json",
        json.dumps({"name": "demo-plugin", "version": "1.0.0", "description": "Demo"}),
    )
    _write_utf8(
        root / ".claude-plugin" / "plugin.json",
        json.dumps({"name": "demo-plugin", "version": "1.0.0", "description": "Demo"}),
    )
    _write_utf8(
        root / "package.json",
        json.dumps(
            {
                "name": "demo-plugin",
                "version": "1.0.0",
                "dependencies": {
                    "@deepseek-ai/dsh-hook-protocol": ">=0.2.2-rc.5 <1.0.0",
                    "@deepseek-ai/dsh-hooks-claude-code": ">=0.2.2-rc.5 <1.0.0",
                },
                "dsh": {"bundle": {"patch": "./cordis.patch.yml"}},
            }
        ),
    )
    _write_utf8(
        root / "cordis.patch.yml",
        "# comment\n- insert:\n  - id: ws-hooks\n    name: '@deepseek-ai/dsh-hooks-claude-code'\n    config:\n      configPath: !!js process.getBuiltinModule('node:path').join(process.getBuiltinModule('node:path').dirname(process.getBuiltinModule('node:module').createRequire(baseUrl).resolve('demo-plugin/package.json')), 'hooks', 'dsh-hooks.json')\n",
    )
    _write_utf8(
        root / "hooks.json",
        json.dumps(
            {
                "ws-demo": {
                    "PreToolUse": [{"matcher": "run_command", "hooks": [{"type": "command", "command": "python3 ./scripts/hooks/demo_guard.py"}]}]
                },
                "ws-start": {
                    "SessionStart": [{"type": "command", "command": "python3 ./scripts/hooks/start_hook.py"}]
                },
            }
        ),
    )
    _write_utf8(
        root / "hooks" / "hooks.json",
        json.dumps(
            {
                "hooks": {
                    "PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": 'node "${CLAUDE_PLUGIN_ROOT}/scripts/hooks/run-hook.mjs" demo_guard.py'}]}],
                    "SessionStart": [{"hooks": [{"type": "command", "command": 'node "${CLAUDE_PLUGIN_ROOT}/scripts/hooks/run-hook.mjs" start_hook.py'}]}],
                }
            }
        ),
    )
    _write_utf8(
        root / "hooks" / "dsh-hooks.json",
        json.dumps(
            {
                "hooks": {
                    "PreToolUse": [{"matcher": "bash|pwsh", "hooks": [{"type": "command", "command": 'node "${CLAUDE_PLUGIN_ROOT}/scripts/hooks/run-hook.mjs" demo_guard.py'}]}],
                    "SessionStart": [{"hooks": [{"type": "command", "command": 'node "${CLAUDE_PLUGIN_ROOT}/scripts/hooks/run-hook.mjs" start_hook.py'}]}],
                }
            }
        ),
    )
    _write_utf8(
        root / "skills" / "ws-demo" / "SKILL.md",
        "---\nname: ws-demo\ndescription: Demo skill\n---\n# Demo\n",
    )
    _write_utf8(
        root / "agents" / "ws-reviewer.md",
        "---\nname: ws-reviewer\ndescription: Demo\ninheritCustomizations: false\ninheritMcp: false\n---\nBody\n",
    )
    _write_utf8(root / "CHANGELOG.md", "# Changelog\n\n## [1.0.0]\n- Init\n")
    _write_utf8(root / "README.md", "# Demo\nSee [CHANGELOG](CHANGELOG.md) and `[ignored](no-such.md)`.\n")


def selftest() -> int:
    with tempfile.TemporaryDirectory(prefix="validate-plugin-selftest-") as tmp:
        base = Path(tmp)

        # Case 1: valid sandbox
        ok_dir = base / "ok"
        _make_valid_sandbox(ok_dir)
        errs = validate_plugin(ok_dir)
        assert not errs, f"Expected 0 errors on valid sandbox, got: {errs}"

        # Case 2: version mismatch + unknown field in plugin.json
        bad_ver = base / "bad_ver"
        _make_valid_sandbox(bad_ver)
        _write_utf8(
            bad_ver / "plugin.json",
            json.dumps({"name": "demo-plugin", "version": "2.0.0", "description": "Demo", "bogus": 1}),
        )
        errs = validate_plugin(bad_ver)
        assert any("неизвестные top-level поля" in e for e in errs), errs
        assert any("Рассинхрон 'version'" in e for e in errs), errs

        # Case 3: missing hook script + wrong SessionStart wrapper + hook mismatch
        bad_hook = base / "bad_hook"
        _make_valid_sandbox(bad_hook)
        (bad_hook / "scripts" / "hooks" / "demo_guard.py").unlink()
        _write_utf8(
            bad_hook / "hooks.json",
            json.dumps(
                {
                    "ws-start": {
                        "SessionStart": [{"hooks": [{"type": "command", "command": "python3 ./scripts/hooks/start_hook.py"}]}]
                    }
                }
            ),
        )
        errs = validate_plugin(bad_hook)
        assert any("плоский список обработчиков" in e for e in errs), errs
        assert any("Набор скриптов" in e for e in errs), errs
        assert any("скрипт не найден" in e for e in errs), errs

        # Case 4: skill without ws- prefix + ownership violation + broken link + bad dsh type
        bad_iso = base / "bad_iso"
        _make_valid_sandbox(bad_iso)
        _write_utf8(bad_iso / "skills" / "plain" / "SKILL.md", "---\nname: plain\ndescription: No prefix\n---\n")
        _write_utf8(bad_iso / "rules" / "AGENTS.md", "# Bad\n")
        _write_utf8(bad_iso / "README.md", "# Broken\nSee [missing](does-not-exist.md).\n")
        _write_utf8(bad_iso / "package.json", json.dumps({"name": "demo-plugin", "version": "1.0.0", "dsh": "invalid"}))
        errs = validate_plugin(bad_iso)
        assert any("без префикса изоляции" in e for e in errs), errs
        assert any("Граница владения нарушена" in e for e in errs), errs
        assert any("Битая ссылка" in e for e in errs), errs
        assert any("dsh.bundle.patch" in e for e in errs), errs

        # Case 5: DSH missing dependencies + wrong-case DSH matcher
        bad_dsh = base / "bad_dsh"
        _make_valid_sandbox(bad_dsh)
        _write_utf8(
            bad_dsh / "package.json",
            json.dumps({"name": "demo-plugin", "version": "1.0.0", "dsh": {"bundle": {"patch": "./cordis.patch.yml"}}}),
        )
        _write_utf8(
            bad_dsh / "hooks" / "dsh-hooks.json",
            json.dumps(
                {
                    "hooks": {
                        "PreToolUse": [{"matcher": "Bash|Read", "hooks": [{"type": "command", "command": 'node "${CLAUDE_PLUGIN_ROOT}/scripts/hooks/run-hook.mjs" demo_guard.py'}]}],
                        "SessionStart": [{"hooks": [{"type": "command", "command": 'node "${CLAUDE_PLUGIN_ROOT}/scripts/hooks/run-hook.mjs" start_hook.py'}]}],
                    }
                }
            ),
        )
        errs = validate_plugin(bad_dsh)
        assert any("@deepseek-ai/dsh-hooks-claude-code" in e for e in errs), errs
        assert any("@deepseek-ai/dsh-hook-protocol" in e for e in errs), errs
        assert any("неверного регистра инструменты DSH" in e for e in errs), errs

        # Case 6: UTF-8 BOM in hooks/dsh-hooks.json must be caught
        bad_bom = base / "bad_bom"
        _make_valid_sandbox(bad_bom)
        bom_file = bad_bom / "hooks" / "dsh-hooks.json"
        bom_file.write_bytes(b"\xef\xbb\xbf" + bom_file.read_bytes())
        errs = validate_plugin(bad_bom)
        assert any("UTF-8 BOM" in e for e in errs), errs

    print("validate-plugin.py --selftest: PASS (valid + 5 multi-fault negative suites verified)")
    return 0


def main(argv: list[str] | None = None) -> int:
    configure_stdio()
    parser = argparse.ArgumentParser(description="Validate multi-harness Agent Workspace Standard plugin.")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2], help="Path to repository root.")
    parser.add_argument("--selftest", action="store_true", help="Run built-in self-test.")
    args = parser.parse_args(argv)

    if args.selftest:
        return selftest()

    errors = validate_plugin(args.root)
    if errors:
        print(f"validate-plugin.py: FAIL ({len(errors)} issue(s)):")
        for err in errors:
            print(f"  - {err}")
        return 1
    print(f"validate-plugin.py: PASS ({args.root.resolve()})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
