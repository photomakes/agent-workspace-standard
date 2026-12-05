#!/usr/bin/env python3
"""Auto-builder for wiki/index.md and ## Оглавление in *reasons*.md + validation of limits, headers, and [[wikilinks]].

Usage:
  python3 wiki-toc.py --selftest
  python3 wiki-toc.py --wiki /path/to/_llm-wiki
  python3 wiki-toc.py --wiki /path/to/_llm-wiki --write
"""
from __future__ import annotations

import argparse
import re
import sys
import tempfile
from pathlib import Path

TOC_START = "<!-- toc:start -->"
TOC_END = "<!-- toc:end -->"
HIST_HEADING_RE = re.compile(r"^##\s+История(\s|$)", re.IGNORECASE)
WIKILINK_RE = re.compile(r"\[\[([^\]|#]+)(?:[|#][^\]]*)?\]\]")
INLINE_CODE_RE = re.compile(r"`[^`\n]+`")

LIMIT_WIKI_BYTES = 60_000
LIMIT_SKILL_LINES = 500
LIMIT_REASONS_SEC_BYTES = 8_000
LIMIT_HEADER_LINES = 25
LIMIT_SUT_CHARS = 200
LIMIT_ISHCHUT_CHARS = 150
LIMIT_LINE_CHARS = 480


def configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def slugify_anchor(heading: str) -> str:
    s = heading.strip().lower()
    s = re.sub(r"[^\w\s-]", "", s, flags=re.UNICODE)
    s = re.sub(r"\s+", "-", s).strip("-")
    return s


def iter_non_fenced_lines(lines: list[str]) -> list[str]:
    out: list[str] = []
    in_fence = False
    for ln in lines:
        if ln.strip().startswith("```"):
            in_fence = not in_fence
            continue
        if not in_fence:
            out.append(ln)
    return out


def parse_page_meta(path: Path) -> dict[str, object]:
    text = path.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    h1 = path.stem
    found_h1 = False
    sut = ""
    ishchut = ""
    first_h2 = len(lines)
    in_fence = False
    for i, ln in enumerate(lines):
        if ln.strip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        if not found_h1 and ln.startswith("# "):
            h1 = ln[2:].strip()
            found_h1 = True
        if ln.startswith("## ") and first_h2 == len(lines):
            first_h2 = i
        if i < LIMIT_HEADER_LINES:
            if ln.startswith("**Суть:**"):
                sut = ln[len("**Суть:**") :].strip()
            elif ln.startswith("**Ищут:**"):
                ishchut = ln[len("**Ищут:**") :].strip()
    return {
        "h1": h1,
        "sut": sut,
        "ishchut": ishchut,
        "first_h2": first_h2,
        "size": path.stat().st_size,
        "lines": lines,
        "text": text,
    }


def iter_live_wiki_pages(wiki_dir: Path) -> list[Path]:
    pages: list[Path] = []
    if not wiki_dir.is_dir():
        return pages
    for p in sorted(wiki_dir.rglob("*.md")):
        rel = p.relative_to(wiki_dir)
        if "history" in rel.parts or rel.name in ("index.md", "log.md"):
            continue
        if len(rel.parts) < 2:
            continue
        pages.append(p)
    return pages


def format_index_line(wiki_dir: Path, path: Path, meta: dict[str, object]) -> str:
    rel = path.relative_to(wiki_dir).as_posix()
    stem = path.stem
    h1 = str(meta["h1"])
    sut = str(meta["sut"])
    ishchut = str(meta["ishchut"])
    parts = [f"- [[{stem}]] · `wiki/{rel}` — **{h1}**"]
    if sut:
        parts.append(f"— {sut}")
    if ishchut:
        parts.append(f"*Ищут:* {ishchut}")
    line = " ".join(parts)
    if len(line) > LIMIT_LINE_CHARS:
        line = line[: LIMIT_LINE_CHARS - 2].rstrip() + " …"
    return line


def build_wiki_toc(wiki_dir: Path) -> str:
    by_sec: dict[str, list[Path]] = {}
    for p in iter_live_wiki_pages(wiki_dir):
        sec = p.relative_to(wiki_dir).parts[0]
        by_sec.setdefault(sec, []).append(p)

    out: list[str] = []
    for sec in sorted(by_sec.keys()):
        out.append(f"## {sec}")
        out.append("")
        for p in by_sec[sec]:
            out.append(format_index_line(wiki_dir, p, parse_page_meta(p)))
        out.append("")
    return "\n".join(out).rstrip()


def update_toc_block(path: Path, new_block: str, write: bool) -> bool:
    if not path.is_file():
        if write:
            path.write_text(f"# Оглавление\n\n{TOC_START}\n{new_block}\n{TOC_END}\n", encoding="utf-8", newline="\n")
        return True
    txt = path.read_text(encoding="utf-8", errors="replace")
    start_idx = txt.find(TOC_START)
    end_idx = txt.find(TOC_END, start_idx + len(TOC_START)) if start_idx != -1 else -1
    if start_idx != -1 and end_idx != -1:
        before = txt[:start_idx]
        after = txt[end_idx + len(TOC_END) :]
        updated = f"{before}{TOC_START}\n{new_block}\n{TOC_END}{after}"
    else:
        updated = txt.rstrip() + f"\n\n{TOC_START}\n{new_block}\n{TOC_END}\n"
    if updated != txt:
        if write:
            path.write_text(updated, encoding="utf-8", newline="\n")
        return True
    return False


def check_wiki(wiki_root: Path, write: bool = False) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warns: list[str] = []
    if not wiki_root.is_dir():
        return [f"⚠ папка вики не найдена: {wiki_root}"], []

    wiki_dir = wiki_root / "wiki"
    pages = iter_live_wiki_pages(wiki_dir)
    known_stems = {p.stem.lower() for p in pages} | {"index", "log"}

    for p in pages:
        meta = parse_page_meta(p)
        rel = p.relative_to(wiki_root).as_posix()
        sz = int(meta["size"])
        if sz > LIMIT_WIKI_BYTES:
            errors.append(f"⚠ {rel}: {sz} Б > {LIMIT_WIKI_BYTES} Б")
        if not meta["sut"]:
            warns.append(f"⏳ {rel}: нет строки **Суть:** в шапке")
        elif len(str(meta["sut"])) > LIMIT_SUT_CHARS:
            warns.append(f"⏳ {rel}: **Суть:** длиннее {LIMIT_SUT_CHARS} знаков")
        if len(str(meta["ishchut"])) > LIMIT_ISHCHUT_CHARS:
            warns.append(f"⏳ {rel}: **Ищут:** длиннее {LIMIT_ISHCHUT_CHARS} знаков")
        if int(meta["first_h2"]) > LIMIT_HEADER_LINES:
            warns.append(f"⏳ {rel}: шапка до первого ## > {LIMIT_HEADER_LINES} строк")

        raw_lines = meta["lines"]
        assert isinstance(raw_lines, list)
        plain_lines = iter_non_fenced_lines([str(x) for x in raw_lines])

        for ln in plain_lines:
            if HIST_HEADING_RE.match(ln):
                errors.append(f"⚠ {rel}: найден раздел '## История' в живой странице (вынести в history/)")
            cleaned = INLINE_CODE_RE.sub("", ln)
            for m in WIKILINK_RE.finditer(cleaned):
                target = m.group(1).strip()
                if target.lower() not in known_stems:
                    errors.append(f"⚠ {rel}: битая вики-ссылка [[{target}]]")

        if "reasons" in p.name.lower():
            toc_lines: list[str] = []
            cur_sec_title = ""
            cur_sec_buf: list[str] = []
            for ln in plain_lines:
                if ln.startswith("## ") and ln.strip() != "## Оглавление":
                    if cur_sec_title and len("\n".join(cur_sec_buf).encode("utf-8")) > LIMIT_REASONS_SEC_BYTES:
                        warns.append(f"⏳ {rel} ({cur_sec_title}): секция > {LIMIT_REASONS_SEC_BYTES} Б")
                    cur_sec_title = ln[3:].strip()
                    cur_sec_buf = [ln]
                    toc_lines.append(f"- [{cur_sec_title}](#{slugify_anchor(cur_sec_title)})")
                elif cur_sec_title:
                    cur_sec_buf.append(ln)
            if cur_sec_title and len("\n".join(cur_sec_buf).encode("utf-8")) > LIMIT_REASONS_SEC_BYTES:
                warns.append(f"⏳ {rel} ({cur_sec_title}): секция > {LIMIT_REASONS_SEC_BYTES} Б")
            if toc_lines:
                changed = update_toc_block(p, "\n".join(toc_lines), write=write)
                if changed and not write:
                    warns.append(f"⏳ {rel}: оглавление устарело (запустите с --write)")

    if wiki_dir.is_dir():
        idx = wiki_dir / "index.md"
        changed = update_toc_block(idx, build_wiki_toc(wiki_dir), write=write)
        if changed and not write:
            warns.append("⏳ wiki/index.md: оглавление устарело (запустите с --write)")

    skills_dir = wiki_root / "skills"
    if skills_dir.is_dir():
        for sk in sorted(skills_dir.rglob("SKILL.md")):
            rel = sk.relative_to(skills_dir)
            if "history" in rel.parts or "candidates" in rel.parts:
                continue
            nlines = len(sk.read_text(encoding="utf-8", errors="replace").splitlines())
            if nlines > LIMIT_SKILL_LINES:
                errors.append(f"⚠ skills/{rel.as_posix()}: {nlines} строк > {LIMIT_SKILL_LINES}")

    return errors, warns


def selftest() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "wiki" / "engineering").mkdir(parents=True)
        (root / "wiki" / "index.md").write_text(
            f"# Index\n\n{TOC_START}\n{TOC_END}\n", encoding="utf-8", newline="\n"
        )
        (root / "wiki" / "engineering" / "sample.md").write_text(
            "# Sample\n\n**Суть:** Тестовая страница.\n**Ищут:** тест.\n\n"
            "Пример кода `[[ignored-inline]]` и блок:\n"
            "```bash\nif [[ -f foo ]]; then echo ok; fi\n## История\n```\n\n"
            "Настоящая ссылка на [[nonexistent-page]].\n\n## История\nСтарое.\n",
            encoding="utf-8",
            newline="\n",
        )
        errors, warns = check_wiki(root, write=False)
        joined_e = "\n".join(errors)
        joined_w = "\n".join(warns)
        assert "битая вики-ссылка [[nonexistent-page]]" in joined_e, joined_e
        assert "ignored-inline" not in joined_e, joined_e
        assert "-f foo" not in joined_e, joined_e
        assert joined_e.count("## История") == 1, joined_e
        assert "wiki/index.md: оглавление устарело" in joined_w, joined_w

        check_wiki(root, write=True)
        idx_txt = (root / "wiki" / "index.md").read_text(encoding="utf-8")
        assert "[[sample]]" in idx_txt, idx_txt

        # Nonexistent wiki root must error
        ne, _ = check_wiki(root / "missing-wiki", write=False)
        assert any("не найдена" in x for x in ne), ne
    print("wiki-toc.py --selftest: PASS (6 detectors + code-fence ignore + --write verified)")
    return 0


def main() -> int:
    configure_stdio()
    parser = argparse.ArgumentParser(description="Wiki index builder and validator.")
    parser.add_argument("--selftest", action="store_true", help="Run built-in self-test.")
    parser.add_argument("--wiki", type=Path, help="Path to _llm-wiki root directory.")
    parser.add_argument("--write", action="store_true", help="Write updated index.md and reasons TOCs.")
    args = parser.parse_args()

    if args.selftest:
        return selftest()

    if not args.wiki:
        parser.print_help()
        return 1

    errors, warns = check_wiki(args.wiki.resolve(), write=args.write)
    for e in errors:
        print(e)
    for w in warns:
        print(w)
    if not errors and not warns:
        print("OK: вики-оглавление и проверки чистые.")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
