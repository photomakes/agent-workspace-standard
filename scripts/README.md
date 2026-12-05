# Скрипты контроля и базовые хуки (`scripts/`)

Все скрипты написаны на **стандартной библиотеке Python 3.10+** (без `pip install` и внешних зависимостей), работают на **Windows, macOS и Linux** и снабжены встроенными тестами (принцип «прибор с самотестом»).

---

## 1. Скрипты контроля хранилищ (`scripts/storage/`)

- **`check-storage.py`** — порогомер ярусов A–D для одного проекта (`--project`) или целого рабочего пространства (`--root`).
  ```bash
  # Самотест (проверяет, что детекторы реально срабатывают на битых данных)
  python3 scripts/storage/check-storage.py --selftest

  # Проверка одного проекта
  python3 scripts/storage/check-storage.py --project /path/to/my-project

  # Проверка всей папки проектов (+ опционально глобальный AGENTS.md)
  python3 scripts/storage/check-storage.py --root /path/to/workspace --global-agents ~/.gemini/config/AGENTS.md
  ```

- **`wiki-toc.py`** — автосборка `wiki/index.md` из шапок страниц (`**Суть:**`, `**Ищут:**`), обновление `## Оглавление` в `*reasons*.md`, проверка лимитов и битых `[[wikilinks]]`.
  ```bash
  # Самотест
  python3 scripts/storage/wiki-toc.py --selftest

  # Проверка без записи
  python3 scripts/storage/wiki-toc.py --wiki /path/to/_llm-wiki

  # Проверка и обновление оглавления
  python3 scripts/storage/wiki-toc.py --wiki /path/to/_llm-wiki --write
  ```

---

## 2. Базовые хуки-сторожа (`scripts/hooks/`)

| Файл | Событие | Что делает |
|---|---|---|
| `secret_guard.py` | `PreToolUse` | Запрещает чтение `.env` / `.secrets/` / приватных SSH-ключей, дампы окружения и передачу сырых токенов в промпт субагента |
| `git_push_guard.py` | `PreToolUse` | Требует подтверждения (или блокирует) на любой `git push` |
| `irreversible_guard.py` | `PreToolUse` | Останавливает `rm -rf`, `Remove-Item -Recurse -Force`, `git reset --hard`, `git clean -f`, `DROP TABLE`, `DELETE FROM` без `WHERE` |
| `wake_after_reminder.py` | `SessionStart` | Напоминает на старте сессии о просроченных датах `wake_after: YYYY-MM-DD` в `_wiki/threads-*.md` |

### Мультихарнесс-поддержка

Хуки автоматически распознают формат входного JSON:
- **Antigravity** (`toolCall: {name, args}`) → возвращает JSON `{"decision": "allow"|"deny"|"force_ask", "reason": "..."}` с кодом выхода `0`.
- **Claude Code / Codex / DeepSeek Harness (`dsh`)** (`tool_name` + `tool_input`) → при блокировке пишет причину в `stderr` и завершается с кодом выхода `2` (при разрешении — код `0`).

При необходимости протокол можно задать явно через переменную окружения `HOOK_PROTOCOL=antigravity` или `HOOK_PROTOCOL=exitcode`.

### Запуск всех тестов хуков

```bash
python3 scripts/hooks/run_all_tests.py
```

*(На Windows используйте `python -X utf8 ...`.)*
