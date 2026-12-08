![Agent Workspace Standard](assets/social-preview.jpg)

# Agent Workspace Standard

Открытый, независимый от вендора стандарт организации рабочего пространства, правил, памяти, задач, навыков, субагентов и проверок для работы с ИИ-агентами.

Работает с любым современным харнессом (**Antigravity**, **Claude Code**, **Cursor**, **Codex**, **DeepSeek Harness (`dsh`)**) на **Windows, macOS и Linux**.

---

## Какую проблему это решает

При регулярной работе с ИИ-агентами проекты быстро упираются в одни и те же болезни:
- **Раздувание контекста (context rot):** правила и заметки разрастаются на тысячи строк, агент перестаёт их соблюдать.
- **Привязка к одному инструменту:** память проекта заперта в скрытой папке IDE, переехать на другой харнесс больно.
- **Потеря решений между сессиями:** агент переспрашивает или откатывает уже принятые решения, путает жалобы с решениями.
- **Текстовые запреты не работают:** модель снова и снова нарушает одно и то же «обязательно проверь / не делай так».

Этот стандарт лечит эти проблемы простой архитектурой без магии и привязки к одному продукту.

---

## 5 главных идей стандарта

1. **4 яруса чтения (A–D) с жёсткими порогами** — Каждый файл классифицируется по тому, как он попадает в контекстное окно: *A* (всегда в окне, `AGENTS.md` ≤ 150 строк), *B* (целиком по обращению, `SKILL.md` ≤ 500 строк), *C* (фрагментами по поиску), *D* (append-only история, никогда не читается целиком).
2. **Нейтральный канон + тонкие адаптеры** — Все правила, память и задачи живут в нейтральных Markdown-файлах **внутри git самого проекта** (`AGENTS.md`, `_wiki/`, `_ai/`). Конфиги харнессов — только тонкие указатели (1–5 строк) без дублирования текста.
3. **Развилка «Правило / Навык / Хук» + слепой тест** — В правила попадает только то, что нужно в *каждой* сессии и что модель *не делает сама* (проверяется слепым тестом). Процедуры под класс задач уходят в навыки (`SKILL.md`). Повторяющиеся нарушения лечатся программным хуком с расходом 0 токенов.
4. **Гигиена памяти и решений** — История правок выносится в `history/` (никогда не копится внизу живого файла), устаревшее стирается, заглушек-переходников нет. Отложенные задачи живут в `threads-parked.md` с датой пробуждения `wake_after: YYYY-MM-DD`. *Жалоба ≠ решение; молчание ≠ принято.*
5. **Инженерная дисциплина проверок** — «Контроль отрицания» (прежде чем объявить «0 ошибок», проверь заведомо плохой случай), «отчёт субагента — не первоисточник», «прибор с самотестом» (`--selftest` / `*.test.py` у каждого скрипта и хука), слепая проверка новых правил чистым субагентом без контекста.

---

## Быстрый старт: два пути внедрения

- **Путь 1 — Поставить как готовый плагин** (**Antigravity**, **Claude Code**, **DeepSeek Harness `dsh`**): подключает навыки (`ws-*`), хуки-сторожа и чистых read-only субагентов (в `dsh` субагенты передаются промптом — см. матрицу поддержки, установку и **шпаргалку первых 5 минут** в [PLUGIN.md](PLUGIN.md)). Плагин никогда не трогает ваши `AGENTS.md` и `_wiki/`. **Сразу после установки напишите агенту в чате проекта:** *«Подключи этот проект по `ws-adopt`»* — агент сначала сделает диагностику, покажет план и после «да» всё настроит.
- **Путь 2 — Внедрить без плагина (вручную или через агента, любой харнесс):** начните с Уровня 1 ниже и добирайте слои по мере роста проектов.

### Уровень 1 — Старт за 15 минут (0 скриптов, любой харнесс)
1. Скопируйте [templates/AGENTS.project.md](templates/AGENTS.project.md) в корень проекта как `AGENTS.md` (держите его ≤ 150 строк).
2. Если ваш харнесс ищет другой файл (например, Claude Code ждёт `CLAUDE.md`) — подключите тонкий указатель по таблице в [adapters/harnesses-and-os.md](adapters/harnesses-and-os.md).
3. Создайте папку `_wiki/`, скопируйте туда [templates/_wiki/threads-open.md](templates/_wiki/threads-open.md) (активные задачи, не больше 5–10 пунктов) и создайте пустую папку `_wiki/decisions/` для важных решений.
4. Положите рабочие черновики и одноразовые скрипты агента в `_ai/` (а внешнюю документацию для людей — в `docs/`, когда появится внешний читатель).
5. **Не хотите использовать GitHub?** Git работает полностью локально без аккаунтов и интернета (`git init`) — он нужен для истории и отката правок агента. Локальное bare-зеркало (`python3 scripts/storage/init-project.py /path/to/project --mirror /path/to/mirrors`) можно завести на втором диске/флешке или в отдельной папке на том же диске (вне папки проекта) — подробнее в [03-project-layout-and-tasks.md](standard/03-project-layout-and-tasks.md#6-локальный-git-без-github-и-локальное-bare-зеркало).

После этих 4 шагов в проекте появится минимальный каркас:
```text
<project>/
├── AGENTS.md
├── _wiki/
│   ├── threads-open.md
│   └── decisions/
└── _ai/
```

### Уровень 2 — Устойчивая система (1 час)
1. Добавьте [templates/_wiki/index.md](templates/_wiki/index.md) и [templates/_wiki/threads-parked.md](templates/_wiki/threads-parked.md) с полем `wake_after: YYYY-MM-DD`.
2. Если проектов несколько — заведите общую папку `_llm-wiki/` для знаний (`wiki/`) и переиспользуемых навыков (`skills/<name>/SKILL.md`).
3. Настройте глобальный `AGENTS.md` по [templates/AGENTS.global.md](templates/AGENTS.global.md) и заведите дневник причин [templates/reasons.md](templates/reasons.md).
4. Введите 5-шаговый ритуал закрытия сессии ([06-sessions-subagents-and-lint.md](standard/06-sessions-subagents-and-lint.md)).

### Уровень 3 — Автоматизация и защита (полный набор)
1. Подключите порогомер [scripts/storage/check-storage.py](scripts/storage/check-storage.py), сборщик оглавлений [scripts/storage/wiki-toc.py](scripts/storage/wiki-toc.py) и детектор дублей [scripts/storage/find-promoted-duplicates.py](scripts/storage/find-promoted-duplicates.py).
2. Включите базовые хуки-сторожа из [scripts/hooks/](scripts/hooks/) (защита секретов, запрет `git push` без подтверждения, запрет `git add -A` в общих репо, тормоз необратимых команд, запрет убийства процессов по имени, будильник `wake_after`) — вручную или через [PLUGIN.md](PLUGIN.md) — и проверьте их на своей машине командой `python3 scripts/hooks/doctor.py`.
3. Подключите профили чистых read-only субагентов ([ws-reviewer.md](agents/ws-reviewer.md), [ws-blind-reader.md](agents/ws-blind-reader.md), [ws-extractor.md](agents/ws-extractor.md)) и 7 базовых навыков из [skills/](skills/).
4. Если у вас **5+ проектов** — посмотрите опциональный режим «Штаб» в [examples/portfolio-hub.md](examples/portfolio-hub.md).

---

## Содержание репозитория

### Ядро стандарта (`standard/`)

| № | Файл | Что фиксирует |
|---|---|---|
| 01 | [01-workspace-and-layers.md](standard/01-workspace-and-layers.md) | 4+1 слоёв хранения, 4 яруса чтения A–D, пороги размеров, вынос истории в `history/`, запрет заглушек |
| 02 | [02-agents-md-and-rules.md](standard/02-agents-md-and-rules.md) | Единый `AGENTS.md`, правила подпапок, развилка «правило/навык/хук», слепой тест, `*reasons*.md`, слепая проверка правил |
| 03 | [03-project-layout-and-tasks.md](standard/03-project-layout-and-tasks.md) | Каркас проекта (`_wiki/`, `_ai/`, `docs/`), `threads-open.md` и `threads-parked.md`, таблица раскладки, отклонения, секреты |
| 04 | [04-shared-wiki-and-skills.md](standard/04-shared-wiki-and-skills.md) | Общая база знаний `_llm-wiki/` (`wiki/`, `skills/`, опционально `roles/`), кандидаты навыков, паспорта инструментов, оглавление |
| 05 | [05-hooks-and-checks.md](standard/05-hooks-and-checks.md) | Контракт хуков-сторожей, принцип «прибор с самотестом», порогомер и проверка целостности |
| 06 | [06-sessions-subagents-and-lint.md](standard/06-sessions-subagents-and-lint.md) | Чистые и наследующие субагенты, ревью кода, 5-шаговый ритуал закрытия сессии, двухуровневый линт |

### Плагин, адаптеры, примеры, шаблоны и скрипты

| Папка / файл | Назначение |
|---|---|
| [PLUGIN.md](PLUGIN.md) · [CHANGELOG.md](CHANGELOG.md) | Установка репозитория как готового плагина (**Antigravity**, **Claude Code**, **DeepSeek Harness `dsh`**), граница владения, безопасные и выборочные обновления (SemVer) |
| [skills/](skills/) | 7 базовых навыков стандарта с префиксом `ws-` (`ws-adopt`, `ws-agents-md-diet`, `ws-instrument-selftest`, `ws-negation-control`, `ws-rule-writing`, `ws-session-closing`, `ws-storage-lint`) |
| [agents/](agents/) | 3 чистых read-only субагента с префиксом `ws-` (`ws-reviewer`, `ws-blind-reader`, `ws-extractor`) |
| [adapters/harnesses-and-os.md](adapters/harnesses-and-os.md) | Сводная матрица подключения для **Antigravity**, **Claude Code**, **Cursor**, **Codex**, **DeepSeek Harness (`dsh`)** и ОС (**Windows**, **macOS/Linux**) |
| [examples/portfolio-hub.md](examples/portfolio-hub.md) | Опциональное расширение для портфеля из 5+ проектов: центральный «штаб», общие `tools/`, реестр поручений `threads-delegated.md` |
| [examples/solo-founder-profile.md](examples/solo-founder-profile.md) | Пример настройки под соло-основателя (делегирование профессиональных вопросов ролям-субагентам) |
| [templates/](templates/) | Готовые Markdown-болванки для копирования в проект: глобальный и проектный `AGENTS.md`, `_wiki/`, `SKILL.md`, `reasons.md` |
| [scripts/](scripts/README.md) | Кроссплатформенные Python-скрипты с самотестами (`check-storage.py`, `wiki-toc.py`, `init-project.py`, `threads-tool.py`, `move-history.py`, `find-promoted-duplicates.py`, `validate-plugin.py`) и 6 универсальных хуков с `*.test.py` |

---

## Лицензия

[MIT](LICENSE) — можно свободно использовать, копировать шаблоны и скрипты, адаптировать под свои проекты и харнессы.
