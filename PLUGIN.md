# Плагин `agent-workspace-standard`: установка и безопасные обновления

Этот репозиторий устроен по принципу **«нейтральный канон + 3 тонких манифеста»**: один набор навыков (`skills/`), чистых субагентов (`agents/`) и Python-хуков (`scripts/hooks/`) подключается как готовый плагин в **Antigravity**, **Claude Code** и **DeepSeek Harness (`dsh`)** — без дублирования логики.

Если вы не хотите ставить плагин (или используете другой харнесс — Cursor, Codex), все документы (`standard/`), шаблоны (`templates/`), навыки (`skills/`), профили (`agents/`) и скрипты (`scripts/`) точно так же работают при ручном копировании или настройке через агента (см. [README.md](README.md)).

---

## 1. Матрица поддержки и установка в 3 харнессах

> **Требования:** для скриптов и хуков нужен **Python 3.10+**; для лаунчера хуков в Claude Code и `dsh` — **Node.js 20.16+** (как правило, уже установлен вместе с харнессом).

| Харнесс | Навыки (`ws-*`, 6 шт.) | Субагенты (`ws-*`, 3 шт.) | Хуки-сторожа (6 шт.) |
|---|---|---|---|
| **Antigravity** | ✅ Из коробки (`skills/`) | ✅ Из коробки (`agents/`) | ✅ Из коробки (`hooks.json`) |
| **Claude Code** | ✅ Из коробки (`skills/`) | ✅ Из коробки (`agents/`) | ✅ Из коробки (`hooks/hooks.json` + `run-hook.mjs`) |
| **DeepSeek Harness (`dsh`)** | ✅ Из коробки (`ws-skills` в `cordis.patch.yml`) | ⚠️ Ручной промпт (в `dsh` нет файлового реестра профилей; используйте текст из `agents/ws-*.md` при вызове `subagent`) | ✅ Из коробки (`ws-hooks` → `hooks/dsh-hooks.json` с `pluginRoot` и `run-hook.mjs`) |

### Antigravity
Манифест: `plugin.json` и `hooks.json` в корне репозитория.

```bash
# Вариант 1: клонировать напрямую в пользовательскую папку плагинов
git clone https://github.com/photomakes/agent-workspace-standard.git ~/.gemini/config/plugins/agent-workspace-standard

# Вариант 2: клонировать в удобную папку и подключить через ~/.gemini/config/plugins.json
```
После установки плагин появляется в разделе **Customizations** (включается и выключается живым переключателем без правки `config.json`).

### Claude Code
Манифест: `.claude-plugin/plugin.json` и `hooks/hooks.json`.

Внутри сессии Claude Code (установка напрямую из GitHub):
```text
/plugin install https://github.com/photomakes/agent-workspace-standard
```

Для локальной проверки и отладки (в терминале из локального клона репозитория):
```bash
claude plugin validate .
claude --plugin-dir /path/to/agent-workspace-standard
```

### DeepSeek Harness (`dsh`)
Манифест: `package.json` (`dsh.bundle.patch` + зависимости `@deepseek-ai/dsh-hooks-claude-code` и `@deepseek-ai/dsh-hook-protocol`) и `cordis.patch.yml` (монтирует `ws-hooks` на `hooks/dsh-hooks.json` с автоподстановкой `pluginRoot` и `ws-skills` на `skills/` через изолированный провайдер `@deepseek-ai/dsh-skill-filesystem`).

```bash
# Узнать имя профиля (если нужно) и установить плагин
dsh plugin --profile <name> add "github:photomakes/agent-workspace-standard"
```

После установки проверьте живую работу хуков и интерпретатора Python на вашей машине — выполните из папки установленного пакета (`<папка-профиля>/node_modules/agent-workspace-standard/` или вашего локального клона; работает и в десктопном Electron-профиле, где `dsh --dump-config` недоступен):
```bash
# На Windows используйте python (или py -3), на macOS/Linux — python3
python scripts/hooks/doctor.py
```

> **Примечания для `dsh`:**
> - **Предрелизные версии `dsh` (например `0.2.2-rc.5`):** если при установке в логе появится ошибка несовпадения peer-версий, посмотрите версию рантайма командой `dsh --version` и доустановите пакеты этой же версии: `dsh plugin --profile <name> add "@deepseek-ai/dsh-hooks-claude-code@<версия>" "@deepseek-ai/dsh-hook-protocol@<версия>"`.
> - **Ручное подключение навыков (если ставите без бандл-патча `cordis.patch.yml`):** на macOS/Linux — `ln -s`, на Windows в **`cmd.exe`** — junction без прав администратора (повторите для нужных папок `ws-*` из раздела 4): `mklink /J "%USERPROFILE%\.dsh\skills\ws-storage-lint" "<путь-к-плагину>\skills\ws-storage-lint"`.
> - **Субагенты `ws-*`:** в `dsh` субагенты создаются динамически — копируйте системный промпт из `agents/ws-reviewer.md`, `agents/ws-blind-reader.md` или `agents/ws-extractor.md` (лежат в папке установленного пакета/клона) при вызове `subagent`.

---

## 2. Жёсткая граница владения

Плагин поставляет **только переиспользуемые инструменты** и соблюдает жёсткую границу:

- **Принадлежит плагину (только чтение):** `skills/ws-*/`, `agents/ws-*.md`, `scripts/hooks/`, `scripts/storage/`, манифесты и документация.
- **Принадлежит пользователю (плагин никогда не трогает):** корневой и глобальный `AGENTS.md`, `_wiki/`, `_ai/`, `.secrets/`, `.env`, `docs/` и рабочий код проектов.
- **Никаких скрытых `rules/AGENTS.md`:** плагин не дописывает фоновых правил в ярус A, чтобы не раздувать контекст и не спорить с вашим собственным `AGENTS.md`.

---

## 3. Политика безопасных обновлений (2 режима)

- **Никаких фоновых автообновлений:** плагин не ходит в сеть сам и не перезаписывает файлы без явного действия пользователя.
- **SemVer + `CHANGELOG.md`:** версия синхронизирована во всех 3 манифестах (`plugin.json`, `.claude-plugin/plugin.json`, `package.json`). Каждый релиз в [CHANGELOG.md](CHANGELOG.md) разбит на 5 блоков: `Скрипты`, `Хуки`, `Навыки`, `Субагенты`, `Стандарт`.

Выберите удобный режим обновления:

### Режим 1 — Плагин целиком (если вы не переделывали навыки и хуки под себя)
Обновляете пакет штатной командой харнесса (или `git pull` в папке плагина), предварительно заглянув в [CHANGELOG.md](CHANGELOG.md). Ваш выбор «включён / выключен» хранится в конфиге харнесса отдельно от папки плагина и не сбрасывается.

### Режим 2 — Выборочное обновление (если часть элементов у вас своя)
Если вы, например, держите свои доработанные навыки, но хотите получать обновления скриптов и хуков из стандарта, запишите в корневой `AGENTS.md` (или `_wiki/README.md`) короткий блок с путями и папкой назначения:

```markdown
## Синхронизация с agent-workspace-standard
- Источник: /path/to/agent-workspace-standard
- Обновлять: scripts/storage/ → tools/storage/, scripts/hooks/ → tools/hooks/
- Не трогать (свои): skills/, agents/
```

При выходе новой версии скажите агенту: *«Сверь мой список синхронизации с `CHANGELOG.md` в `agent-workspace-standard` и обнови только выбранные блоки, затем прогони самотесты»*. Агент обновит только разрешённые файлы и не заденет ваши кастомизации.

---

## 4. Изоляция имён `ws-*` и что делать при дублях

Все навыки и субагенты плагина имеют префикс **`ws-`**:
- Навыки: `ws-agents-md-diet`, `ws-instrument-selftest`, `ws-negation-control`, `ws-rule-writing`, `ws-session-closing`, `ws-storage-lint`.
- Субагенты: `ws-reviewer`, `ws-blind-reader`, `ws-extractor`.

Префикс гарантирует, что плагин **никогда не перекроет молча** ваши личные навыки (например, свой `session-closing` или `storage-lint`).

**Если при установке плагина или ревизии выяснилось, что у вас уже есть свои навыки с тем же смыслом**, попросите агента сверить их и выбрать один из вариантов:
1. Локальный навык — **неизменённая копия** старого шаблона стандарта → удалить локальную копию и пользоваться `ws-*` из плагина (чтобы получать обновления).
2. Локальный навык **существенно доработан под себя** → оставить свой навык, а из стандарта брать только нужные блоки через Режим 2 (выборочное обновление без установки плагина целиком), чтобы не держать два дубля.

---

## 5. Управление хуками и нюанс Windows

По умолчанию включены все 6 кроссплатформенных Python-хуков (подробное описание каждого — в [scripts/README.md](scripts/README.md)):
- `ws-secret-guard` — защита секретов и `.env`.
- `ws-git-push-guard` — запрет `git push` без подтверждения.
- `ws-git-add-all-guard` — запрет `git add -A` в общих репозиториях (список имён папок через запятую в переменной окружения ОС `GIT_ADD_GUARD_REPOS`, по умолчанию `_llm-wiki,_agent-backup`).
- `ws-irreversible-guard` — тормоз разрушительных команд (`rm -rf`, `git reset --hard`, `DROP TABLE`).
- `ws-kill-by-name-guard` — запрет массового убийства процессов по имени вместо PID.
- `ws-wake-after-reminder` — напоминание на старте сессии о просроченных `wake_after`.

**Как отключить отдельный хук или поменять команду запуска:**
- Если вам нужна постоянная индивидуальная конфигурация хуков (отключить часть хуков или заменить `python3` на `python -X utf8` на Windows без конфликтов при `git pull`), используйте **Режим 2** — скопируйте нужные записи в свой пользовательский `hooks.json` / `.claude/settings.json` (см. примеры в [adapters/harnesses-and-os.md](adapters/harnesses-and-os.md)).
- В локальном клоне плагина Antigravity для временного отключения достаточно поставить `"enabled": false` у нужного ключа `ws-*` в `hooks.json` (учтите, что локальная правка потребует слияния при `git pull`).

**Нюанс Windows (`python3` и заглушка Microsoft Store):**
- В **Claude Code** (`hooks/hooks.json`) и **DeepSeek Harness** (`hooks/dsh-hooks.json`) хуки запускаются через кросс-платформенный лаунчер `scripts/hooks/run-hook.mjs`: он сам пропускает заглушку Microsoft Store (`exit 9009`), находит рабочий Python 3 (`WS_PYTHON` → `PYTHON` → `python` / `py -3` / `python3`) и громко сообщает об ошибке, если Python 3 не найден. При необходимости укажите путь к интерпретатору в переменной окружения `WS_PYTHON`.
- В **Antigravity** (`hooks.json`) используется прямой вызов `python3`: на Windows отключите системную заглушку `python3.exe` в *Settings → Apps → Advanced app settings → App execution aliases* (либо подключите хуки через Режим 2 с `python -X utf8`).

---

## 6. Проверка целостности (для пользователей и мейнтейнеров)

Проверить живую работу хуков и интерпретатора на своей машине (`ws-doctor`, запускать из корня пакета/клона; на Windows используйте `python` или `py -3`):
```bash
python3 scripts/hooks/doctor.py
```

Перед релизом или после правок в самом репозитории `agent-workspace-standard` запустите синхронизацию, валидатор и тесты:

```bash
python3 scripts/hooks/sync-hooks.py --check
python3 scripts/storage/validate-plugin.py --selftest
python3 scripts/storage/validate-plugin.py
python3 scripts/hooks/run_all_tests.py
python3 scripts/hooks/doctor.py --selftest
```
