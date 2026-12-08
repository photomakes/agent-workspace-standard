#!/usr/bin/env python3
"""Cross-platform storage threshold checker for Agent Workspace Standard.

Usage:
  python3 check-storage.py --selftest
  python3 check-storage.py --project /path/to/project
  python3 check-storage.py --root /path/to/workspace [--global-agents /path/to/AGENTS.md]
"""
# sync-version: 5
from __future__ import annotations

import argparse
import datetime as dt
import fnmatch
import json
import re
import subprocess
import sys
import tempfile
import urllib.parse
from pathlib import Path

SERVICE_DIRS = {"_llm-wiki", "_agent-backup", "_logs"}
SUBORDINATE_RE = re.compile(
    r"Подконтрольная папка\s*:[^\r\n|]*\|\s*(?:`([^`|\r\n]+)`|\"([^\"|\r\n]+)\"|'([^'|\r\n]+)'|([^\r\n|\s]+))",
    re.IGNORECASE,
)

GLOBAL_AGENTS_HARD_BYTES = 24_000
GLOBAL_SECTION_WARN_CHARS = 1_100
PROJECT_AGENTS_WARN_LINES = 150
PROJECT_AGENTS_HARD_LINES = 200
THREADS_OPEN_HARD_BYTES = 25_000
THREADS_OPEN_WARN_ACTIVE = 5
THREADS_OPEN_HARD_ACTIVE = 10
THREADS_OPEN_MAX_ITEM_LINES = 12
WIKI_INDEX_HARD_BYTES = 20_000
README_HARD_BYTES = 10_000
WIKI_PAGE_HARD_BYTES = 60_000
WIKI_LOG_ROTATE_BYTES = 300_000
HISTORY_ROTATE_BYTES = 512_000

SECTION_NUM_RE = re.compile(r"^##\s+§(\d+)\b")
WAKE_DATE_RE = re.compile(r"wake_after\*{0,2}\s*:\*{0,2}\s*~?(\d{4}-\d{2}-\d{2})", re.IGNORECASE)
WAKE_WORD_RE = re.compile(r"wake_after\*{0,2}\s*:", re.IGNORECASE)
WAKE_EVENT_RE = re.compile(r"Событие пробуждения(?:\s*\([^)]*\))?\*{0,2}\s*:", re.IGNORECASE)
ROTATED_LOG_RE = re.compile(r"^log-\d{4}-\d{2}\.md$", re.IGNORECASE)
MD_LINK_RE = re.compile(r"(?<!!)\[[^\]]+\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
WIKILINK_RE = re.compile(r"(?<!!)\[\[([^\]|#]+)(?:[|#][^\]]*)?\]\]")
HIST_HEADING_RE = re.compile(r"^##\s+История(\s|$)", re.IGNORECASE)
TEMP_TAIL_RE = re.compile(r"(?:session-start|\.tmp$|(?:^|[-_])tmp(?:[-_.]|$)|(?:^|[-_])draft(?:[-_.]|$))", re.IGNORECASE)
TEMP_TAIL_NO_DRAFT_RE = re.compile(r"(?:session-start|\.tmp$|(?:^|[-_])tmp(?:[-_.]|$))", re.IGNORECASE)
LOG_ENTRY_DATE_RE = re.compile(r"^-\s+\*{0,2}(\d{4}-\d{2}-\d{2})\*{0,2}\b")
SECRET_HIGH_CONF_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bsk-[A-Za-z0-9_-]{20,}"), "API-ключ (sk-...)"),
    (re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})"), "GitHub PAT"),
    (re.compile(r"\bAIza[0-9A-Za-z\-_]{30,}"), "Google API-ключ"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "AWS Access Key"),
    (re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{15,}"), "Slack-токен"),
    (re.compile(r"-----BEGIN (?:RSA |OPENSSH |EC |DSA |ENCRYPTED )?PRIVATE KEY-----"), "приватный ключ"),
]
SECRET_GENERIC_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(
            r"\b(?:password|passwd|api_key|secret_key|access_token)\s*[:=]\s*['\"]?([^\s'\"`<>]{12,})['\"]?",
            re.IGNORECASE,
        ),
        "пароль/токен",
    ),
]
PLACEHOLDER_SECRET_RE = re.compile(r"(?:example|sample|placeholder|changeme|your[_-]|xxxx|1234567890)", re.IGNORECASE)
ENV_VAR_NAME_RE = re.compile(r"^[A-Z][A-Z0-9_]{5,}$")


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


def scan_file_for_secrets(path: Path, label: str) -> list[str]:
    alerts: list[str] = []
    if not path.is_file():
        return alerts
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    in_fence = False
    for line_no, ln in enumerate(lines, 1):
        if ln.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        # High-confidence token prefixes and private keys are checked everywhere (including fenced blocks);
        # generic `password=/api_key=` assignments are checked only outside fenced code blocks.
        patterns = SECRET_HIGH_CONF_PATTERNS if in_fence else (SECRET_HIGH_CONF_PATTERNS + SECRET_GENERIC_PATTERNS)
        hit_kind: str | None = None
        for pat, kind in patterns:
            for m in pat.finditer(ln):
                sample = m.group(1) if m.lastindex else m.group(0)
                if PLACEHOLDER_SECRET_RE.search(sample) or len(set(sample)) <= 2:
                    continue
                if kind == "пароль/токен" and (
                    ENV_VAR_NAME_RE.match(sample) or sample.startswith("$") or "/" in sample or "\\" in sample
                ):
                    continue
                hit_kind = kind
                break
            if hit_kind:
                break
        if hit_kind:
            alerts.append(
                f"⚠ {label}:L{line_no} — обнаружена строка, похожая на секрет ({hit_kind}); вынесите в переменную окружения ОС или .env"
            )
    return alerts


def check_global_agents(global_agents: Path) -> tuple[list[str], list[str]]:
    alerts: list[str] = []
    warns: list[str] = []
    if not global_agents.is_file():
        alerts.append(f"⚠ отсутствует глобальный {global_agents}")
        return alerts, warns

    raw = global_agents.read_bytes()
    sz = len(raw)
    if sz > GLOBAL_AGENTS_HARD_BYTES:
        alerts.append(f"⚠ глобальный AGENTS.md: {sz} Б > {GLOBAL_AGENTS_HARD_BYTES} Б")
    elif sz >= int(GLOBAL_AGENTS_HARD_BYTES * 0.85):
        warns.append(f"⏳ глобальный AGENTS.md: {sz} Б (≥ 85% от {GLOBAL_AGENTS_HARD_BYTES} Б)")

    txt = raw.decode("utf-8", errors="replace")
    for sec in re.split(r"(?=^## )", txt, flags=re.MULTILINE)[1:]:
        lines = sec.splitlines()
        head = lines[0]
        body_chars = len("\n".join(lines[1:]).strip())
        if body_chars > GLOBAL_SECTION_WARN_CHARS:
            warns.append(f"⏳ глобальный AGENTS.md {head}: {body_chars} знаков (цель ~800)")
    alerts.extend(scan_file_for_secrets(global_agents, "глобальный AGENTS.md"))
    return alerts, warns


def check_repo_git(repo: Path, allow_no_git: bool = False) -> tuple[list[str], list[str]]:
    alerts: list[str] = []
    warns: list[str] = []
    if not (repo / ".git").exists():
        if not allow_no_git:
            alerts.append(f"⚠ {repo.name}: не git-репозиторий")
        return alerts, warns

    st = run_git(["-C", str(repo), "status", "--short"])
    if st is None:
        warns.append(f"⏳ {repo.name}: утилита git не найдена в PATH (статус не проверен)")
    elif st.returncode != 0:
        err = (st.stderr or st.stdout).strip().splitlines()[:1]
        alerts.append(f"⚠ {repo.name}: ошибка git status ({err[0] if err else 'exit ' + str(st.returncode)})")
    else:
        dirty = [ln for ln in st.stdout.splitlines() if ln.strip()]
        if dirty:
            warns.append(f"⏳ {repo.name}: незакоммиченных изменений — {len(dirty)}")

    if not (repo / ".gitattributes").is_file():
        alerts.append(f"⚠ {repo.name}: отсутствует .gitattributes")
    return alerts, warns


def discover_subordinate_dirs(root: Path) -> set[str]:
    found: set[str] = set()
    if not root.is_dir():
        return found
    for d in root.iterdir():
        if not d.is_dir() or d.name.startswith("."):
            continue
        agents = d / "AGENTS.md"
        if not agents.is_file():
            continue
        txt = agents.read_text(encoding="utf-8", errors="replace")
        for m in SUBORDINATE_RE.finditer(txt):
            raw_path = next((g for g in m.groups() if g), "")
            if raw_path:
                name = Path(raw_path.replace("\\", "/")).name
                if name:
                    found.add(name.lower())
    return found


def check_threads_open(project: Path) -> tuple[list[str], list[str], set[str]]:
    alerts: list[str] = []
    warns: list[str] = []
    seen_nums: set[str] = set()
    f = project / "_wiki" / "threads-open.md"
    if not f.is_file():
        return alerts, warns, seen_nums

    sz = f.stat().st_size
    if sz > THREADS_OPEN_HARD_BYTES:
        alerts.append(f"⚠ {project.name}/_wiki/threads-open.md: {sz} Б > {THREADS_OPEN_HARD_BYTES} Б")

    lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
    items: list[tuple[str, int]] = []
    cur_num: str | None = None
    cur_nonempty = 0
    in_fence = False

    for ln in lines:
        if ln.strip().startswith("```"):
            in_fence = not in_fence
            if cur_num is not None:
                cur_nonempty += 1
            continue
        if not in_fence:
            m = SECTION_NUM_RE.match(ln)
            if m:
                if cur_num is not None:
                    items.append((cur_num, cur_nonempty))
                cur_num = m.group(1)
                cur_nonempty = 1
                if cur_num in seen_nums:
                    alerts.append(f"⚠ {project.name}/_wiki/threads-open.md: дубль номера §{cur_num}")
                seen_nums.add(cur_num)
                continue
        if cur_num is not None and ln.strip():
            cur_nonempty += 1
    if cur_num is not None:
        items.append((cur_num, cur_nonempty))

    if len(items) > THREADS_OPEN_HARD_ACTIVE:
        alerts.append(f"⚠ {project.name}/_wiki/threads-open.md: активных пунктов {len(items)} > {THREADS_OPEN_HARD_ACTIVE}")
    elif len(items) > THREADS_OPEN_WARN_ACTIVE:
        warns.append(f"⏳ {project.name}/_wiki/threads-open.md: активных пунктов {len(items)} > {THREADS_OPEN_WARN_ACTIVE}")

    for num, cnt in items:
        if cnt > THREADS_OPEN_MAX_ITEM_LINES:
            alerts.append(f"⚠ {project.name}/_wiki/threads-open.md §{num}: {cnt} непустых строк > {THREADS_OPEN_MAX_ITEM_LINES}")

    return alerts, warns, seen_nums


def check_threads_parked(project: Path, open_nums: set[str], today: dt.date) -> tuple[list[str], list[str]]:
    alerts: list[str] = []
    warns: list[str] = []
    f = project / "_wiki" / "threads-parked.md"
    if not f.is_file():
        return alerts, warns

    txt = f.read_text(encoding="utf-8", errors="replace")
    secs = re.split(r"(?=^##\s+§\d+\b)", txt, flags=re.MULTILINE)
    parked_nums: set[str] = set()
    for sec in secs:
        m = SECTION_NUM_RE.match(sec)
        if not m:
            continue
        num = m.group(1)
        if num in open_nums:
            alerts.append(f"⚠ {project.name}: номер §{num} дублируется в threads-open.md и threads-parked.md")
        if num in parked_nums:
            alerts.append(f"⚠ {project.name}/_wiki/threads-parked.md: дубль номера §{num}")
        parked_nums.add(num)
        dm = WAKE_DATE_RE.search(sec)
        if dm:
            try:
                due = dt.date.fromisoformat(dm.group(1))
                if due <= today:
                    warns.append(f"⏳ {project.name}/_wiki/threads-parked.md §{num}: наступил wake_after ({due.isoformat()})")
            except ValueError:
                alerts.append(f"⚠ {project.name}/_wiki/threads-parked.md §{num}: некорректная дата wake_after")
        elif not WAKE_WORD_RE.search(sec) and not WAKE_EVENT_RE.search(sec):
            warns.append(f"⏳ {project.name}/_wiki/threads-parked.md §{num}: нет wake_after или события пробуждения")
    return alerts, warns


def _strip_code_blocks_and_inline(text: str) -> str:
    out: list[str] = []
    in_fence = False
    for ln in text.splitlines():
        if ln.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if not in_fence:
            out.append(re.sub(r"`[^`]*`", "_", ln))
    return "\n".join(out)


def _strip_fenced_only(lines: list[str]) -> list[tuple[int, str]]:
    out: list[tuple[int, str]] = []
    in_fence = False
    for idx, ln in enumerate(lines, 1):
        if ln.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if not in_fence:
            out.append((idx, ln))
    return out


def _iter_live_wiki_pages(wiki_dir: Path) -> list[Path]:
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


def _resolve_wikilink(target: str, wiki_dir: Path, live_pages: list[Path]) -> Path | None:
    cleaned = target.strip().replace("\\", "/").lstrip("/")
    if not cleaned:
        return None
    candidates = [cleaned] if cleaned.lower().endswith(".md") else [f"{cleaned}.md", cleaned]
    for cand in candidates:
        p = (wiki_dir / cand).resolve()
        if p.exists():
            return p
    # Fallback: Obsidian short wikilink by stem only when no subfolder is specified (e.g. [[threads-open]])
    if "/" not in cleaned:
        stem_target = Path(cleaned).stem.lower()
        for lp in live_pages:
            if lp.stem.lower() == stem_target:
                return lp.resolve()
    return None


def check_wiki_integrity(project: Path, wiki_dir: Path) -> tuple[list[str], list[str]]:
    alerts: list[str] = []
    warns: list[str] = []
    live_pages = _iter_live_wiki_pages(wiki_dir)

    idx = wiki_dir / "index.md"
    if idx.is_file():
        idx_txt = _strip_code_blocks_and_inline(idx.read_text(encoding="utf-8", errors="replace"))
        linked_resolved: set[Path] = set()
        for m in MD_LINK_RE.finditer(idx_txt):
            raw_target = m.group(1).strip().strip("<>")
            if raw_target.lower().startswith(("http://", "https://", "mailto:", "#", "file:")):
                continue
            target_no_anchor = urllib.parse.unquote(raw_target.split("#", 1)[0])
            if not target_no_anchor:
                continue
            resolved = (idx.parent / target_no_anchor).resolve()
            if not resolved.exists():
                alerts.append(f"⚠ {project.name}/_wiki/index.md: битая ссылка -> {raw_target}")
            else:
                linked_resolved.add(resolved)
        for m in WIKILINK_RE.finditer(idx_txt):
            raw_wiki = m.group(1).strip()
            resolved = _resolve_wikilink(raw_wiki, wiki_dir, live_pages)
            if resolved is None:
                alerts.append(f"⚠ {project.name}/_wiki/index.md: битая wikilink-ссылка -> [[{raw_wiki}]]")
            else:
                linked_resolved.add(resolved)
        for lp in live_pages:
            if lp.resolve() not in linked_resolved:
                rel_p = lp.relative_to(wiki_dir).as_posix()
                alerts.append(f"⚠ {project.name}/_wiki/index.md: забыта живая страница {rel_p}")
        alerts.extend(scan_file_for_secrets(idx, f"{project.name}/_wiki/index.md"))

    skip_hist = {"readme.md", "agents.md", "log.md", "threads-open.md", "threads-parked.md", "threads-delegated.md"}
    for lp in live_pages:
        rel_p = lp.relative_to(wiki_dir).as_posix()
        alerts.extend(scan_file_for_secrets(lp, f"{project.name}/_wiki/{rel_p}"))
        raw_text = lp.read_text(encoding="utf-8", errors="replace")
        if lp.name.lower() not in skip_hist:
            for line_no, ln in _strip_fenced_only(raw_text.splitlines()):
                if HIST_HEADING_RE.match(ln):
                    alerts.append(f"⚠ {project.name}/_wiki/{rel_p}:L{line_no} — встроенный раздел «История» в живом файле (вынести в history/)")
        clean_txt = _strip_code_blocks_and_inline(raw_text)
        broken: set[str] = set()
        for m in MD_LINK_RE.finditer(clean_txt):
            raw_target = m.group(1).strip().strip("<>")
            if raw_target.lower().startswith(("http://", "https://", "mailto:", "#", "file:")):
                continue
            target_no_anchor = urllib.parse.unquote(raw_target.split("#", 1)[0])
            if not target_no_anchor or not target_no_anchor.lower().endswith(".md"):
                continue
            if not (lp.parent / target_no_anchor).resolve().exists():
                broken.add(raw_target)
        for bt in sorted(broken):
            alerts.append(f"⚠ {project.name}/_wiki/{rel_p}: битая ссылка -> {bt}")

    for f in sorted(project.iterdir()):
        if f.is_file() and TEMP_TAIL_RE.search(f.name):
            warns.append(f"⏳ {project.name}/{f.name}: похож на забытый временный файл")
    for wf in sorted(wiki_dir.rglob("*")):
        if not wf.is_file():
            continue
        rel_parts = wf.relative_to(wiki_dir).parts
        lower_dirs = {pt.lower() for pt in rel_parts[:-1]}
        if any(pt.startswith(".") for pt in rel_parts[:-1]) or (lower_dirs & {"history", "archive", "sessions"}):
            continue
        pat = TEMP_TAIL_NO_DRAFT_RE if "drafts" in lower_dirs else TEMP_TAIL_RE
        if pat.search(wf.name):
            warns.append(f"⏳ {project.name}/_wiki/{wf.relative_to(wiki_dir).as_posix()}: похож на забытый временный файл")

    return alerts, warns


def check_log_order(log_path: Path, label: str) -> list[str]:
    warns: list[str] = []
    if not log_path.is_file():
        return warns
    prev_date: dt.date | None = None
    for line_no, ln in enumerate(log_path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        m = LOG_ENTRY_DATE_RE.match(ln)
        if not m:
            continue
        try:
            cur = dt.date.fromisoformat(m.group(1))
        except ValueError:
            continue
        if prev_date is not None and cur > prev_date:
            warns.append(
                f"⏳ {label}:L{line_no} нарушен порядок «новые сверху» (дата {cur.isoformat()} новее предыдущей {prev_date.isoformat()})"
            )
            break
        prev_date = cur
    return warns


def check_instruments_and_docs(project: Path) -> list[str]:
    warns: list[str] = []
    for base_name in ("scripts", "tools"):
        hooks_dir = project / base_name / "hooks"
        if hooks_dir.is_dir():
            skip_hooks = {"_common.py", "run_all_tests.py", "post_tool_dispatch.py", "sync-hooks.py", "doctor.py"}
            for hf in sorted(hooks_dir.glob("*.py")):
                if hf.name in skip_hooks or hf.name.endswith(".test.py"):
                    continue
                if not (hooks_dir / f"{hf.stem}.test.py").is_file():
                    warns.append(f"⏳ {project.name}/{base_name}/hooks/{hf.name}: отсутствует тест {hf.stem}.test.py")
        storage_dir = project / base_name / "storage"
        if storage_dir.is_dir():
            readme = (storage_dir / "README.md") if (storage_dir / "README.md").is_file() else (project / base_name / "README.md")
            readme_txt = readme.read_text(encoding="utf-8", errors="replace") if readme.is_file() else ""
            for sf in sorted(storage_dir.glob("*.py")):
                txt = sf.read_text(encoding="utf-8", errors="replace")
                if "--selftest" not in txt:
                    warns.append(f"⏳ {project.name}/{base_name}/storage/{sf.name}: отсутствует флаг --selftest")
                if readme_txt and sf.name not in readme_txt:
                    warns.append(f"⏳ {project.name}/{base_name}/storage/{sf.name}: не упомянут в {readme.name}")
    return warns


def check_project(
    project: Path,
    today: dt.date,
    is_subordinate: bool = False,
    allow_no_git: bool = False,
) -> tuple[list[str], list[str]]:
    if not project.is_dir():
        return [f"⚠ папка проекта не найдена: {project}"], []

    alerts, warns = check_repo_git(project, allow_no_git=allow_no_git)
    if is_subordinate:
        return alerts, warns

    agents = project / "AGENTS.md"
    if agents.is_file():
        nlines = len(agents.read_text(encoding="utf-8", errors="replace").splitlines())
        if nlines > PROJECT_AGENTS_HARD_LINES:
            alerts.append(f"⚠ {project.name}/AGENTS.md: {nlines} строк > {PROJECT_AGENTS_HARD_LINES}")
        elif nlines > PROJECT_AGENTS_WARN_LINES:
            warns.append(f"⏳ {project.name}/AGENTS.md: {nlines} строк > {PROJECT_AGENTS_WARN_LINES}")
        alerts.extend(scan_file_for_secrets(agents, f"{project.name}/AGENTS.md"))
    else:
        alerts.append(f"⚠ {project.name}: отсутствует AGENTS.md")

    skills_dir = project / "skills"
    if skills_dir.is_dir():
        for sk in sorted(skills_dir.rglob("SKILL.md")):
            rel_sk = sk.relative_to(project).as_posix()
            alerts.extend(scan_file_for_secrets(sk, f"{project.name}/{rel_sk}"))

    readme = project / "README.md"
    if readme.is_file() and readme.stat().st_size > README_HARD_BYTES:
        warns.append(f"⏳ {project.name}/README.md: {readme.stat().st_size} Б > {README_HARD_BYTES} Б")

    wiki_dir = project / "_wiki"
    if wiki_dir.is_dir():
        idx = wiki_dir / "index.md"
        if idx.is_file() and idx.stat().st_size > WIKI_INDEX_HARD_BYTES:
            alerts.append(f"⚠ {project.name}/_wiki/index.md: {idx.stat().st_size} Б > {WIKI_INDEX_HARD_BYTES} Б")

        a_o, w_o, open_nums = check_threads_open(project)
        alerts.extend(a_o)
        warns.extend(w_o)

        a_p, w_p = check_threads_parked(project, open_nums, today)
        alerts.extend(a_p)
        warns.extend(w_p)

        a_w, w_w = check_wiki_integrity(project, wiki_dir)
        alerts.extend(a_w)
        warns.extend(w_w)

        for md in sorted(wiki_dir.rglob("*.md")):
            rel = md.relative_to(wiki_dir)
            if rel.as_posix() in ("index.md", "threads-open.md"):
                continue
            sz = md.stat().st_size
            if "history" in rel.parts:
                if sz > HISTORY_ROTATE_BYTES:
                    warns.append(f"⏳ {project.name}/_wiki/{rel.as_posix()}: {sz} Б > {HISTORY_ROTATE_BYTES} Б (пора ротировать)")
            elif md.name == "log.md":
                if sz > WIKI_LOG_ROTATE_BYTES:
                    warns.append(f"⏳ {project.name}/_wiki/log.md: {sz} Б > {WIKI_LOG_ROTATE_BYTES} Б (пора ротировать)")
                warns.extend(check_log_order(md, f"{project.name}/_wiki/log.md"))
            elif sz > WIKI_PAGE_HARD_BYTES:
                alerts.append(f"⚠ {project.name}/_wiki/{rel.as_posix()}: {sz} Б > {WIKI_PAGE_HARD_BYTES} Б")

    warns.extend(check_instruments_and_docs(project))
    return alerts, warns


def load_wsignore(root: Path) -> list[str]:
    f = root / ".wsignore"
    if not f.is_file():
        return []
    patterns: list[str] = []
    for raw in f.read_text(encoding="utf-8", errors="replace").splitlines():
        ln = raw.strip()
        if ln and not ln.startswith("#"):
            patterns.append(ln.rstrip("/"))
    return patterns


def is_excluded(name: str, patterns: list[str]) -> bool:
    return any(fnmatch.fnmatch(name, pat) or fnmatch.fnmatch(name.lower(), pat.lower()) for pat in patterns)


def selftest() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        proj = root / "demo-project"
        proj.mkdir()
        (proj / "_wiki").mkdir()
        (proj / "AGENTS.md").write_text("\n".join(f"line {i}" for i in range(210)), encoding="utf-8", newline="\n")
        (proj / "_wiki" / "threads-open.md").write_text(
            "# Open\n\n## §1 First\n" + "\n".join(f"- item {i}" for i in range(14)) + "\n\n## §1 Dup\n- x\n",
            encoding="utf-8",
            newline="\n",
        )
        (proj / "_wiki" / "threads-parked.md").write_text(
            "# Parked\n\n## §2 Overdue\n- wake_after: 2020-01-01\n",
            encoding="utf-8",
            newline="\n",
        )
        (proj / "_wiki" / "index.md").write_text(
            "# Index\n\n- [[threads-open]]\n- [Parked](threads-parked.md)\n- [Broken](missing.md)\n- [[missing-wiki]]\n",
            encoding="utf-8",
            newline="\n",
        )
        (proj / "_wiki" / "orphan.md").write_text(
            "# Orphan\n\nSee [nope](nope.md).\n\n## История\n- old\n",
            encoding="utf-8",
            newline="\n",
        )
        (proj / "session-start-tmp.md").write_text("tmp\n", encoding="utf-8", newline="\n")
        (proj / "_wiki" / "log.md").write_text(
            "# Log\n\n- **2026-10-01** — old\n- **2026-12-06** — newer below\n",
            encoding="utf-8",
            newline="\n",
        )
        (proj / "scripts" / "hooks").mkdir(parents=True)
        (proj / "scripts" / "hooks" / "untested_guard.py").write_text("# hook\n", encoding="utf-8", newline="\n")
        (proj / "scripts" / "storage").mkdir(parents=True)
        (proj / "scripts" / "README.md").write_text("# Scripts\n", encoding="utf-8", newline="\n")
        (proj / "scripts" / "storage" / "no_test.py").write_text("# no selftest\n", encoding="utf-8", newline="\n")
        alerts, warns = check_project(proj, dt.date(2026, 1, 1))
        joined_a = "\n".join(alerts)
        joined_w = "\n".join(warns)
        assert "не git-репозиторий" in joined_a, joined_a
        assert "AGENTS.md: 210 строк" in joined_a, joined_a
        assert "дубль номера §1" in joined_a, joined_a
        assert "15 непустых строк" in joined_a, joined_a
        assert "наступил wake_after" in joined_w, joined_w
        assert "index.md: битая ссылка -> missing.md" in joined_a, joined_a
        assert "index.md: битая wikilink-ссылка -> [[missing-wiki]]" in joined_a, joined_a
        assert "забыта живая страница threads-open.md" not in joined_a, joined_a
        assert "index.md: забыта живая страница orphan.md" in joined_a, joined_a
        assert "orphan.md: битая ссылка -> nope.md" in joined_a, joined_a
        assert "встроенный раздел «История»" in joined_a, joined_a
        assert "похож на забытый временный файл" in joined_w, joined_w
        assert "нарушен порядок «новые сверху»" in joined_w, joined_w
        assert "отсутствует тест untested_guard.test.py" in joined_w, joined_w
        assert "отсутствует флаг --selftest" in joined_w, joined_w
        assert "не упомянут в README.md" in joined_w, joined_w

        # allow_no_git suppresses missing .git alert
        alerts_nogit, _ = check_project(proj, dt.date(2026, 1, 1), allow_no_git=True)
        assert not any("не git-репозиторий" in x for x in alerts_nogit), alerts_nogit

        # .wsignore matching
        (root / ".wsignore").write_text("# comment\nscratch-*\n", encoding="utf-8", newline="\n")
        pats = load_wsignore(root)
        assert is_excluded("scratch-demo", pats) and not is_excluded("demo-project", pats)

        # Secret leak detection in AGENTS.md / SKILL.md (including fenced code blocks for high-conf tokens)
        leaked_tok = "ghp_AbCdEfGhIjKlMnOpQrStUvWxYz01"
        (proj / "skills" / "ws-leak").mkdir(parents=True)
        (proj / "skills" / "ws-leak" / "SKILL.md").write_text(
            f"# Leak\n\nEnv ref: api_key: OPENAI_API_KEY\n\n```bash\nexport GH={leaked_tok}\npassword=IgnoredInsideFence123\n```\n",
            encoding="utf-8",
            newline="\n",
        )
        alerts_sec, _ = check_project(proj, dt.date(2026, 1, 1))
        joined_sec = "\n".join(alerts_sec)
        assert "похожая на секрет (GitHub PAT)" in joined_sec, joined_sec
        assert "похожая на секрет (пароль/токен)" not in joined_sec, joined_sec
        assert leaked_tok not in joined_sec, "Alert must NEVER echo raw secret value"

        # Nonexistent path must report error
        na, _ = check_project(root / "missing-dir", dt.date(2026, 1, 1))
        assert any("не найдена" in x for x in na), na
    print("check-storage.py --selftest: PASS (19 detectors verified)")
    return 0


def main() -> int:
    configure_stdio()
    parser = argparse.ArgumentParser(description="Storage threshold checker for Agent Workspace Standard.")
    parser.add_argument("--selftest", action="store_true", help="Run built-in self-test.")
    parser.add_argument("--project", type=Path, help="Check a single project directory.")
    parser.add_argument("--root", type=Path, help="Check all project directories under root.")
    parser.add_argument("--global-agents", type=Path, help="Optional path to global AGENTS.md.")
    parser.add_argument("--allow-no-git", action="store_true", help="Do not fail when a project directory is not a git repo.")
    parser.add_argument("--exclude", action="append", default=[], metavar="GLOB", help="Exclude matching directory names under --root (repeatable).")
    parser.add_argument("--only-with-wiki", action="store_true", help="Under --root, scan only folders containing _wiki/ or AGENTS.md.")
    parser.add_argument("--json", action="store_true", help="Output machine-readable JSON.")
    parser.add_argument("--quiet", action="store_true", help="Suppress OK message when there are no alerts or warnings.")
    args = parser.parse_args()

    if args.selftest:
        return selftest()

    if not args.global_agents and not args.project and not args.root:
        parser.print_help()
        return 1

    today = dt.date.today()
    all_alerts: list[str] = []
    all_warns: list[str] = []

    if args.global_agents:
        a, w = check_global_agents(args.global_agents)
        all_alerts.extend(a)
        all_warns.extend(w)

    if args.project:
        a, w = check_project(args.project.resolve(), today, allow_no_git=args.allow_no_git)
        all_alerts.extend(a)
        all_warns.extend(w)

    if args.root:
        root = args.root.resolve()
        if not root.is_dir():
            all_alerts.append(f"⚠ корневая папка не найдена: {root}")
        else:
            subs = discover_subordinate_dirs(root)
            exclude_pats = load_wsignore(root) + list(args.exclude)
            for child in sorted(root.iterdir()):
                if not child.is_dir() or child.name.startswith(".") or child.name in SERVICE_DIRS:
                    continue
                if is_excluded(child.name, exclude_pats):
                    continue
                if args.only_with_wiki and not (child / "_wiki").is_dir() and not (child / "AGENTS.md").is_file():
                    continue
                a, w = check_project(
                    child,
                    today,
                    is_subordinate=child.name.lower() in subs,
                    allow_no_git=args.allow_no_git,
                )
                all_alerts.extend(a)
                all_warns.extend(w)

    if args.json:
        print(json.dumps({"ok": not all_alerts, "alerts": all_alerts, "warns": all_warns}, ensure_ascii=False, indent=2))
    else:
        for line in all_alerts:
            print(line)
        for line in all_warns:
            print(line)
        if not all_alerts and not all_warns and not args.quiet:
            print("OK: все проверки в пределах порогов.")
    return 1 if all_alerts else 0


if __name__ == "__main__":
    sys.exit(main())
