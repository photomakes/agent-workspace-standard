#!/usr/bin/env python3
"""Cross-platform task mover for _wiki/threads-open.md (close to history/, park with wake_after, or get next §N).

Usage:
  python3 threads-tool.py --selftest
  python3 threads-tool.py --project . --next-id
  python3 threads-tool.py --project . --close 5 --note "done"
  python3 threads-tool.py --project . --park 7 --wake-after 2027-01-15
Проверка: python3 scripts/storage/threads-tool.py --selftest
"""
# sync-version: 1
from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
import tempfile
from pathlib import Path

SECTION_NUM_RE = re.compile(r"^#{2,3}\s+(?:~~\s*)?(?:✅\s*)?(?:~~\s*)?§(\d+)(?=[\s.,:/(~-]|$)", re.MULTILINE)


def configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def next_section_num(wiki_dir: Path) -> int:
    candidates: list[Path] = []
    for name in ("threads-open.md", "threads-parked.md", "threads-delegated.md"):
        p = wiki_dir / name
        if p.is_file():
            candidates.append(p)
    hist_dir = wiki_dir / "history"
    if hist_dir.is_dir():
        candidates.extend(sorted(hist_dir.glob("threads-closed-*.md")))
    nums: list[int] = []
    for p in candidates:
        txt = p.read_text(encoding="utf-8", errors="replace")
        for m in SECTION_NUM_RE.finditer(txt):
            nums.append(int(m.group(1)))
    return (max(nums) + 1) if nums else 1


def _extract_item(open_path: Path, item_id: str) -> tuple[str, str]:
    lines = open_path.read_text(encoding="utf-8").splitlines()
    clean_id = item_id.lstrip("§").strip()
    target_re = re.compile(r"^##\s+§" + re.escape(clean_id) + r"(?=[\s.,:/]|$)")

    start_i = None
    in_fence = False
    for i, ln in enumerate(lines):
        if ln.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if not in_fence and target_re.match(ln):
            start_i = i
            break
    if start_i is None:
        raise KeyError(f"Пункт §{clean_id} не найден в {open_path}")

    end_i = len(lines)
    in_fence_end = False
    for j in range(start_i + 1, len(lines)):
        if lines[j].lstrip().startswith("```"):
            in_fence_end = not in_fence_end
            continue
        if not in_fence_end and lines[j].startswith("## "):
            end_i = j
            break
    block = "\n".join(lines[start_i:end_i]).strip()
    rest_lines = lines[:start_i] + lines[end_i:]
    cleaned_rest = re.sub(r"\n{3,}", "\n\n", "\n".join(rest_lines)).rstrip() + "\n"
    return block, cleaned_rest


def close_thread(project_dir: Path, item_id: str, *, note: str = "", date_str: str | None = None) -> Path:
    wiki_dir = project_dir / "_wiki"
    open_path = wiki_dir / "threads-open.md"
    day = date_str or dt.date.today().isoformat()
    dt.date.fromisoformat(day)
    ym = day[:7]

    block, rest = _extract_item(open_path, item_id)
    blines = block.splitlines()
    head = blines[0]
    if "✅" not in head:
        head = re.sub(r"^(##\s+§[^\s]+)", r"\1 ✅", head, count=1)
    extra = [f"- **Закрыто:** {day}" + (f" — {note}" if note else "")]
    closed_block = "\n".join([head, *blines[1:], *extra])

    hist_path = wiki_dir / "history" / f"threads-closed-{ym}.md"
    hist_path.parent.mkdir(parents=True, exist_ok=True)
    if hist_path.is_file():
        old = hist_path.read_text(encoding="utf-8").rstrip()
        hlines = old.splitlines()
        ins_i = None
        in_f = False
        for i, ln in enumerate(hlines):
            if ln.lstrip().startswith("```"):
                in_f = not in_f
                continue
            if not in_f and ln.startswith("## "):
                ins_i = i
                break
        if ins_i is not None:
            head_part = "\n".join(hlines[:ins_i]).rstrip()
            tail_part = "\n".join(hlines[ins_i:])
            new_hist = (f"{head_part}\n\n" if head_part else "") + f"{closed_block}\n\n{tail_part}\n"
        else:
            new_hist = f"{old}\n\n{closed_block}\n"
    else:
        new_hist = f"# Закрытые задачи ({ym})\n\n{closed_block}\n"

    hist_path.write_text(new_hist, encoding="utf-8", newline="\n")
    open_path.write_text(rest, encoding="utf-8", newline="\n")
    return hist_path


def park_thread(
    project_dir: Path,
    item_id: str,
    *,
    wake_after: str | None = None,
    wake_event: str | None = None,
) -> Path:
    if bool(wake_after) == bool(wake_event):
        raise ValueError("Укажи ровно одно: --wake-after YYYY-MM-DD или --wake-event <условие>")
    if wake_after:
        dt.date.fromisoformat(wake_after)

    wiki_dir = project_dir / "_wiki"
    open_path = wiki_dir / "threads-open.md"
    parked_path = wiki_dir / "threads-parked.md"

    block, rest = _extract_item(open_path, item_id)
    wake_line = f"- wake_after: {wake_after}" if wake_after else f"- **Событие пробуждения:** {wake_event}"
    parked_block = f"{block}\n{wake_line}"

    if parked_path.is_file():
        old = parked_path.read_text(encoding="utf-8").rstrip()
        new_parked = f"{old}\n\n{parked_block}\n"
    else:
        new_parked = f"# Отложенные задачи\n\n{parked_block}\n"

    parked_path.write_text(new_parked, encoding="utf-8", newline="\n")
    open_path.write_text(rest, encoding="utf-8", newline="\n")
    return parked_path


def selftest() -> int:
    with tempfile.TemporaryDirectory(prefix="threads-tool-selftest-") as tmp:
        proj = Path(tmp) / "demo"
        wiki = proj / "_wiki"
        wiki.mkdir(parents=True)
        (wiki / "threads-open.md").write_text(
            "# Активные задачи\n\n## §1 Первая\n- Деталь 1\n\n## §2 Вторая\n- Деталь 2\n",
            encoding="utf-8",
            newline="\n",
        )
        assert next_section_num(wiki) == 3

        hp = close_thread(proj, "1", note="готово", date_str="2026-12-06")
        assert hp.name == "threads-closed-2026-12.md"
        assert "## §1 ✅ Первая" in hp.read_text(encoding="utf-8")
        assert "§1" not in (wiki / "threads-open.md").read_text(encoding="utf-8")

        pp = park_thread(proj, "2", wake_after="2027-01-15")
        assert "wake_after: 2027-01-15" in pp.read_text(encoding="utf-8")
        assert "§2" not in (wiki / "threads-open.md").read_text(encoding="utf-8")
        assert next_section_num(wiki) == 3

        try:
            close_thread(proj, "99", date_str="2026-12-06")
            raise AssertionError("Expected KeyError for missing §99")
        except KeyError:
            pass
    print("threads-tool.py --selftest: PASS (next-id + close + park + missing-id verified)")
    return 0


def main(argv: list[str] | None = None) -> int:
    configure_stdio()
    parser = argparse.ArgumentParser(description="Move tasks between threads-open.md, threads-parked.md, and history/.")
    parser.add_argument("--project", type=Path, default=Path("."), help="Project directory path.")
    parser.add_argument("--next-id", action="store_true", help="Print next free §N.")
    parser.add_argument("--close", metavar="ID", help="Close task §ID into history/threads-closed-YYYY-MM.md.")
    parser.add_argument("--note", default="", help="Optional closing summary.")
    parser.add_argument("--date", default=None, help="Close date YYYY-MM-DD (defaults to today).")
    parser.add_argument("--park", metavar="ID", help="Park task §ID into threads-parked.md.")
    parser.add_argument("--wake-after", default=None, help="Wake date YYYY-MM-DD (for --park).")
    parser.add_argument("--wake-event", default=None, help="Wake event description (for --park).")
    parser.add_argument("--selftest", action="store_true", help="Run built-in self-test.")
    args = parser.parse_args(argv)

    if args.selftest:
        return selftest()

    proj = args.project.resolve()
    if args.next_id:
        print(f"§{next_section_num(proj / '_wiki')}")
        return 0
    if args.close:
        hp = close_thread(proj, args.close, note=args.note, date_str=args.date)
        print(f"Закрыто §{args.close.lstrip('§')} -> {hp}")
        return 0
    if args.park:
        pp = park_thread(proj, args.park, wake_after=args.wake_after, wake_event=args.wake_event)
        print(f"Отложено §{args.park.lstrip('§')} -> {pp}")
        return 0

    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
