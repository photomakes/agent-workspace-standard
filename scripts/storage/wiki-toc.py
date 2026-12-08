#!/usr/bin/env python3
"""Auto-builder for wiki/index.md, skills/candidates/index.md, project _wiki/index.md (with toc markers and subfolders), and ## Оглавление in *reasons*.md + validation.

Usage:
  python3 wiki-toc.py --selftest
  python3 wiki-toc.py --wiki /path/to/_llm-wiki [--write]
  python3 wiki-toc.py --project /path/to/project [--write]
"""
# sync-version: 4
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
ROTATED_LOG_RE = re.compile(r"^log-\d{4}-\d{2}\.md$", re.IGNORECASE)

PROJECT_SECTION_ORDER = [
    ("", "Каркас и реестры"),
    ("decisions", "Решения"),
    ("research", "Исследования"),
    ("drafts", "Черновики"),
]
PROJECT_CORE_FILES = ("README.md", "AGENTS.md", "threads-open.md", "threads-parked.md", "threads-delegated.md", "log.md")

LIMIT_WIKI_BYTES = 60_000
LIMIT_CANDIDATE_BYTES = 40_000
LIMIT_SKILL_LINES = 500
LIMIT_SKILL_DESC_WARN = 350
LIMIT_SKILL_DESC_ERR = 500
LIMIT_SKILL_DESC_TOTAL_WARN = 8_500
LIMIT_SKILL_DESC_TOTAL_ERR = 10_000
LIMIT_REASONS_SEC_BYTES = 8_000
LIMIT_HEADER_LINES = 25
LIMIT_SUT_CHARS = 200
LIMIT_ISHCHUT_CHARS = 150
LIMIT_LINE_CHARS = 480

TABLE_SEP_RE = re.compile(r"^\|\s*:?-{3,}:?\s*\|")
YAML_BLOCK_SCALAR_RE = re.compile(r"^[>|][+-]?\d*(?:\s+#.*)?$")
STUB_MARKER_RE = re.compile(r"ЗАГЛУШКА", re.IGNORECASE)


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
        total_desc_chars = 0
        for d in sorted(skills_dir.iterdir()):
            if not d.is_dir() or d.name.startswith(".") or d.name in ("candidates", "history"):
                continue
            sk = d / "SKILL.md"
            if not sk.is_file():
                errors.append(f"⚠ skills/{d.name}: отсутствует SKILL.md")
                continue
            txt = sk.read_text(encoding="utf-8", errors="replace")
            nlines = len(txt.splitlines())
            nv, dv = parse_skill_frontmatter(txt)
            if nv != d.name:
                errors.append(f"⚠ skills/{d.name}/SKILL.md: name={nv!r} не совпадает с именем папки")
            if not dv:
                errors.append(f"⚠ skills/{d.name}/SKILL.md: пустой description")
            else:
                total_desc_chars += len(dv)
                if len(dv) > LIMIT_SKILL_DESC_ERR:
                    errors.append(f"⚠ skills/{d.name}/SKILL.md: description {len(dv)} симв. > {LIMIT_SKILL_DESC_ERR}")
                elif len(dv) > LIMIT_SKILL_DESC_WARN:
                    warns.append(f"⏳ skills/{d.name}/SKILL.md: description {len(dv)} симв. > {LIMIT_SKILL_DESC_WARN}")
            if nlines > LIMIT_SKILL_LINES:
                errors.append(f"⚠ skills/{d.name}/SKILL.md: {nlines} строк > {LIMIT_SKILL_LINES}")
        if total_desc_chars > LIMIT_SKILL_DESC_TOTAL_ERR:
            errors.append(f"⚠ skills/: суммарный description {total_desc_chars} симв. > {LIMIT_SKILL_DESC_TOTAL_ERR}")
        elif total_desc_chars > LIMIT_SKILL_DESC_TOTAL_WARN:
            warns.append(f"⏳ skills/: суммарный description {total_desc_chars} симв. > {LIMIT_SKILL_DESC_TOTAL_WARN}")

        cand_dir = skills_dir / "candidates"
        if cand_dir.is_dir():
            c_idx = cand_dir / "index.md"
            c_changed = update_toc_block(c_idx, build_candidates_toc(cand_dir), write=write)
            if c_changed and not write:
                warns.append("⏳ skills/candidates/index.md: оглавление устарело (запустите с --write)")
            for cp in iter_live_candidates(cand_dir):
                sz = cp.stat().st_size
                if sz > LIMIT_CANDIDATE_BYTES:
                    errors.append(f"⚠ skills/candidates/{cp.name}: {sz} Б > {LIMIT_CANDIDATE_BYTES} Б")
                head5 = "\n".join(cp.read_text(encoding="utf-8", errors="replace").splitlines()[:5])
                if STUB_MARKER_RE.search(head5):
                    errors.append(f"⚠ skills/candidates/{cp.name}: файл-заглушка в живой папке (перенести в history/)")

    return errors, warns


def _unquote_yaml_scalar(val: str) -> str:
    s = val.strip()
    if len(s) >= 2 and s[0] == '"' and s[-1] == '"':
        inner = s[1:-1]
        return inner.replace(r'\"', '"').replace(r"\\", "\\").replace(r"\n", "\n")
    if len(s) >= 2 and s[0] == "'" and s[-1] == "'":
        return s[1:-1].replace("''", "'")
    return s


def parse_skill_frontmatter(text: str) -> tuple[str, str]:
    clean = text.lstrip("\ufeff")
    m = re.match(r"^---\r?\n(.*?)\r?\n---", clean, re.S)
    if not m:
        return "", ""
    fm = m.group(1)
    name = ""
    desc = ""
    m_name = re.search(r"^name:\s*(.+)$", fm, re.MULTILINE)
    if m_name:
        name = _unquote_yaml_scalar(m_name.group(1))
    lines = fm.splitlines()
    for idx, ln in enumerate(lines):
        if ln.startswith("description:"):
            val = ln[len("description:"):].strip()
            if YAML_BLOCK_SCALAR_RE.match(val):
                buf: list[str] = []
                for sub in lines[idx + 1 :]:
                    if sub.startswith((" ", "\t")) or sub.strip() == "":
                        buf.append(sub.strip())
                    else:
                        break
                desc = " ".join(x for x in buf if x)
            else:
                buf = [val] if val else []
                for sub in lines[idx + 1 :]:
                    if sub.startswith((" ", "\t")) and sub.strip():
                        buf.append(sub.strip())
                    else:
                        break
                desc = _unquote_yaml_scalar(" ".join(buf))
            break
    return name, desc


def _short_cell(text: str, max_len: int) -> str:
    s = re.sub(r"\s+", " ", text).replace("|", "/").strip()
    return (s[: max_len - 1].rstrip() + "…") if len(s) > max_len else s


def iter_live_candidates(cand_dir: Path) -> list[Path]:
    return [
        p
        for p in sorted(cand_dir.glob("*.md"))
        if p.is_file() and p.name.lower() not in ("index.md", "readme.md")
    ]


def parse_candidate_meta(path: Path) -> dict[str, object]:
    lines = path.read_text(encoding="utf-8", errors="replace").lstrip("\ufeff").splitlines()
    h1, found_h1, sut, status_raw, branch, in_fence = path.stem, False, "", "", "—", False
    i, limit = 0, min(35, len(lines))
    while i < limit:
        ln = lines[i]
        if ln.lstrip().startswith("```"):
            in_fence = not in_fence
            i += 1
            continue
        if in_fence:
            i += 1
            continue
        if not found_h1 and ln.startswith("# "):
            raw_h1 = ln[2:].strip()
            found_h1 = True
            h1 = raw_h1[: raw_h1.index("»") + 1].strip() if raw_h1.startswith("«") and "»" in raw_h1 else raw_h1.split(" — ", 1)[0].strip()
        elif ln.startswith("**Суть:**"):
            parts = [ln[len("**Суть:**"):].strip()]
            j = i + 1
            while j < limit:
                nxt = lines[j].strip()
                if not nxt or nxt.startswith(("**", "#", "---", "```")):
                    break
                parts.append(nxt)
                j += 1
            sut = " ".join(p for p in parts if p)
            i = j - 1
        elif ln.startswith("**Статус:**"):
            status_raw = ln[len("**Статус:**"):].strip()
        elif ln.startswith("**Ветка:**"):
            branch = ln[len("**Ветка:**"):].strip()
        i += 1
    if "**Ветка:**" in status_raw:
        before, after = status_raw.split("**Ветка:**", 1)
        status_raw = before.strip(" .*")
        b_val = re.split(r"(?:\*\*)?Счёт контекстов", after, maxsplit=1)[0].strip(" .*")
        if b_val:
            branch = b_val
    first_h1_low = next((ln.lower() for ln in lines[:10] if ln.startswith("# ")), "")
    is_branch = "ветка дерева навыков" in first_h1_low or status_raw.lower().startswith("ветка")
    if is_branch:
        branch = "сама ветка"
    ctx_rows, in_ctx, seen_sep = 0, False, False
    for ln in lines:
        if ln.startswith("## Статус и счёт контекстов"):
            in_ctx, seen_sep = True, False
            continue
        if in_ctx and ln.startswith("## "):
            break
        if in_ctx and ln.startswith("|"):
            if TABLE_SEP_RE.match(ln):
                seen_sep = True
                continue
            if seen_sep:
                ctx_rows += 1
    has_ready = "⏫" in status_raw or "⏫" in h1
    status_short = re.split(r"(?:\*\*)?Счёт контекстов", status_raw, maxsplit=1)[0].strip(" .*")
    if is_branch:
        status_short = "ветка ⏫" if has_ready else "ветка"
    elif not status_short:
        status_short = "кандидат ⏫" if has_ready else "кандидат"
    else:
        status_short = _short_cell(status_short, 85)
        if has_ready and "⏫" not in status_short:
            status_short = f"{status_short} ⏫"
    return {
        "name": _short_cell(h1, 70),
        "sut": _short_cell(sut, 210),
        "branch": _short_cell(branch, 55),
        "status": status_short,
        "ctx_rows": ctx_rows,
        "is_branch": is_branch,
        "has_ready": has_ready,
        "file": path.name,
    }


def build_candidates_toc(cand_dir: Path) -> str:
    items = [parse_candidate_meta(p) for p in iter_live_candidates(cand_dir)]
    items.sort(key=lambda m: (0 if m["is_branch"] else (1 if m["has_ready"] else 2), str(m["file"]).lower()))
    out = [
        f"Всего живых записей: **{len(items)}** (ветки 🌿 → готовые к рассмотрению ⏫ → остальные).",
        "",
        "| Кандидат | Суть | Ветка | Статус | Записей | Файл |",
        "|---|---|---|---|---|---|",
    ]
    for m in items:
        out.append(f"| {m['name']} | {m['sut']} | {m['branch']} | {m['status']} | {m['ctx_rows']} | `{m['file']}` |")
    return "\n".join(out)


def iter_project_wiki_pages(wiki_dir: Path) -> list[Path]:
    """Collect live .md pages in a project _wiki/ (respecting subfolders with their own index.md)."""
    sub_indexed_dirs: set[Path] = set()
    for idx_file in wiki_dir.rglob("index.md"):
        if idx_file.parent == wiki_dir:
            continue
        rel_parts = idx_file.relative_to(wiki_dir).parts
        if any(pt.startswith(".") or pt.lower() in ("history", "archive", "sessions") for pt in rel_parts):
            continue
        sub_indexed_dirs.add(idx_file.parent)

    pages: list[Path] = []
    for p in sorted(wiki_dir.rglob("*.md")):
        rel = p.relative_to(wiki_dir)
        if any(pt.startswith(".") or pt.lower() in ("history", "archive", "sessions") for pt in rel.parts[:-1]):
            continue
        if p == wiki_dir / "index.md" or ROTATED_LOG_RE.match(p.name):
            continue
        if any(parent in sub_indexed_dirs for parent in p.parents):
            if p.parent in sub_indexed_dirs and p.name.lower() == "index.md":
                pages.append(p)
            continue
        pages.append(p)
    return pages


def _project_section_label(sec_key: str) -> str:
    label_map = dict(PROJECT_SECTION_ORDER)
    if sec_key in label_map:
        return label_map[sec_key]
    parts = sec_key.split("/")
    head = label_map.get(parts[0], parts[0])
    return f"{head} / {' / '.join(parts[1:])}" if len(parts) > 1 else head


def build_project_toc(wiki_dir: Path) -> str:
    pages = iter_project_wiki_pages(wiki_dir)
    grouped: dict[str, list[Path]] = {}
    for p in pages:
        rel = p.relative_to(wiki_dir)
        sec_key = "" if len(rel.parts) == 1 else rel.parent.as_posix()
        grouped.setdefault(sec_key, []).append(p)

    known_roots = [k for k, _ in PROJECT_SECTION_ORDER]
    ordered_keys: list[str] = []
    for kr in known_roots:
        if kr in grouped:
            ordered_keys.append(kr)
        if kr:
            ordered_keys.extend(sorted(k for k in grouped if k.startswith(kr + "/")))
    for k in sorted(grouped):
        if k not in ordered_keys:
            ordered_keys.append(k)

    out: list[str] = []
    core_order = {name.lower(): idx for idx, name in enumerate(PROJECT_CORE_FILES)}
    for sec_key in ordered_keys:
        items = grouped[sec_key]
        if sec_key == "":
            items = sorted(items, key=lambda x: (core_order.get(x.name.lower(), 999), x.name.lower()))
        else:
            items = sorted(items, key=lambda x: x.relative_to(wiki_dir).as_posix().lower())
        title = _project_section_label(sec_key)
        out.append(f"## {title}" if not sec_key else f"## {title} (`{sec_key}/`)")
        out.append("")
        for p in items:
            rel = p.relative_to(wiki_dir).as_posix()
            meta = parse_page_meta(p)
            h1 = str(meta["h1"])
            sut = str(meta["sut"])
            line = f"- [{h1}]({rel})" + (f" — {sut}" if sut else "")
            if len(line) > LIMIT_LINE_CHARS:
                line = line[: LIMIT_LINE_CHARS - 2].rstrip() + " …"
            out.append(line)
        out.append("")
    return "\n".join(out).rstrip()


def _count_toc_stats(toc_md: str) -> tuple[int, int]:
    sections = sum(1 for ln in toc_md.splitlines() if ln.startswith("## "))
    pages = sum(1 for ln in toc_md.splitlines() if ln.startswith("- ["))
    return sections, pages


def _find_manual_duplicate_links(idx_text: str, toc_md: str) -> list[str]:
    if TOC_START not in idx_text or TOC_END not in idx_text:
        return []
    before, rest = idx_text.split(TOC_START, 1)
    _, after = rest.split(TOC_END, 1)
    outside = before + "\n" + after
    toc_targets = set(re.findall(r"\[[^\]]+\]\(([^)\s]+)\)", toc_md))
    outside_md = set(re.findall(r"\[[^\]]+\]\(([^)\s]+)\)", outside))
    outside_wiki = {f"{m.strip()}.md" if not m.strip().lower().endswith(".md") else m.strip() for m in WIKILINK_RE.findall(outside)}
    dups: list[str] = []
    for t in sorted(toc_targets):
        if t in outside_md or t in outside_wiki or Path(t).name in outside_wiki:
            dups.append(t)
    return dups


def check_project_wiki(project_dir: Path, write: bool = False) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warns: list[str] = []
    wiki_dir = project_dir / "_wiki"
    idx = wiki_dir / "index.md"
    if not idx.is_file():
        return [f"⚠ не найден {idx}"], []
    txt = idx.read_text(encoding="utf-8", errors="replace")
    if TOC_START in txt and TOC_END in txt:
        toc_md = build_project_toc(wiki_dir)
        changed = update_toc_block(idx, toc_md, write=write)
        sections, pages = _count_toc_stats(toc_md)
        if changed and not write:
            warns.append(f"⏳ {project_dir.name}/_wiki/index.md: оглавление устарело ({sections} разд., {pages} стр. — запустите с --write)")
        elif write:
            status = "обновлено" if changed else "актуально"
            print(f"[wiki-toc] {project_dir.name}/_wiki/index.md: {status} ({sections} разд., {pages} стр.)")
        dups = _find_manual_duplicate_links(txt, toc_md)
        if dups:
            sample = ", ".join(dups[:5]) + (" …" if len(dups) > 5 else "")
            warns.append(
                f"⏳ {project_dir.name}/_wiki/index.md: дубли ссылок вне toc-блока ({len(dups)} шт.: {sample}) — уберите ручной список, чтобы избежать визуального дубля"
            )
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

        # Project _wiki/index.md auto-build with subfolder support
        proj = root / "demo-project"
        (proj / "_wiki" / "decisions" / "design").mkdir(parents=True)
        (proj / "_wiki" / "index.md").write_text(
            f"# Карта\n\n{TOC_START}\n{TOC_END}\n", encoding="utf-8", newline="\n"
        )
        (proj / "_wiki" / "decisions" / "design" / "colors.md").write_text(
            "# Цвета\n\n**Суть:** палитра.\n", encoding="utf-8", newline="\n"
        )
        pe, pw = check_project_wiki(proj, write=False)
        assert not pe and any("оглавление устарело" in w for w in pw), (pe, pw)
        check_project_wiki(proj, write=True)
        p_idx = (proj / "_wiki" / "index.md").read_text(encoding="utf-8")
        assert "decisions/design/colors.md" in p_idx and "Решения / design" in p_idx, p_idx

        # Duplicate manual link outside toc markers must trigger warning
        (proj / "_wiki" / "index.md").write_text(
            p_idx + "\n## Ручной дубль\n- [Цвета](decisions/design/colors.md)\n",
            encoding="utf-8",
            newline="\n",
        )
        _, pw_dup = check_project_wiki(proj, write=False)
        assert any("дубли ссылок вне toc-блока" in w for w in pw_dup), pw_dup

        # Skills description budget & candidates auto-index checks
        (root / "skills" / "demo-skill").mkdir(parents=True)
        (root / "skills" / "demo-skill" / "SKILL.md").write_text(
            "---\nname: demo-skill\ndescription: " + ("а" * 520) + "\n---\n# Demo\n",
            encoding="utf-8",
            newline="\n",
        )
        (root / "skills" / "candidates").mkdir(parents=True)
        (root / "skills" / "candidates" / "index.md").write_text(
            f"# Кандидаты\n\n{TOC_START}\n{TOC_END}\n", encoding="utf-8", newline="\n"
        )
        (root / "skills" / "candidates" / "demo-cand.md").write_text(
            "# «Демо» — кандидат\n\n**Суть:** строка 1\nстрока 2.\n**Статус:** кандидат ⏫.\n\n"
            "## Статус и счёт контекстов\n| Дата | Проект |\n| --- | --- |\n| 2026-12-01 | p1 |\n",
            encoding="utf-8",
            newline="\n",
        )
        se, sw = check_wiki(root, write=False)
        assert any("description 520 симв." in e for e in se), se
        assert any("skills/candidates/index.md" in w for w in sw), sw
        check_wiki(root, write=True)
        c_idx_txt = (root / "skills" / "candidates" / "index.md").read_text(encoding="utf-8")
        assert "demo-cand.md" in c_idx_txt and "строка 1 строка 2." in c_idx_txt, c_idx_txt

        # Nonexistent wiki root must error
        ne, _ = check_wiki(root / "missing-wiki", write=False)
        assert any("не найдена" in x for x in ne), ne
    print("wiki-toc.py --selftest: PASS (skills desc + candidates auto-index + project subfolders + --write verified)")
    return 0


def main() -> int:
    configure_stdio()
    parser = argparse.ArgumentParser(description="Wiki index builder and validator.")
    parser.add_argument("--selftest", action="store_true", help="Run built-in self-test.")
    parser.add_argument("--wiki", type=Path, help="Path to _llm-wiki root directory.")
    parser.add_argument("--project", type=Path, help="Path to a project directory with _wiki/index.md.")
    parser.add_argument("--write", action="store_true", help="Write updated index.md and reasons TOCs.")
    args = parser.parse_args()

    if args.selftest:
        return selftest()

    if not args.wiki and not args.project:
        parser.print_help()
        return 1

    errors: list[str] = []
    warns: list[str] = []
    if args.wiki:
        e1, w1 = check_wiki(args.wiki.resolve(), write=args.write)
        errors.extend(e1)
        warns.extend(w1)
    if args.project:
        e2, w2 = check_project_wiki(args.project.resolve(), write=args.write)
        errors.extend(e2)
        warns.extend(w2)
    for e in errors:
        print(e)
    for w in warns:
        print(w)
    if not errors and not warns:
        print("OK: вики-оглавление и проверки чистые.")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
