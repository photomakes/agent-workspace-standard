# История изменений (`CHANGELOG.md`)

Формат версий — **SemVer** (`MAJOR.MINOR.PATCH`):
- **PATCH (`1.0.x`)** — исправления багов и уточнения документации без смены имён и форматов.
- **MINOR (`1.x.0`)** — новые навыки, хуки, скрипты или флаги с полной обратной совместимостью.
- **MAJOR (`x.0.0`)** — несовместимые изменения форматов или имён (всегда с явной инструкцией миграции).

Изменения каждого релиза группируются по 5 блокам (`Скрипты`, `Хуки`, `Навыки`, `Субагенты`, `Стандарт и документация`) — это позволяет безопасно использовать режим **выборочного обновления** (см. [PLUGIN.md](PLUGIN.md)).

---

## [1.0.0] — 2026-12-07

### Скрипты (`scripts/storage/`)
- Добавлен валидатор плагина `scripts/storage/validate-plugin.py` (с `--selftest`): проверяет 3 манифеста, совпадение версий, пути хуков, префиксы `ws-` и отсутствие битых ссылок.
- Базовый набор скриптов контроля: `check-storage.py`, `wiki-toc.py`, `init-project.py` (включая `--mirror` для локального bare-зеркала), `threads-tool.py`, `move-history.py`, `find-promoted-duplicates.py`.

### Хуки (`scripts/hooks/`)
- Подключены все 6 универсальных Python-хуков в корневой `hooks.json` (Antigravity) и `hooks/hooks.json` (Claude Code / DeepSeek Harness): `ws-secret-guard`, `ws-git-push-guard`, `ws-git-add-all-guard`, `ws-irreversible-guard`, `ws-kill-by-name-guard`, `ws-wake-after-reminder`.

### Навыки (`skills/`)
- 6 базовых навыков вынесены из `templates/skills/` в единый канон в корне с префиксом изоляции `ws-`: `ws-agents-md-diet`, `ws-instrument-selftest`, `ws-negation-control`, `ws-rule-writing`, `ws-session-closing`, `ws-storage-lint`.

### Субагенты (`agents/`)
- 3 чистых read-only профиля вынесены из `templates/` в единый канон в корне с префиксом `ws-`: `ws-reviewer`, `ws-blind-reader`, `ws-extractor`.

### Стандарт и документация (`standard/`, `adapters/`, `templates/`)
- Репозиторий оформлен как мультихарнесс-плагин с 3 тонкими манифестами без дублирования логики: `plugin.json` (Antigravity), `.claude-plugin/plugin.json` (Claude Code), `package.json` + `cordis.patch.yml` (DeepSeek Harness `dsh`).
- Добавлен [PLUGIN.md](PLUGIN.md) с правилами установки, границей владения, политикой безопасных обновлений (плагин целиком и выборочное обновление по блокам) и разбором дублей с личными навыками.
- Добавлен сценарий **локального git без GitHub** и локального bare-зеркала на втором диске (`README.md`, `standard/03-project-layout-and-tasks.md`, `templates/AGENTS.global.md`).
