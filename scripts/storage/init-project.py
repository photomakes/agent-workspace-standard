#!/usr/bin/env python3
"""Cross-platform project scaffolder for Agent Workspace Standard.

Usage:
  python3 init-project.py --selftest
  python3 init-project.py /path/to/new-project [--name my-app] [--mirror /path/to/mirrors] [--antigravity] [--no-git]
Проверка: python3 scripts/storage/init-project.py --selftest
"""
# sync-version: 1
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
    init_git: bool = True,
    today: str | None = None,
) -> list[str]:
    project_dir = project_dir.resolve()
    proj_name = name or project_dir.name
    day = today or dt.date.today().isoformat()
    created: list[str] = []

    project_dir.mkdir(parents=True, exist_ok=True)

    agents_md = f"""# Правила проекта `{proj_name}`

## 1. Стадия и суть проекта

`{proj_name}` — описание проекта (заполнить в 2–3 строки).

**На старте сессии прочитать `_wiki/threads-open.md`.**

## 2. Таблица раскладки

| Появилось | Куда |
|---|---|
| Знание о проекте: разбор, замер, сравнение | `_wiki/research/` |
| Решение владельца (с цитатой и датой) | `_wiki/decisions/` |
| Хроника крупной сессии | `_wiki/sessions/session-YYYY-MM-DD-<тема>.md` |
| Активная задача / отложенная до даты | `_wiki/threads-open.md` / `_wiki/threads-parked.md` |
| Поведенческое правило проекта / подпапки | Корневой `AGENTS.md` · для подпапки — `<подпапка>/AGENTS.md` |
| Скрипт ассистента, нужный > 1 раза | `_ai/scripts/<назначение>/` + README |
| Одноразовая работа, задание, отчёт | `_ai/tasks/YYYY-MM-DD-<тема>/` |
| Секрет (токен, пароль, ключ API) | Переменная окружения ОС или `.secrets/` (вне git) |
| Документ для внешнего читателя (по событию) | `docs/` |

## 3. Можно без спроса / только со спросом

- **Можно без спроса:** читать файлы проекта, обновлять `_wiki/`, запускать тесты и проверки, делать локальные поимённые коммиты.
- **Только со спросом:** `git push`, деплой, изменения прод-БД/домена/денег, удаление файлов.

## 4. Жёсткие правила и запреты проекта

- Пороги `_wiki/threads-open.md`: ≤ 25 КБ, ≤ 12 непустых строк на пункт, активных задач ⏳ > 5 / ⚠ > 10.
- История правок живых страниц выносится в `_wiki/history/<имя>.md`, не вниз живого файла.

## 5. Подконтрольные папки

Нет.

## 6. Отклонения от стандарта и почему

Нет.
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
    print("init-project.py --selftest: PASS (scaffold + idempotency + mirror verified)")
    return 0


def main(argv: list[str] | None = None) -> int:
    configure_stdio()
    parser = argparse.ArgumentParser(description="Initialize a new project following Agent Workspace Standard.")
    parser.add_argument("project", nargs="?", type=Path, help="Path to new project directory.")
    parser.add_argument("--name", help="Project name (defaults to directory name).")
    parser.add_argument("--mirror", type=Path, default=None, help="Optional root directory for bare git mirrors.")
    parser.add_argument("--antigravity", action="store_true", help="Create .agents/rules/wiki.md adapter.")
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
        init_git=not args.no_git,
    )
    print(f"Initialized {args.project.resolve()}: created {len(created)} item(s)")
    for item in created:
        print(f"  + {item}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
