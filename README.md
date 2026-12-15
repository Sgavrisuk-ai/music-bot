# Telegram-бот для текстового пошуку музики (робоча назва SHAZAM)

Користувач пише назву пісні чи виконавця → бот показує список, картку треку, посилання «Слухати на…» і **надсилає аудіо лише якщо в треку є підтверджена вільна ліцензія**.

Стан: **Частина 1 (MVP-ядро)**. Деталі — у `REPORT.md`.

## Документи
- `SOURCES.md` — каталоги музики, ліміти, умови, висновки
- `HOSTING.md` — безкоштовні хостинги, вибір основного й запасного, webhook vs polling
- `NAMES.md` — альтернативи назві «Shazam»
- `ARCHITECTURE.md` — структура, схема БД, потік пошуку, ліцензійні правила
- `REPORT.md` — що зроблено, що реально запущено, що ні

## Змінні середовища
Усі налаштування — через environment variables (див. `.env.example`). Обов'язкові: `BOT_TOKEN`, `MB_CONTACT`, `DATABASE_URL`. Для `MODE=webhook` ще `WEBHOOK_BASE_URL` і `WEBHOOK_SECRET`.

**Секрети не комітити.** Файл `.env` у `.gitignore`.

## Запуск (для розробників)
```
pip install -r requirements.txt
alembic upgrade head
python -m bot.main
```
Docker: `docker build -t music-bot . && docker run --env-file .env music-bot` (міграції виконуються автоматично в `entrypoint.sh`).

## Тести
```
pip install -r requirements-dev.txt
pytest
```
Тести використовують SQLite і моки (Telegram, MusicBrainz) — мережа й токен не потрібні.

## Команди бота
`/start`, `/help`, `/search <запит>`, `/favorites`, `/id`; адміністратор (`ADMIN_IDS`): `/disable_track`, `/enable_track`, `/disable_source`, `/enable_source`.

## Правила про права
Невідомий статус прав = аудіо заборонене. Єдиний шлях до аудіо — `services/licensing.py` → `services/delivery.py`; це перевіряється тестами (`tests/test_licensing.py`, `tests/test_static_guard.py`).
