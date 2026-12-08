# История изменений (`CHANGELOG.md`)

Формат версий — **SemVer** (`MAJOR.MINOR.PATCH`):
- **PATCH (`1.0.x`)** — исправления багов и уточнения документации без смены имён и форматов.
- **MINOR (`1.x.0`)** — новые навыки, хуки, скрипты или флаги с полной обратной совместимостью.
- **MAJOR (`x.0.0`)** — несовместимые изменения форматов или имён (всегда с явной инструкцией миграции).

Изменения каждого релиза группируются по 5 блокам (`Скрипты`, `Хуки`, `Навыки`, `Субагенты`, `Стандарт и документация`) — это позволяет безопасно использовать режим **выборочного обновления** (см. [PLUGIN.md](PLUGIN.md)).

---

## [1.2.0] — 2026-12-08

Улучшения по итогам полного боевого внедрения стандарта в живой портфель проектов: автоматический поиск утечек секретов, пошаговый навык внедрения, облегчённые шаблоны и понятный рост от 1 до 5+ проектов.

### Скрипты (`scripts/storage/`)
- `check-storage.py` (`# sync-version: 5`): добавлен детектор случайно забытых секретов (`sk-`, `ghp_`, `github_pat_`, `AIza`, `xox*`, приватные ключи, `password=`/`api_key=`) в глобальном и проектном `AGENTS.md`, `SKILL.md` и живых страницах `_wiki/` (без печати значения секрета; 19 детекторов в `--selftest`).
- `init-project.py` (`# sync-version: 3`): убраны дубли порогов `check-storage.py` и пустые заглушки из генерируемого `AGENTS.md`, добавлен флаг `--minimal` (~11 строк для портфелей с глобальным `AGENTS.md`) и правило `!.env.example` в `.gitignore`.

### Хуки (`scripts/hooks/` и `dsh-plugin.mjs`)
- Без изменений кода; в матрице `PLUGIN.md` честно отражён статус в `dsh` (5 `PreToolUse`-сторожей из коробки; `wake_after` на старте сессии пока только в Antigravity и Claude Code).

### Навыки (`skills/`)
- Добавлен 7-й навык `ws-adopt` (`skills/ws-adopt/SKILL.md`): 6-шаговая процедура безопасного внедрения в новый или уже живой проект (инвентаризация → preflight → секреты → разбор `AGENTS.md` → перенос и нарезка старых заметок по смыслу на ярусы C/D → финальная проверка и памятка владельцу).

### Субагенты (`agents/`)
- Без изменений.

### Стандарт и документация (`standard/`, `adapters/`, `templates/`)
- `standard/03-project-layout-and-tasks.md` и `PLUGIN.md`: добавлены **«Лестница масштаба: 1 → 2–3 → 5+ проектов»** (как расти без переделок) и памятка **«Как агент пользуется секретами, не читая их значений»** (`$env:VAR`, `.Length`, `.env` + `.env.example`, запрет хранить ключи в `SKILL.md`).
- `templates/AGENTS.project.md`: облегчён, убраны пустые заглушки, добавлена подсказка по выносу общей раскладки в глобальный `AGENTS.md`.

---

## [1.1.1] — 2026-12-08

Доработки по итогам повторного тест-прогона на **DeepSeek Harness (`dsh`)** под Windows 11 и улучшение онбординга для пользователей.

### Скрипты (`scripts/storage/`)
- `wiki-toc.py`: добавлен вывод сводки `(N разд., M стр.)` при обновлении проектного `_wiki/index.md` и предупреждение `⏳` о дублях ручных ссылок вне `<!-- toc:start/end -->`.
- `validate-plugin.py`: добавлена проверка отсутствия UTF-8 BOM (`\xef\xbb\xbf`) во всех JSON/YAML конфигах плагина (защита от тихого отказа мостов на Windows).

### Хуки (`scripts/hooks/` и `dsh-plugin.mjs`)
- Добавлен встроенный Cordis-плагин `dsh-plugin.mjs` (с тестом `scripts/hooks/dsh_plugin.test.py`, 6 кейсов): подписывается напрямую на `tools/pre-execute` в DeepSeek Harness, обходя нерабочий на Windows экспериментальный `@deepseek-ai/dsh-hooks-claude-code`, и убирает внешние npm-зависимости из `package.json`.
- `run-hook.mjs`: добавлен автопоиск встроенного Python из рантайма `dsh` (`<DSH_HOME>/dsh-runtimes/*/dependencies/python/python.exe`) и лёгкий живой журнал срабатываний (`~/.dsh/ws-hooks.log` или `WS_HOOK_LOG=<путь>` с автообрезкой > 256 КБ).
- `run_hook_launcher.test.py`: позитивные кейсы изолированы от `PATH` машины через `WS_PYTHON=sys.executable` + добавлена проверка живого журнала `WS_HOOK_LOG` (6 кейсов).

### Навыки (`skills/`)
- Без изменений.

### Субагенты (`agents/`)
- Без изменений.

### Стандарт и документация (`standard/`, `adapters/`, `templates/`)
- `PLUGIN.md` и `README.md`: добавлены требование перезапуска `dsh` после установки/обновления, описание встроенного Python и `ws-hooks.log`, а также новый раздел **«Первые 5 минут после установки и шпаргалка для человека»** (старт нового проекта, мягкая диагностика живого проекта с забитым `AGENTS.md` и 5 фраз на каждый день).

---

## [1.1.0] — 2026-12-08

Исправления и улучшения по итогам живого тест-прогона плагина на **DeepSeek Harness (`dsh`)** под Windows 11.

### Скрипты (`scripts/storage/`)
- `check-storage.py`: добавлена поддержка `[[wikilinks]]` наравне с markdown-ссылками в `_wiki/index.md` (убран рассинхрон с `wiki-toc.py`), флаги `--allow-no-git`, `--exclude <glob>`, `.wsignore`, `--only-with-wiki`, `--json` и `--quiet`; расширен `--selftest` (18 детекторов).
- `validate-plugin.py`: добавлена проверка `hooks/dsh-hooks.json` (в т. ч. нижний регистр матчеров инструментов `dsh`), проверка лаунчера `scripts/hooks/run-hook.mjs` и проверка наличия `@deepseek-ai/dsh-hooks-claude-code` + `@deepseek-ai/dsh-hook-protocol` в `package.json` `dependencies`.

### Хуки (`scripts/hooks/`)
- `_common.py`: добавлена поддержка Windows-инструмента `pwsh` / `powershell` (и полей `script` / `task`) для `dsh`.
- Добавлен кросс-платформенный лаунчер `scripts/hooks/run-hook.mjs` (с тестом `run_hook_launcher.test.py`): обходит заглушку `python3.exe` Microsoft Store на Windows, поддерживает `WS_PYTHON` и громко сообщает при отсутствии Python 3.
- Добавлен единый источник правды `scripts/hooks/hooks-manifest.json` + генератор `scripts/hooks/sync-hooks.py` (`--write` / `--check` / `--selftest`): генерирует `hooks.json` (Antigravity), `hooks/hooks.json` (Claude Code) и отдельный `hooks/dsh-hooks.json` (DSH с матчерами `bash|pwsh|read|subagent` и `timeout: 15`).
- Добавлен `scripts/hooks/doctor.py` (`ws-doctor`) — живой smoke-тест интерпретатора, лаунчера и реального срабатывания каждого хука.

### Навыки (`skills/`)
- В `cordis.patch.yml` добавлена авторегистрация 6 навыков `ws-*` в `dsh` через изолированный провайдер `@deepseek-ai/dsh-skill-filesystem` (`providerName: ws-standard`, `includeDefaultRoots: false`, `customSkillDirs` относительно пакета).

### Субагенты (`agents/`)
- Без изменений профилей; в `PLUGIN.md` и `README.md` честно отражён статус в `dsh` (передача промптом при вызове `subagent`).

### Стандарт и документация (`standard/`, `adapters/`, `templates/`)
- `package.json`: добавлены `dependencies` на `@deepseek-ai/dsh-hooks-claude-code` и `@deepseek-ai/dsh-hook-protocol` (`>=0.2.2-rc.5 <1.0.0`).
- `cordis.patch.yml`: пути `configPath`, `pluginRoot` и `customSkillDirs` переведены на безопасный `createRequire(baseUrl).resolve('agent-workspace-standard/package.json')` — `${CLAUDE_PLUGIN_ROOT}` теперь подставляется автоматически.
- `PLUGIN.md`, `README.md`, `scripts/README.md`, `adapters/harnesses-and-os.md`: добавлена честная матрица поддержки по 3 харнессам, убраны дубли примеров `dsh` (ссылки на канонические JSON/YAML), добавлена инструкция `mklink /J` для Windows, примечание по предрелизным версиям `dsh` и проверка через `doctor.py`.
- Добавлен GitHub Actions CI (`.github/workflows/ci.yml`) на `ubuntu-latest` и `windows-latest`: автоматически гоняет `validate-plugin.py` (включая сверку с `hooks-manifest.json`), тесты хуков, `doctor.py` и все `--selftest` скриптов хранилища.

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
