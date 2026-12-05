#!/usr/bin/env python3
"""Cross-platform detector of duplicate knowledge and repeated rules across projects.

Finds:
1. Pages in <project>/_wiki/ that duplicate pages already promoted to _llm-wiki/wiki/ or global AGENTS.md.
2. Repeated bullet rules appearing in >= --min-projects (default 3) different projects (candidates for global promotion).

Usage:
  python3 find-promoted-duplicates.py --selftest
  python3 find-promoted-duplicates.py --root /path/to/workspace [--global-agents /path/to/AGENTS.md]
"""
from __future__ import annotations

import argparse
import re
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

SKIP_NAMES = {
    "readme.md",
    "index.md",
    "log.md",
    "agents.md",
    "threads-open.md",
    "threads-parked.md",
    "threads-delegated.md",
}
STOP_WORDS = {
    "правила",
    "проекта",
    "общие",
    "индекс",
    "журнал",
    "паспорт",
    "стандарт",
    "раздел",
    "данные",
    "список",
    "задачи",
    "отчёт",
    "проверка",
    "работа",
    "работы",
    "проект",
    "project",
    "rules",
    "general",
    "index",
    "notes",
    "tasks",
}


def configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def safe_read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        sys.stderr.write(f"warning: cannot read {path}: {exc}\n")
        return None


def normalize_title(text: str) -> set[str]:
    words = re.findall(r"[а-яёa-z0-9]{4,}", text.lower())
    return {w for w in words if w not in STOP_WORDS}


def first_h1(path: Path) -> str:
    txt = safe_read_text(path)
    if txt is None:
        return path.stem
    lines = txt.splitlines()
    start = 0
    if lines and lines[0].strip() == "---":
        for i in range(1, len(lines)):
            if lines[i].strip() == "---":
                start = i + 1
                break
    for ln in lines[start : start + 25]:
        if ln.startswith("# "):
            return ln[2:].strip()
    return path.stem


def collect_global_targets(workspace_root: Path, global_agents: Path | None) -> list[tuple[str, str, set[str]]]:
    targets: list[tuple[str, str, set[str]]] = []
    llm_wiki = workspace_root / "_llm-wiki"
    if (llm_wiki / "wiki").is_dir():
        for p in sorted((llm_wiki / "wiki").rglob("*.md")):
            rel = p.relative_to(llm_wiki)
            if "history" in rel.parts or p.name.lower() in SKIP_NAMES:
                continue
            h1 = first_h1(p)
            toks = normalize_title(h1 + " " + p.stem.replace("-", " "))
            # Always keep page by stem so short-word names like ssh-vpn.md still match by filename
            targets.append((rel.as_posix(), p.stem.lower(), toks))
    if global_agents and global_agents.is_file():
        txt = safe_read_text(global_agents)
        if txt:
            for ln in txt.splitlines():
                if ln.startswith("## "):
                    h = ln[3:].strip()
                    toks = normalize_title(h)
                    if len(toks) >= 2:
                        targets.append((f"global-AGENTS.md#{h}", "", toks))
    return targets


def scan_duplicates(
    workspace_root: Path,
    global_agents: Path | None = None,
    min_projects: int = 3,
) -> tuple[list[str], list[str]]:
    targets = collect_global_targets(workspace_root, global_agents)
    promoted_hits: list[str] = []
    cross_project_rules: dict[str, set[str]] = defaultdict(set)

    for proj in sorted(workspace_root.iterdir()):
        if not proj.is_dir() or proj.name.startswith(("_", ".")):
            continue

        wiki_dir = proj / "_wiki"
        if wiki_dir.is_dir():
            for md in sorted(wiki_dir.rglob("*.md")):
                rel = md.relative_to(wiki_dir)
                if "history" in rel.parts or "sessions" in rel.parts or md.name.lower() in SKIP_NAMES:
                    continue
                stem = md.stem.lower()
                h1 = first_h1(md)
                toks = normalize_title(h1 + " " + stem.replace("-", " "))
                for t_name, t_stem, t_toks in targets:
                    if t_stem and stem == t_stem:
                        promoted_hits.append(f"{proj.name}/_wiki/{rel.as_posix()} == {t_name} (совпало имя файла)")
                        break
                    if len(toks) >= 3 and len(t_toks) >= 3:
                        inter = toks & t_toks
                        ratio = len(inter) / min(len(toks), len(t_toks))
                        if len(inter) >= 3 and ratio >= 0.75:
                            promoted_hits.append(
                                f"{proj.name}/_wiki/{rel.as_posix()} ≈ {t_name} (совпадение заголовка {len(inter)} слов)"
                            )
                            break

        agents = proj / "AGENTS.md"
        if agents.is_file():
            txt = safe_read_text(agents)
            if txt:
                for ln in txt.splitlines():
                    stripped = ln.strip()
                    if (stripped.startswith("- ") or stripped.startswith("* ")) and len(stripped) >= 35:
                        norm = re.sub(r"\s+", " ", stripped[2:].strip().lower()).rstrip(".;")
                        cross_project_rules[norm].add(proj.name)

    candidates: list[str] = []
    for rule_text, projs in sorted(cross_project_rules.items()):
        if len(projs) >= min_projects:
            short = rule_text if len(rule_text) <= 90 else rule_text[:87] + "..."
            candidates.append(f"повторяется в {len(projs)} проектах ({', '.join(sorted(projs))}): «{short}»")

    return promoted_hits, candidates


def run_selftest() -> int:
    with tempfile.TemporaryDirectory(prefix="dup-selftest-") as tmp:
        root = Path(tmp)
        (root / "_llm-wiki" / "wiki" / "tools").mkdir(parents=True)
        (root / "_llm-wiki" / "wiki" / "tools" / "ssh-vpn.md").write_text(
            "---\ntags: [net]\n---\n# SSH VPN\n", encoding="utf-8", newline="\n"
        )
        ga = root / "AGENTS.md"
        ga.write_text("## 1. Коммуникация\n", encoding="utf-8", newline="\n")

        shared_rule = "- Всегда прогонять миграции базы данных на копии перед выкладкой в продакшен.\n"
        for name in ("proj-a", "proj-b", "proj-c"):
            p = root / name
            (p / "_wiki" / "research").mkdir(parents=True)
            (p / "AGENTS.md").write_text(f"# {name}\n\n{shared_rule}", encoding="utf-8", newline="\n")

        (root / "proj-a" / "_wiki" / "research" / "ssh-vpn.md").write_text(
            "# SSH VPN\n", encoding="utf-8", newline="\n"
        )
        (root / "proj-a" / "_wiki" / "research" / "unique-note.md").write_text(
            "# Уникальная заметка\n", encoding="utf-8", newline="\n"
        )

        hits, cands = scan_duplicates(root, ga, min_projects=3)
        assert len(hits) == 1 and "ssh-vpn.md" in hits[0], hits
        assert len(cands) == 1 and "в 3 проектах" in cands[0], cands

    print("find-promoted-duplicates.py --selftest: PASS (short-stem + frontmatter + 3-project rule verified)")
    return 0


def main(argv: list[str] | None = None) -> int:
    configure_stdio()
    parser = argparse.ArgumentParser(description="Detector of promoted duplicates and repeated rules across projects.")
    parser.add_argument("--selftest", action="store_true", help="Run built-in self-test.")
    parser.add_argument("--root", type=Path, help="Path to workspace root containing projects.")
    parser.add_argument("--global-agents", type=Path, help="Optional path to global AGENTS.md.")
    parser.add_argument("--min-projects", type=int, default=3, help="Threshold for repeated-rule candidates (default: 3).")
    args = parser.parse_args(argv)

    if args.selftest:
        return run_selftest()

    if not args.root:
        parser.print_help()
        return 1

    if args.min_projects < 1:
        sys.stderr.write("error: --min-projects must be >= 1\n")
        return 2

    root = args.root.resolve()
    if not root.is_dir():
        sys.stderr.write(f"error: root directory not found: {root}\n")
        return 2

    hits, cands = scan_duplicates(root, args.global_agents, min_projects=args.min_projects)
    for h in hits:
        print(f"⚠ дубль: {h}")
    for c in cands:
        print(f"💡 кандидат в глобальные: {c}")
    if not hits and not cands:
        print("OK: дублей и повторяющихся правил не найдено.")
    return 1 if hits else 0


if __name__ == "__main__":
    raise SystemExit(main())
