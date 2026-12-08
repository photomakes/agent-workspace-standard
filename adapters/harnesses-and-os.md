# Матрица адаптации под харнессы и ОС

Ядро стандарта (`standard/01`–`06`) не привязано ни к одному инструменту: канон всегда живёт в нейтральных файлах (`AGENTS.md`, `_wiki/`, `_ai/`, `SKILL.md`). Ниже показано, как подключить его к конкретному харнессу и операционной системе.

> **Быстрая установка как плагин:** для **Antigravity**, **Claude Code** и **DeepSeek Harness (`dsh`)** этот репозиторий можно установить целиком как готовый плагин (6 навыков `ws-*`, 3 субагента `ws-*`, 6 хуков) — см. [PLUGIN.md](../PLUGIN.md).

---

## 1. Сводная матрица по харнессам

| Элемент стандарта | Antigravity | Claude Code | Cursor | Codex | DeepSeek Harness (`dsh`) |
|---|---|---|---|---|---|
| **Правила проекта** | `AGENTS.md` (нативно) | `CLAUDE.md` с одной строкой `@AGENTS.md` (тонкий адаптер) | `AGENTS.md` или `.cursor/rules/project.mdc` с указателем на `AGENTS.md` | `AGENTS.md` (нативно) | `AGENTS.md` (нативно; при необходимости `CLAUDE.md` → `AGENTS.md`) |
| **Глобальные правила** | `~/.gemini/config/AGENTS.md` | `~/.claude/CLAUDE.md` (указатель или копия канона) | User Rules в настройках (указатель на глобальный канон) | `~/.codex/AGENTS.md` | Глобальный профиль `dsh` / `AGENTS.md` |
| **Правила подпапок** | Канон `<папка>/AGENTS.md` + адаптер `.agents/rules/<тема>.md` (`trigger: glob`) | `<папка>/CLAUDE.md` с `@AGENTS.md` или `.claude/rules/*.md` (`paths:`) | `.cursor/rules/<тема>.mdc` (`globs:`) со ссылкой на `<папка>/AGENTS.md` | `<папка>/AGENTS.md` (нативно по иерархии) | `<папка>/AGENTS.md` (нативно по иерархии) |
| **Навыки (`SKILL.md`)** | Автоиндексация через `~/.gemini/config/skills.json` (можно указать внешнюю папку `_llm-wiki/skills/` и `exclude`) | `.claude/skills/<name>/SKILL.md` или `~/.claude/skills/` (симлинк на `_llm-wiki/skills/<name>`) | `.cursor/rules/` или ссылка в `AGENTS.md` на `_llm-wiki/skills/` | `.agents/skills/` или `~/.codex/skills/` (симлинк на `_llm-wiki/skills/`) | Плагин через `@deepseek-ai/dsh-skill-filesystem` (`customSkillDirs` в [cordis.patch.yml](../cordis.patch.yml)) или `~/.dsh/skills/` (симлинк / `mklink /J`) |
| **Хуки-сторожа** | `~/.gemini/config/hooks.json` (`PreToolUse`, `PostToolUse`, `SessionStart`, `PreInvocation`); JSON `{"decision": "deny"\|"force_ask"}` | `~/.claude/settings.json` или `.claude/settings.json` (`PreToolUse`, `PostToolUse`, `SessionStart`, `UserPromptSubmit`); блокировка `exit 2` + `stderr` | Ограниченно / через pre-commit и задачи IDE | `.codex/hooks.json` (`command`-хуки) | `dsh-hook-protocol` через `@deepseek-ai/dsh-hooks-claude-code` на [hooks/dsh-hooks.json](../hooks/dsh-hooks.json) (нижний регистр инструментов `bash\|pwsh\|read\|subagent`, блокировка `exit 2` + `stderr`) |
| **Чистые субагенты (ревью, слепое чтение)** | `~/.gemini/config/agents/*.md` с `inheritCustomizations: false`, `inheritMcp: false`, read-only `tools` | `.claude/agents/*.md` (или `~/.claude/agents/*.md`) с ограниченным списком `tools` | Отдельный чат / агент с режимом Ask без лишнего контекста | Отдельная сессия / subagent с read-only песочницей | Файлового реестра профилей нет — передавайте текст из `agents/ws-*.md` в промпт при вызове `subagent` (см. [PLUGIN.md](../PLUGIN.md)) |

---

## 2. Как устроены тонкие адаптеры

Правило одно: **не дублировать текст правил**. Если харнесс требует свой формат файла, в него кладётся только ссылка на канонический `AGENTS.md`.

### Claude Code (`CLAUDE.md` в корне проекта)
```markdown
@AGENTS.md
```

### Antigravity (`.agents/rules/backend.md` для подпапки `backend/`)
```markdown
---
trigger: glob
globs: backend/**
---

Перед правками в `backend/` прочитай и соблюдай [backend/AGENTS.md](../../backend/AGENTS.md).
```

### Cursor (`.cursor/rules/backend.mdc` для подпапки `backend/`)
```markdown
---
description: Правила подпапки backend
globs: backend/**
alwaysApply: false
---

Перед правками в `backend/` прочитай и соблюдай `backend/AGENTS.md`.
```

### При работе с 2+ харнессами одновременно
Держите глобальный канон в одном нейтральном файле (например, в `_llm-wiki/global-AGENTS.md` или в общем конфиг-репозитории) и раскладывайте его в пути нужных харнессов простым скриптом-синхронизатором или симлинками — тогда правка вносится в одном месте.

---

## 3. Подключение базовых Python-хуков (`scripts/hooks/`)

Хуки из этого репозитория поддерживают **два протокола вывода** (управляется переменной окружения `HOOK_PROTOCOL` или автоопределением по формату входного JSON):

- **`antigravity`** (JSON-ответ в `stdout`: `{"decision": "allow" | "deny" | "force_ask", "reason": "..."}`, код выхода `0`).
- **`exitcode`** (для **Claude Code**, **Codex** и **DeepSeek Harness `dsh`**: оба решения `deny` и `force_ask` возвращают причину в `stderr` и завершаются с кодом выхода `2`, останавливая вызов до явного решения пользователя; при разрешении — код `0`).

### Пример для Antigravity (`~/.gemini/config/hooks.json`)
*(На Windows используйте `python -X utf8`, на macOS/Linux — `python3`.)*
```json
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "run_command|read_file",
        "hooks": [
          {
            "type": "command",
            "command": "python3 /path/to/agent-workspace-standard/scripts/hooks/secret_guard.py"
          }
        ]
      }
    ]
  }
}
```

### Пример для Claude Code (`.claude/settings.json`)
*(Протокол `exitcode` определяется автоматически по формату входного JSON — переменную `HOOK_PROTOCOL` задавать не нужно. Полный рабочий конфиг плагина — в [hooks/hooks.json](../hooks/hooks.json).)*
```json
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Bash|Read",
        "hooks": [
          {
            "type": "command",
            "command": "node /path/to/agent-workspace-standard/scripts/hooks/run-hook.mjs secret_guard.py",
            "timeout": 15
          }
        ]
      }
    ]
  }
}
```

### Подключение для DeepSeek Harness (`dsh`)
В `dsh` плагин подключается без внешних мостов и зависимостей через собственный Cordis-плагин на событии `tools/pre-execute`:
- Встроенный плагин перехвата: [dsh-plugin.mjs](../dsh-plugin.mjs) (читает правила из [scripts/hooks/hooks-manifest.json](../scripts/hooks/hooks-manifest.json), имена инструментов в нижнем регистре: `bash`, `pwsh`, `read`, `subagent`).
- Патч бандла (`ws-hooks` + `ws-skills`): [cordis.patch.yml](../cordis.patch.yml).
- Установка, перезапуск `dsh`, живой журнал `ws-hooks.log` и проверка `doctor.py`: [PLUGIN.md](../PLUGIN.md).

> **Примечание для DeepSeek Harness (`dsh`):** протокол `dsh-hook-protocol` исполняет только `type: "command"`-хуки (обработчики `http` / `prompt` пропускаются). Все хуки в `scripts/hooks/` являются `command`-скриптами на стандартной библиотеке Python 3.10+ без внешних зависимостей, а лаунчер `scripts/hooks/run-hook.mjs` автоматически обходит заглушку `python3.exe` Microsoft Store на Windows.

---

## 4. Адаптация под операционную систему (Windows vs macOS / Linux)

| Задача | Windows | macOS / Linux |
|---|---|---|
| **Запуск Python-хуков и UTF-8** | Использовать `python -X utf8` (отключить заглушку `App Execution Alias` для `python3.exe` в настройках Windows, если `python3` открывает Microsoft Store) | `python3` (UTF-8 по умолчанию) |
| **Хранение секретов (токены, ключи API)** | Переменные окружения пользователя (`HKCU:\Environment` / `setx`), локальный `.env` в `.gitignore` или менеджер секретов | `~/.zshrc` / `~/.bashrc` (с правами `600`), системный Keychain / `pass` / `1Password CLI`, локальный `.env` в `.gitignore` |
| **Фоновые проверки (порогомер, бэкапы)** | Планировщик заданий Windows (запуск без мигания окна через `conhost.exe --headless`) | `cron` (Linux) или `launchd` (macOS) |
| **Симлинки на общие навыки `_llm-wiki/skills/`** | NTFS Directory Junction (`mklink /J`) — не требует прав администратора | `ln -s /path/to/_llm-wiki/skills/<name> ...` |
| **Переносы строк в git** | Обязательный `.gitattributes` (`* text=auto eol=lf`, для `.cmd`/`.bat`/`.ps1` — `crlf`) | `.gitattributes` (`* text=auto eol=lf`) |
