<div align="center">
  <img src="nanobot_logo.png" alt="nanobot" width="500">
  <h1>nanobot: AI-агент с кросс-устройственной памятью</h1>
  <p>
    <img src="https://img.shields.io/badge/python-≥3.11-blue" alt="Python">
    <img src="https://img.shields.io/badge/license-MIT-green" alt="License">
  </p>
</div>

Форк оригинального проекта [HKUDS/nanobot](https://github.com/HKUDS/nanobot) с ключевым дополнением — **синхронизацией памяти между устройствами**.

## 🤔 Зачем этот форк?

Оригинальный nanobot — превосходный AI-агент, но его память живёт только на одном устройстве. Это накладывает ограничения:

- **Агент должен работать 24/7** на сервере, чтобы не терять контекст при переключении между устройствами
- Если вы запускаете агента **на домашнем ПК**, а потом хотите продолжить **на ноутбуке** — память не переносится
- Чтобы не терять накопленные знания (SOUL.md, USER.md, MEMORY.md), приходится держать агента включённым постоянно — это дорого и не всегда нужно

**Решение:** синхронизация файлов памяти через Git-репозиторий. Можно:

- Запускать агента **только когда нужно** — на любом устройстве
- Выключить сервер — память сохранится в Git
- Переключиться с рабочего ПК на домашний ноутбук — агент подтянет последнее состояние памяти
- Не платить за сервер, который работает 24/7

---

## 🧠 Что добавлено в этом форке

### 1. Memory Sync — синхронизация оригинальной памяти

Автоматически синхронизирует файлы памяти агента между устройствами через отдельный Git-репозиторий.

**Как это работает:**

При запуске агента:
- Читает конфигурацию из `<workspace>/memory/memory_sync_config.json`
- Если синхронизация включена → пулит файлы памяти из удалённого Git-репозитория (clone/fetch/pull/rebase)
- Применяет их в локальную workspace

После каждого завершённого диалога:
- Экспортирует текущие файлы памяти из workspace в локальный Git-репозиторий
- Создаёт коммит (`git add` + `git commit`)
- Пушит изменения в удалённый репозиторий

**Синхронизируемые файлы:**

| Файл | Назначение |
|------|-----------|
| `SOUL.md` | Личность и системная инструкция агента |
| `USER.md` | Информация о пользователе |
| `memory/MEMORY.md` | Долговременная память (Dream consolidation) |
| `memory/history.jsonl` | Суммаризированная история сессий |
| `memory/.cursor` | Курсор обработанных записей |
| `memory/.dream_cursor` | Курсор Dream-консолидации |

> **Важно:** синхронизируется именно долговременная память (файлы, управляемые Dream), а не оперативная история текущего диалога (`sessions/*.jsonl`).

**Управление через чат-команды:**

| Команда | Действие |
|---------|----------|
| `/memory-sync` | Показать статус синхронизации |
| `/memory-sync on` | Запросить подтверждение включения |
| `/memory-sync on confirm` | Включить без принудительного пула |
| `/memory-sync on sync` | Включить и сразу запуллить с удалённого репозитория |
| `/memory-sync off` | Выключить синхронизацию |
| `/memory-sync sync` | Принудительный пинг (pull из репозитория) |

**Настройка:**

Конфигурация сохраняется в `<workspace>/memory/memory_sync_config.json` (создаётся автоматически):

```json
{
  "enabled": false,
  "repo_url": "https://github.com/your/repo.git",
  "branch": "main",
  "repo_dir": "memory/sync_repo",
  "tracked_files": [
    "SOUL.md",
    "USER.md",
    "memory/MEMORY.md",
    "memory/history.jsonl",
    "memory/.cursor",
    "memory/.dream_cursor"
  ]
}
```

**Технические детали:**
- Асинхронная работа через `asyncio.Lock` — не блокирует основной цикл агента
- Все Git-операции выполняются в отдельном потоке (`asyncio.to_thread`)
- Двухфазное включение (`on` → `on confirm`) — защита от случайной перезаписи памяти
- Git без интерактивного ввода (`GIT_TERMINAL_PROMPT=0`)

---

## 🚀 Быстрый старт

### 1) Установка

```bash
git clone https://github.com/Fatalist0001/nanobotwithtransfermemory.git
cd nanobot

# Установка зависимостей (с dev-зависимостями для тестов)
uv sync --extra dev

# Или только runtime:
uv sync
```

### 2) Конфигурация

Используйте готовый конфиг `testconfig.json` в корне проекта или создайте свой:

```bash
# Секреты через .env (создайте в корне проекта)
cat > .env << 'EOF'
NANOBOT_TEST_TELEGRAM_TOKEN=your_telegram_token
NANOBOT_TEST_MISTRAL_API_KEY=your_mistral_api_key
EOF
```

**Профили агента в testconfig.json:**

- `agents.defaults` — Mistral (`mistral-small-latest`) для полноценной работы
- `agents.test` — Ollama + Qwen 3.5 0.8B для быстрых тестов

### 3) Запуск

```bash
# С авто-подгрузкой .env (рекомендуется)
uv run --env-file .env nanobot agent --config testconfig.json

# Или с экспортом переменных:
set -a
source .env
set +a
uv run nanobot agent --config testconfig.json

# Интерактивный режим
uv run --env-file .env nanobot agent --config testconfig.json

# С отдельным workspace
uv run --env-file .env nanobot agent --config testconfig.json --workspace /tmp/nanobot_ws

# Gateway (Telegram и другие каналы из конфига)
uv run --env-file .env nanobot gateway --config testconfig.json

# OpenAI-compatible API сервер
uv run --env-file .env nanobot serve --config testconfig.json
```

**Полезные флаги:**

| Флаг | Описание |
|------|----------|
| `--logs` | Показать runtime-логи |
| `--no-markdown` | Plain text вывод |
| `--session <id>` | Конкретная сессия (например `cli:direct`) |

### 4) Тестирование

```bash
uv run --extra dev pytest

# Линтер
uv run --extra dev ruff check .
```

---

## 📦 Новые файлы в проекте

```
├── .codex                          # Маркер-файл
├── testconfig.json                 # Конфиг для тестирования (Mistral + Ollama)
├── UV_QUICKSTART_RU.md             # Быстрый старт через uv
├── README_original.md              # Оригинальный README из upstream
├── nanobot/
│   ├── agent/
│   │   ├── loop.py                 # + memory_sync инициализация и хуки
│   │   └── memory_sync.py          # [NEW] Сервис синхронизации памяти
│   ├── command/
│   │   └── builtin.py              # + команда /memory-sync
│   └── ...
└── tests/
    ├── agent/
    │   └── test_memory_sync.py     # [NEW] Тесты MemorySyncService
    └── command/
        └── test_memory_sync_command.py # [NEW] Тесты команды /memory-sync
```

---

## 📋 Команды в чате

| Команда | Описание |
|---------|----------|
| `/new` | Начать новый разговор |
| `/stop` | Остановить текущую задачу |
| `/restart` | Перезапустить бота |
| `/status` | Статус бота |
| `/dream` | Запустить Dream-консолидацию вручную |
| `/dream-log` | Показать последнее изменение Dream |
| `/dream-restore` | Откатить память к предыдущему состоянию |
| `/memory-sync` | Управление кросс-устройственной синхронизацией |
| `/help` | Справка |

---

## 📜 Лицензия

MIT License. См. [LICENSE](./LICENSE).

---

## 🔄 Обновление из upstream

```bash
git remote add upstream https://github.com/HKUDS/nanobot.git
git fetch upstream
git merge upstream/main
```

---

*Форк сохраняет полную совместимость с оригинальным HKUDS/nanobot. Все изменения являются аддитивными — ни одна оригинальная функция не удалена и не изменена.*