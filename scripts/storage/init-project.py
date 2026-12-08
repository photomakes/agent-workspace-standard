#!/usr/bin/env python3
"""Cross-platform project scaffolder for Agent Workspace Standard.

Usage:
  python3 init-project.py --selftest
  python3 init-project.py /path/to/new-project [--name my-app] [--mirror /path/to/mirrors] [--antigravity] [--minimal] [--no-git]
Проверка: python3 scripts/storage/init-project.py --selftest
"""
# sync-version: 3
from __future__ import annotations

import argparse
import datetime as dt
import subprocess
import sys
import tempfile
from pathlib import Path


def configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def run_git(args: list[str]) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(
            ["git", *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except FileNotFoundError:
        return None


def _write_if_missing(path: Path, content: str) -> bool:
    if path.exists():
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8", newline="\n")
    return True


def init_project(
    project_dir: Path,
    *,
    name: str | None = None,
    mirror_root: Path | None = None,
    with_antigravity: bool = False,
    minimal: bool = False,
    init_git: bool = True,
    today: str | None = None,
) -> list[str]:
    project_dir = project_dir.resolve()
    proj_name = name or project_dir.name
    day = today or dt.date.today().isoformat()
    created: list[str] = []

    project_dir.mkdir(parents=True, exist_ok=True)

    if minimal:
        agents_md = f"""# Правила проекта `{proj_name}`

## 1. Стадия и суть проекта

`{proj_name}` — описание проекта (заполнить в 2–3 строки).

## 2. Специфика и отклонения от глобального стандарта

- Общая раскладка (`_wiki/`, `_ai/`, `docs/`) и ритуалы — в глобальном `AGENTS.md`.
- Секреты этого проекта — в `.env` (вне git) или переменных окружения ОС; имена ключей — в `.env.example`.
"""
    else:
        agents_md = f"""# Правила проекта `{proj_name}`

## 1. Стадия и суть проекта

`{proj_name}` — описание проекта (заполнить в 2–3 строки).

## 2. Таблица раскладки

| Появилось | Куда |
|---|---|
| Активная задача / отложенная до даты | `_wiki/threads-open.md` / `_wiki/threads-parked.md` |
| Решение / исследование | `_wiki/decisions/` / `_wiki/research/` |
| Хроника, старые версии, исходники | `_wiki/history/` |
| Временный скрипт / одноразовая задача | `_ai/scripts/` / `_ai/tasks/` |
| Секрет (токен, пароль, ключ API) | Переменная окружения ОС или `.env` вне git (+ `.env.example` с именами) |
| Документ для внешнего читателя | `docs/` |

## 3. Специфика, границы и отклонения

- **Можно без спроса:** читать файлы, обновлять `_wiki/`, запускать тесты, делать локальные поимённые коммиты.
- **Только со спросом:** `git push`, деплой, изменения прод-БД/домена/денег, удаление файлов.
"""

    gitattributes = """* text=auto eol=lf
*.cmd text eol=crlf
*.bat text eol=crlf
*.ps1 text eol=crlf
"""

    gitignore = """# Локальные секреты и окружение (никогда не коммитить)
.secrets/
.env
.env.*
!.env.example

# Временные файлы и кэши (пересобираются автоматически)
__pycache__/
*.pyc
.DS_Store
Thumbs.db
"""

    wiki_readme = f"""# Паспорт проекта `{proj_name}`

**Создан:** {day}

Краткое описание цели, аудитории и основных компонентов проекта.
"""

    wiki_agents = f"""# Правила `_wiki/` проекта `{proj_name}`

- Новые живые страницы попадают в `_wiki/index.md` автоматически через `python3 scripts/storage/wiki-toc.py --project . --write`.
- Пока в `decisions/` или `research/` меньше ~15–20 файлов — держите их плоско; при разрастании раскладывайте по подпапкам (`decisions/<тема>/`).
- История правок живых файлов хранится в `_wiki/history/<файл>.md`.
"""

    wiki_index = f"""# Карта памяти проекта `{proj_name}`

Автоблок ниже собирается скриптом: `python3 scripts/storage/wiki-toc.py --project . --write`. Руками между маркерами не править.

<!-- toc:start -->
## Каркас и реестры

- [Паспорт проекта `{proj_name}`](README.md)
- [Правила `_wiki/` проекта `{proj_name}`](AGENTS.md)
- [Активные задачи `{proj_name}`](threads-open.md)
- [Отложенные задачи `{proj_name}`](threads-parked.md)
- [Журнал изменений `_wiki/`](log.md)
<!-- toc:end -->
"""

    threads_open = f"# Активные задачи `{proj_name}`\n"
    threads_parked = f"# Отложенные задачи `{proj_name}`\n"
    wiki_log = f"# Журнал изменений `_wiki/`\n\n- **{day}** — инициализирован каркас проекта `{proj_name}` через `init-project.py`.\n"

    files = [
        (project_dir / "AGENTS.md", agents_md),
        (project_dir / ".gitattributes", gitattributes),
        (project_dir / ".gitignore", gitignore),
        (project_dir / "_wiki" / "README.md", wiki_readme),
        (project_dir / "_wiki" / "AGENTS.md", wiki_agents),
        (project_dir / "_wiki" / "index.md", wiki_index),
        (project_dir / "_wiki" / "threads-open.md", threads_open),
        (project_dir / "_wiki" / "threads-parked.md", threads_parked),
        (project_dir / "_wiki" / "log.md", wiki_log),
    ]

    if with_antigravity:
        ag_rule = """---
trigger: glob
globs: "**/_wiki/**"
---

Читай и соблюдай `_wiki/AGENTS.md`.
"""
        files.append((project_dir / ".agents" / "rules" / "wiki.md", ag_rule))

    for fpath, content in files:
        if _write_if_missing(fpath, content):
            created.append(fpath.relative_to(project_dir).as_posix())

    if init_git and not (project_dir / ".git").exists():
        res = run_git(["-C", str(project_dir), "init", "-b", "main"])
        if res is None:
            print("⚠ git не найден в PATH — репозиторий не инициализирован", file=sys.stderr)
        elif res.returncode != 0:
            res2 = run_git(["-C", str(project_dir), "init"])
            if res2 is not None and res2.returncode == 0:
                run_git(["-C", str(project_dir), "symbolic-ref", "HEAD", "refs/heads/main"])
                created.append(".git/")
            else:
                print(f"⚠ git init завершился с ошибкой: {(res.stderr or res.stdout).strip()}", file=sys.stderr)
        else:
            created.append(".git/")

    if mirror_root is not None:
        mirror_path = mirror_root.resolve() / f"{proj_name}.git"
        if not mirror_path.exists():
            mirror_path.parent.mkdir(parents=True, exist_ok=True)
            res = run_git(["init", "--bare", str(mirror_path)])
            if res is not None and res.returncode == 0:
                run_git(["-C", str(mirror_path), "symbolic-ref", "HEAD", "refs/heads/main"])
                created.append(f"mirror:{mirror_path}")
        if (project_dir / ".git").exists():
            rem = run_git(["-C", str(project_dir), "remote"])
            if rem is not None and "mirror" not in rem.stdout.splitlines():
                run_git(["-C", str(project_dir), "remote", "add", "mirror", str(mirror_path)])

    return created


def selftest() -> int:
    with tempfile.TemporaryDirectory(prefix="init-project-selftest-") as tmp:
        root = Path(tmp)
        proj = root / "demo-app"
        mirrors = root / "mirrors"
        created = init_project(proj, mirror_root=mirrors, with_antigravity=True, init_git=True, today="2026-12-06")
        assert "AGENTS.md" in created and "_wiki/index.md" in created and ".agents/rules/wiki.md" in created, created
        assert (proj / ".gitattributes").is_file()
        assert (mirrors / "demo-app.git").is_dir()
        assert len((proj / "AGENTS.md").read_text(encoding="utf-8").splitlines()) <= 150
        idx_txt = (proj / "_wiki" / "index.md").read_text(encoding="utf-8")
        assert "<!-- toc:start -->" in idx_txt and "<!-- toc:end -->" in idx_txt

        (proj / "AGENTS.md").write_text("# Custom\n", encoding="utf-8", newline="\n")
        assert not init_project(proj, mirror_root=mirrors, with_antigravity=True, init_git=True)
        assert (proj / "AGENTS.md").read_text(encoding="utf-8") == "# Custom\n"

        min_proj = root / "mini-app"
        init_project(min_proj, minimal=True, init_git=False, today="2026-12-08")
        min_lines = (min_proj / "AGENTS.md").read_text(encoding="utf-8").splitlines()
        assert len(min_lines) <= 15, min_lines
        assert "!.env.example" in (min_proj / ".gitignore").read_text(encoding="utf-8")
    print("init-project.py --selftest: PASS (scaffold + minimal + idempotency + mirror verified)")
    return 0


def main(argv: list[str] | None = None) -> int:
    configure_stdio()
    parser = argparse.ArgumentParser(description="Initialize a new project following Agent Workspace Standard.")
    parser.add_argument("project", nargs="?", type=Path, help="Path to new project directory.")
    parser.add_argument("--name", help="Project name (defaults to directory name).")
    parser.add_argument("--mirror", type=Path, default=None, help="Optional root directory for bare git mirrors.")
    parser.add_argument("--antigravity", action="store_true", help="Create .agents/rules/wiki.md adapter.")
    parser.add_argument("--minimal", action="store_true", help="Generate thin AGENTS.md (~11 lines) when global AGENTS.md holds the layout table.")
    parser.add_argument("--no-git", action="store_true", help="Skip git init.")
    parser.add_argument("--selftest", action="store_true", help="Run built-in self-test.")
    args = parser.parse_args(argv)

    if args.selftest:
        return selftest()
    if not args.project:
        parser.error("Provide a project path or --selftest")

    created = init_project(
        args.project,
        name=args.name,
        mirror_root=args.mirror,
        with_antigravity=args.antigravity,
        minimal=args.minimal,
        init_git=not args.no_git,
    )
    print(f"Initialized {args.project.resolve()}: created {len(created)} item(s)")
    for item in created:
        print(f"  + {item}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
