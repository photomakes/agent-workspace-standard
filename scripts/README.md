# Скрипты контроля и базовые хуки (`scripts/`)

Все скрипты написаны на **стандартной библиотеке Python 3.10+** (без `pip install` и внешних зависимостей), работают на **Windows, macOS и Linux** и снабжены встроенными тестами (принцип «прибор с самотестом»).

---

## 1. Скрипты контроля хранилищ (`scripts/storage/`)

- **`check-storage.py`** — порогомер ярусов A–D для одного проекта (`--project`) или целого рабочего пространства (`--root`). Поддерживает markdown-ссылки и `[[wikilinks]]`, файл исключений `.wsignore`, флаги `--allow-no-git`, `--exclude <glob>`, `--only-with-wiki`, `--json` и `--quiet`.
  ```bash
  # Самотест (проверяет, что детекторы реально срабатывают на битых данных)
  python3 scripts/storage/check-storage.py --selftest

  # Проверка одного проекта (в т. ч. без git)
  python3 scripts/storage/check-storage.py --project /path/to/my-project [--allow-no-git]

  # Проверка всей папки проектов (только с _wiki/AGENTS.md, с исключениями и JSON-выводом)
  python3 scripts/storage/check-storage.py --root /path/to/workspace --only-with-wiki --exclude "archive-*" [--json]
  ```

- **`wiki-toc.py`** — автосборка `wiki/index.md` общей вики (`--wiki`) и проектных `_wiki/index.md` с маркерами и подпапками (`--project`), обновление `## Оглавление` в `*reasons*.md`, проверка лимитов и битых `[[wikilinks]]`.
  ```bash
  # Самотест
  python3 scripts/storage/wiki-toc.py --selftest

  # Обновление проектного _wiki/index.md (с маркерами <!-- toc:start/end -->)
  python3 scripts/storage/wiki-toc.py --project /path/to/my-project --write

  # Обновление общей вики
  python3 scripts/storage/wiki-toc.py --wiki /path/to/_llm-wiki --write
  ```

- **`init-project.py`** — автосоздание каркаса нового проекта по стандарту (`AGENTS.md`, `.gitattributes`, `.gitignore`, `_wiki/` с автоиндексом, локальный `git init -b main` без GitHub и опционально локальное bare-зеркало на втором диске через `--mirror`).
  ```bash
  python3 scripts/storage/init-project.py --selftest
  python3 scripts/storage/init-project.py /path/to/new-project [--mirror /path/to/mirrors] [--antigravity]
  ```

- **`threads-tool.py`** — автоперенос задач `## §N` из `_wiki/threads-open.md` в `_wiki/history/threads-closed-YYYY-MM.md` (`--close`) или `_wiki/threads-parked.md` (`--park`), а также поиск следующего свободного номера (`--next-id`).
  ```bash
  python3 scripts/storage/threads-tool.py --selftest
  python3 scripts/storage/threads-tool.py --project . --next-id
  python3 scripts/storage/threads-tool.py --project . --close 5 --note "готово"
  python3 scripts/storage/threads-tool.py --project . --park 7 --wake-after 2027-01-15
  ```

- **`move-history.py`** — безопасный вынос встроенных разделов `## История` из живых `.md`-файлов в `_wiki/history/<имя>.md` (игнорирует блоки кода).
  ```bash
  python3 scripts/storage/move-history.py --selftest
  python3 scripts/storage/move-history.py /path/to/project/_wiki --write
  ```

- **`find-promoted-duplicates.py`** — ищет дубли между `<проект>/_wiki/` и общей базой `_llm-wiki/` (или глобальным `AGENTS.md`), а также правила, повторившиеся в 3+ проектах.
  ```bash
  # Самотест
  python3 scripts/storage/find-promoted-duplicates.py --selftest

  # Поиск дублей и кандидатов в глобальные правила
  python3 scripts/storage/find-promoted-duplicates.py --root /path/to/workspace --global-agents ~/.gemini/config/AGENTS.md
  ```

- **`validate-plugin.py`** — проверяет целостность плагина (все 3 манифеста, совпадение `name`/`version`, зависимости DSH в `package.json`, пути хуков и регистр матчеров в `hooks.json`, `hooks/hooks.json` и `hooks/dsh-hooks.json`, frontmatter и префиксы `ws-` у навыков и субагентов, отсутствие битых ссылок).
  ```bash
  python3 scripts/storage/validate-plugin.py --selftest
  python3 scripts/storage/validate-plugin.py
  ```

---

## 2. Базовые хуки-сторожа (`scripts/hooks/`)

| Файл | Событие | Что делает |
|---|---|---|
| `secret_guard.py` | `PreToolUse` | Запрещает чтение `.env` / `.secrets/` / приватных SSH-ключей, дампы окружения и передачу сырых токенов в промпт субагента |
| `git_push_guard.py` | `PreToolUse` | Требует подтверждения (или блокирует) на любой `git push` |
| `git_add_all_guard.py` | `PreToolUse` | Запрещает `git add -A / --all / -u / . / *` и `git commit -a / -am` в общих репозиториях (список задаётся через `GIT_ADD_GUARD_REPOS`) |
| `irreversible_guard.py` | `PreToolUse` | Останавливает `rm -rf`, `Remove-Item -Recurse -Force`, `git reset --hard`, `git clean -f`, `DROP TABLE`, `DELETE FROM` без `WHERE` |
| `kill_by_name_guard.py` | `PreToolUse` | Запрещает завершение процессов по имени (`pkill`, `killall`, `taskkill /IM`, `Stop-Process -Name`); требует явный PID |
| `wake_after_reminder.py` | `SessionStart` | Напоминает на старте сессии о просроченных датах `wake_after: YYYY-MM-DD` в `_wiki/threads-*.md` |

### Мультихарнесс-поддержка

Хуки автоматически распознают формат входного JSON:
- **Antigravity** (`toolCall: {name, args}`) → возвращает JSON `{"decision": "allow"|"deny"|"force_ask", "reason": "..."}` с кодом выхода `0`.
- **Claude Code / Codex / DeepSeek Harness (`dsh`)** (`tool_name` + `tool_input`) → при блокировке пишет причину в `stderr` и завершается с кодом выхода `2` (при разрешении — код `0`).

При необходимости протокол можно задать явно через переменную окружения `HOOK_PROTOCOL=antigravity` или `HOOK_PROTOCOL=exitcode`.

### Инфраструктура и диагностика хуков

- **`run-hook.mjs`** — кросс-платформенный Node.js-лаунчер для Claude Code и DeepSeek Harness (`dsh`): автоматически обходит заглушку `python3.exe` Microsoft Store на Windows, поддерживает переопределение через `WS_PYTHON` и громко сообщает, если Python 3 не найден.
- **`hooks-manifest.json` + `sync-hooks.py`** — единый источник правды для генерации и сверки `hooks.json` (Antigravity), `hooks/hooks.json` (Claude Code) и `hooks/dsh-hooks.json` (DSH) с одинаковыми таймаутами (`15` с) и корректными матчерами под каждый харнесс.
- **`doctor.py` (`ws-doctor`)** — живой smoke-тест установки на машине пользователя: проверяет Python, `run-hook.mjs`, синхронизацию конфигов и реальное срабатывание каждого сторожа (`exit 2` на заведомо опасном вызове).

### Запуск всех тестов и диагностики хуков

```bash
python3 scripts/hooks/run_all_tests.py
python3 scripts/hooks/sync-hooks.py --selftest
python3 scripts/hooks/doctor.py
```

*(На Windows используйте `python -X utf8 ...`.)*
