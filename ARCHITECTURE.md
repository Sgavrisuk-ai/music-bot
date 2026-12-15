# ARCHITECTURE.md

## 1. Структура проєкту

```
shazam-bot/
├── bot/                 # точка входу, збірка Dispatcher, webhook/polling
│   ├── main.py
│   └── app.py
├── config/settings.py   # усі налаштування з environment variables
├── database/            # моделі SQLAlchemy 2 (async), сесії, репозиторій
├── migrations/          # Alembic
├── music_sources/       # інтерфейс джерела + MusicBrainz (+ реєстр)
├── services/            # пошук, ліцензійна перевірка, доставка аудіо, посилання «Слухати на…»
├── handlers/            # /start /help /search, callbacks, адмін, помилки
├── keyboards/           # меню, список результатів, картка треку
├── middleware/          # сесія БД, користувач, антиспам
├── tests/               # pytest, моки зовнішніх API
├── Dockerfile, docker-compose.yml, entrypoint.sh, .env.example
└── SOURCES.md, HOSTING.md, NAMES.md, ARCHITECTURE.md, REPORT.md
```

## 2. Схема БД

```
users(id=telegram_id PK, username, first_name, language_code, is_blocked, created_at, last_seen_at)
sources(id PK, name UNIQUE, display_name, base_url, terms_url, enabled, terms_checked_at, notes)
tracks(id PK, source_id→sources, external_id, UNIQUE(source_id, external_id),
       title, artist, album, duration_ms, cover_url, source_url, audio_url,
       dedupe_key [index], disabled_at, disabled_reason, created_at, updated_at)
licenses(id PK, track_id→tracks UNIQUE, spdx_id, license_url, rights_holder, attribution_text,
         allowed_uses JSON, evidence_url, evidence_snapshot, verified_at, verified_by, created_at)
searches(id PK, user_id→users, query, query_norm [index], results_count, cache_hit, track_ids JSON, created_at)
search_cache(key PK, payload JSON, expires_at [index], created_at)
favorites(user_id→users, track_id→tracks, PK(user_id, track_id), created_at)
downloads(id PK, user_id→users, track_id→tracks, license_snapshot JSON, created_at)
statistics(id PK, day, metric, value, UNIQUE(day, metric))
```

Захист від дублювання: `UNIQUE(source_id, external_id)` + upsert; `dedupe_key` (artist|title) для виявлення дублів між джерелами; `favorites` — складений первинний ключ; `statistics` — `UNIQUE(day, metric)`.

## 3. Потік пошуку

```
Повідомлення → middleware (антиспам → сесія БД → користувач)
  → handlers.search → services.search.SearchService.search()
       1. очистити й нормалізувати запит (мін. 2 символи)
       2. кеш у БД (search_cache, TTL) → якщо є, взяти track_ids
       3. інакше: для кожного ввімкненого джерела → source.search() з таймаутом
          (помилка одного джерела не валить решту)
       4. upsert треків (дедуплікація), збереження в кеш
       5. відфільтрувати вимкнені треки/джерела (скарги), записати searches
  → картка зі списком + пагінація (5 на сторінку, callback `pg:`)
  → вибір треку → картка (`tr:`) → «Слухати на…» (лише URL) / «Аудіо» (лише якщо дозволено)
```

## 4. Правила ліцензійної перевірки (єдина «воротниця»)

Аудіо можна віддати **лише** через `AudioDeliveryService.authorize()`, який повертає `AuthorizedAudio` — об'єкт, який неможливо створити в іншому місці (приватний токен). `services/delivery.py` приймає тільки його й **єдиний** у коді викликає `send_audio`. Статичний тест гарантує, що жодний інший файл не відправляє медіа.

Аудіо **заборонене**, якщо хоч одна умова не виконана:

1. трек існує й не вимкнений (`disabled_at` порожній);
2. джерело ввімкнене;
3. є запис ліцензії;
4. ліцензію **підтверджено** (`verified_at`), є `evidence_url` і `evidence_snapshot`;
5. код ліцензії дозволений політикою (PD, CC0, CC BY — завжди; SA/NC/ND — лише за явним прапорцем у env; усе невідоме — ніколи);
6. для CC BY заповнено текст атрибуції;
7. серед `allowed_uses` є `distribute`;
8. є `audio_url` із схемою `https`.

Дані ліцензії від джерела (`TrackCandidate.license`) зберігаються як **непідтверджені**: підтверджує лише людина (адмін-команда з'явиться у Частині 2).

## 5. Швидке вимкнення

`/disable_track <id> <причина>`, `/disable_source <name>`, `/enable_source <name>` — лише для `ADMIN_IDS`. Вимкнене зникає з пошуку, карток і доставки одразу (перевірка в кожному запиті, не лише в кеші).

## 6. Точки розширення (10 → 10 000+ користувачів)

| Потреба | Де зараз | Куди розвивати |
|---|---|---|
| Кеш | таблиця `search_cache` (`services/cache.py` — інтерфейс) | Redis (Upstash) — замінити реалізацію |
| Антиспам | у пам'яті процесу (`middleware/throttle.py`) | Redis, коли буде кілька інстансів |
| Черги | відсутні | довгі джерела (IA, Jamendo) → фонова черга |
| Метрики | таблиця `statistics` | Prometheus / Sentry |
| Нові джерела | `music_sources/base.py` + реєстр | додати клас, без змін хендлерів |
