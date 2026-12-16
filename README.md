# ORTA Context Gateway

Учебное веб-приложение: владелец ведёт короткую Personal Model, выдаёт разрешение конкретному получателю и может его отозвать. Получатель по токену доступа видит только согласованную проекцию. Спецификация — ТЗ v1.2.1 (заморожена). Этот репозиторий содержит базу PostgreSQL 16, backend FastAPI, адаптивный frontend и автотесты.

Пользовательский интерфейс по п. 3.4 ТЗ реализован поверх замороженного backend: `/` — владелец, `/recipient.html` — отдельный просмотр специалиста по токену. HTML5, CSS, Vanilla JS (ES Modules), локальные иконки Lucide; без Node-сборки и внешних runtime-зависимостей. Mobile/Desktop, Day/Night. Доступны API и Swagger (`/docs`, со своим CSP; при `APP_ENV=prod` `/docs`, `/redoc` и `/openapi.json` выключены).

Токен согласия показывается владельцу один раз. Специалист может повторно использовать его, пока разрешение действует; «Завершить просмотр» очищает клиентский сеанс, но не отзывает разрешение. Потерянный токен не восстанавливается: перевыпуск через отзыв прежнего разрешения и отдельное подтверждение новой выдачи. Это не одноразовый пароль и не ротация ключа. Полный текст ТЗ: `docs/ORTA_Context_Gateway_TZ_v1.2.1.md`.

Автотесты на GitHub запускает `.github/workflows/ci.yml` (PostgreSQL 16 через `docker compose`, затем `pytest -v -rs tests/`). Отдельные `.github/workflows/frontend-smoke.yml` и `frontend-live.yml` проверяют браузерные сценарии; результаты и ограничения — в [протоколе приёмки](docs/FRONTEND_ACCEPTANCE.md). Хостовый `psql` тестам не нужен.

## Системные требования

Нужны:

- `bash`
- GNU `date` (на macOS — `gdate` из coreutils)
- `jq`
- `openssl`
- Docker Compose v2 (`docker compose`)
- `python3` не ниже 3.11, с модулем `venv`
- `pytest` и остальные пакеты ставятся из `requirements.txt`

Проверка версий:

```bash
bash --version
date --version
jq --version
openssl version
docker compose version
python3 --version
```

PostgreSQL клиент на хосте не обязателен: `psql` и `pg_dump` вызываются внутри контейнера `postgres:16`.

## Запуск с нуля

Административные команды и процесс FastAPI — это **две сессии терминала**. `set -a; source .env.admin; set +a` оставляет в оболочке `ADMIN_DATABASE_URL`, `TEST_ADMIN_DATABASE_URL`, `POSTGRES_PASSWORD` и `APP_DB_PASSWORD`. Следующий `uvicorn` в том же окне их наследует и отказывается стартовать. Так и должно быть: это защита R-02, её не отключают.

`.env` — только runtime FastAPI (`orta_app`, JWT, флаги). `.env.admin` — пароль `orta_admin`, `ADMIN_DATABASE_URL` и переменные Docker. Приложение читает лишь `.env`. `docker compose --env-file .env.admin` эти переменные в оболочку не кладёт. `python -m scripts.migrate` и `python -m app.seed` читают `.env.admin` внутри своего процесса.

Клонирование и окружение (один раз, любая сессия):

```bash
git clone <ваш-репозиторий> orta-context-gateway && cd orta-context-gateway
./scripts/init_env.sh
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

База слушает только `127.0.0.1:5432`. При первом создании тома `db/init/000_roles.sh` создаёт роль `orta_app` и базу `orta_test`.

### Сессия 1. Административная: Docker, миграции, seed

В этом терминале `.env.admin` экспортируют. `uvicorn` отсюда не запускают.

```bash
cd orta-context-gateway
source .venv/bin/activate
set -a; source .env.admin; set +a
docker compose --env-file .env.admin up -d --wait db
python -m scripts.migrate
python -m app.seed
```

`--wait` дожидается healthy. Без него первая миграция может стартовать, пока PostgreSQL ещё инициализирует том.

Пароли владельцев и токены согласий печатает `python -m app.seed` и пишет в `.seed_secrets.env` (в git не попадает). Повторный засев рабочей базы — только явно, в этой же административной сессии. `--reset` требует `APP_ENV` `dev` или `test`; префикс задаёт его только этому процессу:

```bash
APP_ENV=dev RESET_ALLOWED_DBS=orta_gateway python -m app.seed --reset
```

По умолчанию `--reset` разрешён для `orta_test`.

Повторный прогон, когда файлы и база уже есть: `init_env.sh` пишет «уже существуют» и ничего не меняет; `docker compose ... up -d --wait db` оставляет контейнер запущенным; `python -m scripts.migrate` печатает `already applied` и `nothing to apply`; `python -m app.seed` без `--reset` завершается с кодом 2 и текстом `database is not empty`, данные не трогает.

### Сессия 2. Приложение: чистый терминал без `.env.admin`

Новое окно. Не выполняйте `source .env.admin` и не продолжайте сессию 1.

```bash
cd orta-context-gateway
source .venv/bin/activate
set -a; source .env; set +a
uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

- интерфейс владельца: `http://127.0.0.1:8000/` (пароль владельца из seed)
- интерфейс специалиста: `http://127.0.0.1:8000/recipient.html` (токен согласия, не пароль владельца)
- Swagger: `http://127.0.0.1:8000/docs`
- проверка: `curl -s http://127.0.0.1:8000/api/health` → `{"status":"ok","db":"ok"}`

Ручной запуск с fault injection на учебной базе. Скрипт сам снимает admin-переменные, поэтому его можно вызвать и после `source .env.admin`:

```bash
./scripts/run_app_test.sh
```

Это `APP_ENV=test`, `ENABLE_TEST_FAULT_INJECTION=true` и `DATABASE_URL` базы `orta_test`.

### Одна сессия: административные команды в подоболочке

Если отдельное окно неудобно, экспорт `.env.admin` держите внутри `( ... )`. После закрывающей скобки родительская оболочка этих переменных не видит, и в ней же стартует FastAPI.

```bash
cd orta-context-gateway
source .venv/bin/activate
(
  set -a
  source .env.admin
  set +a
  docker compose --env-file .env.admin up -d --wait db
  python -m scripts.migrate
  python -m app.seed
)
set -a; source .env; set +a
uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

Повторный засев в той же оболочке — тоже в подоболочке:

```bash
(
  set -a
  source .env.admin
  set +a
  APP_ENV=dev RESET_ALLOWED_DBS=orta_gateway python -m app.seed --reset
)
```

## Миграции

Тот же `python -m scripts.migrate`, что в запуске с нуля (нужен `ADMIN_DATABASE_URL` из `.env.admin`). Раннер применяет `db/migrations/*.sql` по порядку и пишет версию в `schema_migrations`. Повторный запуск на уже обновлённой базе ничего не меняет и печатает все четыре версии:

```text
already applied 001
already applied 002
already applied 003
already applied 004
nothing to apply
```

Первый запуск вместо `already applied` печатает `applying 001 (001_init.sql)` … `applying 004 (004_tighten_audit_details_checks.sql)`.

| Версия | Файл | Зачем |
| --- | --- | --- |
| `001` | `001_init.sql` | Таблицы, инварианты, триггеры, права `orta_app` |
| `002` | `002_add_revoke_reason.sql` | Колонка `consents.revoke_reason` без переписывания старых строк |
| `003` | `003_audit_details_by_event.sql` | Отдельный `CHECK` на `audit_events.details` для каждого `event_type` (**E-22**) |
| `004` | `004_tighten_audit_details_checks.sql` | Те же проверки без лазейки трёхзначной логики SQL: `UNKNOWN` / JSON `NULL` больше не проходят `CHECK` (**E-23**) |

`003` нужен, потому что общий белый список ключей не отличает `granted` от `revoked`. После него пустой `details` у повторного `revoked` отвергает `audit_details_revoked_chk` раньше уникального индекса; подробности в **E-22**. `004` нужен, потому что в `003` сравнение с SQL `NULL` даёт `UNKNOWN`, а `CHECK` считает `UNKNOWN` успехом. Подробности в **E-23** (`docs/SPEC_ERRATA.md`) и в `docs/DB_SCHEMA.md`. Файлы `001`–`004` не переписываются.

## Тесты

Предусловие: контейнер базы запущен (`docker compose --env-file .env.admin up -d --wait db` из административной сессии). Фикстуры сами читают `.env` и `.env.admin` внутри процесса pytest, накатывают миграции и seed в `orta_test` и поднимают uvicorn уже без admin-переменных. В оболочку эти файлы экспортировать не нужно: иначе следующий FastAPI в том же терминале унаследует секреты администратора.

Чистый терминал (новое окно или сессия приложения):

```bash
cd orta-context-gateway
source .venv/bin/activate
pytest -v -rs tests/
```

Если переменные нужно подставить явно, только подоболочка:

```bash
(
  set -a
  source .env
  source .env.admin
  set +a
  pytest -v -rs tests/
)
```

Ожидаемый итог: все тесты пройдены, `0 skipped`. Рабочая база `orta_gateway` автотестами не изменяется. В прогоне этой поставки: **84 passed, 0 skipped, 0 failed** (40.36 с), схема до миграции `004` включительно. Журнал: `docs/evidence/pytest_all.txt`.

Fault injection в автотестах включают фикстуры. Вручную он допустим только при `APP_ENV` `dev` или `test`. При `APP_ENV=prod` процесс с `ENABLE_TEST_FAULT_INJECTION=true` не стартует. Заголовок `X-Simulate-Delay-Ms` больше `MAX_TEST_DELAY_MS` (не выше 5000) даёт `422 delay_too_large`.

## Известные ограничения v1.2.1

За скоупом, как в п. 2.2 ТЗ:

- Evidence Vault, шаг Review, полноценный OAuth/OIDC, регистрация и восстановление пароля
- MCP-сервер (вместо него HTTP-проекция)
- профессиональная идентификация специалиста, история редакций текста, продление разрешения и ротация токена
- пометки чувствительности (`sensitivity_level`, `confirm_sensitive` в схеме нет)
- TLS, rate limiting, шифрование диска
- фоновое задание истечения срока: срок проверяется при чтении, статус в базе остаётся `active`
- физическое удаление утверждений и юридическая политика хранения
- уведомления, мультиязычный интерфейс, мобильное приложение
- отзыв не возвращает уже прочитанные копии

Интерфейс по п. 3.4 реализован в учебной дорожке A. Перспективная ORTA (дорожка B: My World, семантический зум, реестр контактов, гибридный доступ, профессиональная идентификация и ротация ключа) не входит в эту поставку. Используйте исключительно вымышленные учебные данные.

## Восстановление из резервной копии

Учебный дамп без открытых паролей и токенов: `docs/evidence/sample_seed.dump`. Рядом лежит JSON-снимок `docs/evidence/sample_seed.snap.txt`. Рабочие файлы `backup/` в git не коммитятся.

`backup.sh` и `restore.sh` сами читают `.env.admin` внутри скрипта и не оставляют эти переменные в родительской оболочке. Из неё после скриптов можно запускать FastAPI. Явный `source .env.admin` перед скриптами не нужен; если он нужен, держите его в подоболочке.

```bash
docker compose --env-file .env.admin up -d --wait db
./scripts/backup.sh orta_gateway backup/orta_gateway.dump
./scripts/restore.sh docs/evidence/sample_seed.dump orta_restore
diff docs/evidence/sample_seed.snap.txt backup/snap_restore.txt && echo IDENTICAL
docker compose --env-file .env.admin exec -T db psql -U orta_admin -d orta_restore -Atc \
  "SELECT (SELECT count(*) FROM users), (SELECT count(*) FROM claims), (SELECT count(*) FROM consents), (SELECT count(*) FROM audit_events), (SELECT count(*) FROM pg_trigger WHERE NOT tgisinternal)"
```

Явный экспорт только на время команд, без утечки в оболочку приложения:

```bash
(
  set -a
  source .env.admin
  set +a
  ./scripts/backup.sh orta_gateway backup/orta_gateway.dump
  ./scripts/restore.sh docs/evidence/sample_seed.dump orta_restore
)
```

Повторный `restore.sh` в `orta_restore` допустим: скрипт снимает чужие сессии и создаёт базу заново. Повторный `backup.sh` перезаписывает дамп и `backup/snap_before_dump.txt`.

Ожидаемые счётчики учебного дампа: 2 пользователя, 8 утверждений, 4 разрешения, 8 событий журнала, 6 триггеров. `diff` пустой: совпали данные, определения объектов, sequence и права `orta_app`.

Проверка приложением — в чистой сессии (сессия 2), не в оболочке, где экспортирован `.env.admin`. Порт 8001, не вместо рабочей базы:

```bash
cd orta-context-gateway
source .venv/bin/activate
set -a; source .env; set +a
DATABASE_URL="${TEST_DATABASE_URL%/*}/orta_restore" APP_ENV=test \
  uvicorn app.main:app --host 127.0.0.1 --port 8001 --no-access-log
```

`GET /api/health` на порту 8001 должен вернуть `db: ok`. Пароль для входа — из того `.seed_*_secrets.env`, которым засеивали базу **до** дампа. В учебном дампе репозитория открытых паролей нет: в дампе только bcrypt-хэши и SHA-256 токенов.

Скрипт восстанавливает только в базу из `RESTORE_ALLOWED_DBS` (по умолчанию одна `orta_restore`) и в любом случае отказывается от `orta_gateway`, `orta_test` и `postgres`. `backup.sh` на время снимка и `pg_dump` держит `SHARE`-блокировку таблиц, чтобы между ними не зафиксировалась запись.

**Воскрешение согласий.** Восстановление старой копии возвращает базу в прошлое. Разрешение, отозванное после снимка, в копии снова становится действующим, а журнал теряет более поздние чтения. `orta_restore` — только изолированная проверка, её нельзя подставлять вместо рабочей базы. В production перед таким восстановлением нужна отдельная процедура повторного отзыва.

## Документы

- [docs/FRONTEND_ACCEPTANCE.md](docs/FRONTEND_ACCEPTANCE.md) — сценарии A01–A13, приёмка, контраст, границы проверки и ссылки на CI
- [docs/FRONTEND_STAGE_1.md](docs/FRONTEND_STAGE_1.md) — основы frontend и интеграция
- [Figma — карта учебных экранов](https://www.figma.com/design/LUoGFgXQKCMCYHyLlKPJCu?node-id=29-125) — согласованные макеты и уточнения финальной приёмки

- [docs/DB_SCHEMA.md](docs/DB_SCHEMA.md) — таблицы, ограничения, триггеры, транзакция отзыва и права `orta_app`
- [docs/PERFORMANCE.md](docs/PERFORMANCE.md) — индексы и `EXPLAIN (ANALYZE, BUFFERS)` на 300 208 строках журнала
- [docs/TEST_REPORT.md](docs/TEST_REPORT.md) — восемь обязательных тестов
- [docs/API_CONTRACT.md](docs/API_CONTRACT.md) — примеры запросов и ответов
- [docs/FRONTEND_INTEGRATION.md](docs/FRONTEND_INTEGRATION.md) — ограничения для будущего интерфейса
- [docs/openapi.json](docs/openapi.json) — выгруженная спецификация OpenAPI
- [docs/SPEC_ERRATA.md](docs/SPEC_ERRATA.md) — журнал расхождений ТЗ
- [docs/STAGE_LOG.md](docs/STAGE_LOG.md) — журнал этапов реализации
- [docs/AI_PROMPTS.md](docs/AI_PROMPTS.md) — как сверялась реализация с ТЗ
