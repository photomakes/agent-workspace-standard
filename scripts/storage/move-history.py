#!/usr/bin/env python3
"""Move inline ## История sections out of live Markdown files into history/<filename>.md.

Usage:
  python3 move-history.py --selftest
  python3 move-history.py /path/to/file_or_dir [--write] [--skills-mode]
Проверка: python3 scripts/storage/move-history.py --selftest
"""
# sync-version: 1
from __future__ import annotations

import argparse
import re
import sys
import tempfile
from pathlib import Path

HIST_RE = re.compile(r"^##\s+История(\s|$)", re.IGNORECASE)
SPLIT_UPD = re.compile(r"\s+·\s+|\s*(?=Ранее:)")
UPD_MAX = 200


def configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def extract_sections(text: str) -> tuple[str, list[str]]:
    chunks: list[str] = []
    while True:
        lines = text.splitlines(keepends=True)
        in_fence = False
        idx = None
        for i, ln in enumerate(lines):
            if ln.lstrip().startswith("```"):
                in_fence = not in_fence
                continue
            if not in_fence and HIST_RE.match(ln):
                idx = i
                break
        if idx is None:
            break
        in_fence_end = False
        end = len(lines)
        for j in range(idx + 1, len(lines)):
            if lines[j].lstrip().startswith("```"):
                in_fence_end = not in_fence_end
                continue
            if not in_fence_end and lines[j].startswith("## "):
                end = j
                break
        chunk = "".join(lines[idx:end]).strip()
        if chunk:
            chunks.append(chunk)
        text = "".join(lines[:idx] + lines[end:]).rstrip() + "\n"
    return text, chunks


def trim_updated_header(text: str) -> tuple[str, list[str]]:
    lines = text.splitlines()
    idx = None
    in_fence = False
    for i, ln in enumerate(lines):
        if ln.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        if ln.startswith("## "):
            break
        if ln.startswith("**Обновлено:**"):
            idx = i
            break
    if idx is None:
        return text, []
    val = lines[idx][len("**Обновлено:**") :].strip()
    parts = [p.strip(" .;") for p in SPLIT_UPD.split(val) if p.strip(" .;")]
    if len(parts) <= 1 and len(val) <= UPD_MAX:
        return text, []
    first = parts[0]
    if len(first) <= UPD_MAX:
        lines[idx] = f"**Обновлено:** {first}."
        moved = parts[1:]
    else:
        cut = first[:160].rstrip(" ,;:(—-")
        lines[idx] = f"**Обновлено:** {cut}… (полная история в history/)."
        moved = parts
    moved_lines = ["- " + re.sub(r"^Ранее:\s*", "", p) + "." for p in moved]
    return "\n".join(lines).rstrip() + "\n", moved_lines


def resolve_history_path(md_path: Path, skills_mode: bool) -> Path:
    md_path = md_path.resolve()
    if skills_mode and md_path.name == "SKILL.md":
        return md_path.parent.parent / "history" / f"{md_path.parent.name}.md"
    parts_lower = [pt.lower() for pt in md_path.parts]
    if "_wiki" in parts_lower:
        w_idx = parts_lower.index("_wiki")
        wiki_root = Path(*md_path.parts[: w_idx + 1])
        return wiki_root / "history" / md_path.name
    return md_path.parent / "history" / md_path.name


def process_file(md_path: Path, write: bool, skills_mode: bool) -> bool:
    md_path = md_path.resolve()
    if any(pt.lower() in ("history", "archive", "sessions", ".git") for pt in md_path.parts[:-1]):
        return False
    orig = md_path.read_text(encoding="utf-8")
    body, chunks = extract_sections(orig)
    body, moved_upd = trim_updated_header(body)
    if moved_upd:
        chunks.append("## Перенесено из шапки «Обновлено»\n\n" + "\n".join(moved_upd))
    if not chunks:
        return False

    hist_path = resolve_history_path(md_path, skills_mode=skills_mode)
    if write:
        hist_path.parent.mkdir(parents=True, exist_ok=True)
        joined = "\n\n---\n\n".join(chunks)
        if hist_path.exists():
            prev = hist_path.read_text(encoding="utf-8").rstrip()
            hist_content = f"{prev}\n\n---\n\n{joined}\n"
        else:
            title = md_path.parent.name if (skills_mode and md_path.name == "SKILL.md") else md_path.stem
            hist_content = f"# История изменений: {title}\n\n{joined}\n"
        hist_path.write_text(hist_content, encoding="utf-8", newline="\n")
        md_path.write_text(body, encoding="utf-8", newline="\n")
    print(f"  {'[WRITE]' if write else '[DRY]'} {md_path} -> {hist_path} ({len(chunks)} блок(ов))")
    return True


def selftest() -> int:
    with tempfile.TemporaryDirectory(prefix="move-history-selftest-") as tmp:
        root = Path(tmp)
        wdoc = root / "proj" / "_wiki" / "decisions" / "doc.md"
        wdoc.parent.mkdir(parents=True)
        wdoc.write_text(
            "# Doc\n\n```md\n## История\nпример в коде\n```\n\n## История\n- 2026-12-06 — реально\n",
            encoding="utf-8",
            newline="\n",
        )
        assert process_file(wdoc, write=True, skills_mode=False) is True
        assert (root / "proj" / "_wiki" / "history" / "doc.md").is_file()
        assert "пример в коде" in wdoc.read_text(encoding="utf-8")
        assert "2026-12-06 — реально" not in wdoc.read_text(encoding="utf-8")
    print("move-history.py --selftest: PASS (history extraction + code-fence ignore + _wiki/history/ verified)")
    return 0


def main(argv: list[str] | None = None) -> int:
    configure_stdio()
    parser = argparse.ArgumentParser(description="Move inline ## История sections into history/<filename>.md.")
    parser.add_argument("target", nargs="?", type=Path, help="File or directory to process.")
    parser.add_argument("--write", action="store_true", help="Apply changes (dry-run without flag).")
    parser.add_argument("--skills-mode", action="store_true", help="Write SKILL.md history to skills/history/<name>.md.")
    parser.add_argument("--selftest", action="store_true", help="Run built-in self-test.")
    args = parser.parse_args(argv)

    if args.selftest:
        return selftest()
    if not args.target:
        parser.error("Provide target path or --selftest")

    target = args.target.resolve()
    if not target.exists():
        print(f"⚠ путь не найден: {target}", file=sys.stderr)
        return 1
    files = [target] if target.is_file() else sorted(target.rglob("*.md"))
    touched = sum(1 for f in files if process_file(f, write=args.write, skills_mode=args.skills_mode))
    print(f"Итого затронуто: {touched} (write={args.write})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
