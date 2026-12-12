# Журнал этапов

Реализация фаз 1–2 ТЗ v1.2.1: база, FastAPI, тесты 1–8 и документация. Интерфейс по п. 3.4 не делался.

Итоговый прогон, который лёг в `docs/evidence/pytest_all.txt`: **84 passed, 0 skipped, 0 failed** (40.36 с), PostgreSQL 16, база `orta_test`.

## Этап 1. Каркас, Docker, схема, роли, миграции, снимки, seed

Сделано:

- `docker-compose.yml`: PostgreSQL 16 только на `127.0.0.1:5432`
- `db/init/000_roles.sh`: роли `orta_admin` / `orta_app`, базы `orta_gateway` и `orta_test`
- `001_init.sql` и `002_add_revoke_reason.sql`, раннер `scripts/migrate.py` с `--to`
- JSON-снимки `snapshot_v1.sql` и `snapshot_v2.sql` (16 ключей)
- `app/seed.py`: вымышленные данные, случайные пароли и токены, `--reset` только для dev/test, локального хоста и разрешённого имени базы

Проверка: миграции применились, seed создал 2 пользователей, 8 утверждений, 4 разрешения и 8 событий журнала. У отозванного разрешения на схеме v2 `revoke_reason` заполнен, у получателя в журнале `actor_id` пустой.

Дефект: вставка события журнала из seed падала с `IndeterminateDatatype` на параметре внутри `jsonb_build_object`. Параметрам заданы явные типы (`::int`, `::text`, `::uuid`, `::interval`).

Открытый вопрос: нет. Граница 90 дней остаётся только в API, как в ТЗ.

## Этап 2. FastAPI, чтение для будущего интерфейса, OpenAPI

Сделано:

- маршруты п. 7.2, JWT владельца, проекция по `Authorization: Bearer`, единый объект `error`
- выдача с `{id, revision}` и `FOR SHARE`, no-op `PATCH` утверждения, отзыв одной транзакцией, fail-closed проекция одним SQL
- заголовок `Content-Security-Policy` заданного значения на каждом ответе
- дополнительно, как просило задание: `active_consent_count` и `active_consents` в ответах утверждений, `GET /api/claims/{id}/consents`, `GET /api/audit`
- `docs/openapi.json`
- `static/index.html` и `static/recipient.html` — технические заглушки, не экраны из п. 3.4

Проверка: smoke-запросы логина, списка утверждений, проекции действующего, отозванного и истёкшего токена, превью и `405` на `PATCH` разрешения.

Дефекты:

- `BaseHTTPMiddleware` проглатывал обработчики исключений, и отказ проекции превращался в `500`. Заменён на middleware, который только дописывает заголовки.
- Нетипизированный текст в `jsonb_build_object('reason', %s)` давал `IndeterminateDatatype` на `read_denied`. Добавлен `::text`.

Открытый вопрос: визуальная навигация и формулировки экранов не выбирались. Поля API для связи утверждение ↔ разрешение описаны в `docs/FRONTEND_INTEGRATION.md`.

## Этап 3. Тесты 1–8, backup/restore, нагрузка

Сделано:

- `tests/conftest.py`, `tests/helpers.py` (`LockGate`, `wait_new_blocked`, `gated_race`, `ordered_race`)
- `tests/test_01_crud.py` … `tests/test_08_backup.py`
- `scripts/backup.sh`, `scripts/restore.sh`
- `db/perf/generate_load.sql`, `db/perf/explain_audit_feed.sql`, планы в `docs/evidence/`

Проверка: `pytest -v -rs tests/` → 84 passed, 0 skipped, 0 failed (40.36 с). В том числе оба порядка Grant↔Edit и Read↔Revoke, граница `expires_at`, роль `orta_app` (`42501`), миграция v1→v2 с пустым diff снимка v1, backup/restore с побайтовым совпадением 16 ключей снимка v2.

Дефекты:

- Два CHECK отвергали одну и ту же неверную строку, и PostgreSQL сообщал не то имя, которого ждёт тест 2. Ограничения сужены, чтобы имя из ТЗ сохранилось. Запись E-18.
- `DROP DATABASE` в восстановлении падал при живой сессии. В `restore.sh` добавлен `pg_terminate_backend`. Запись E-19.
- Фикстура `base_url` в тексте ТЗ несовместима по scope с `api_a`. В коде она session-scoped. Запись E-16.

Открытый вопрос: нет по автотестам. Проверки, которым нужен настоящий интерфейс, остаются открытыми до макетов.

## Этап 4. Документация и учебный дамп

Сделано:

- `README.md`, `docs/DB_SCHEMA.md`, `docs/PERFORMANCE.md`, `docs/TEST_REPORT.md`, `docs/API_CONTRACT.md`, `docs/FRONTEND_INTEGRATION.md`, `docs/AI_PROMPTS.md`, `docs/SPEC_ERRATA.md`, этот журнал
- `docs/evidence/sample_seed.dump` и `sample_seed.snap.txt` сняты с `orta_test` сразу после seed, до прогона тестов
- `explain_before.txt`, `explain_after.txt`, `migration_v2_diff.txt`, `restore_diff.txt`, замаскированный `pytest_all.txt`

Проверка: `grep` по шаблону из п. 8.1 по `docs/evidence/` ничего не находит. `diff` учебного снимка и восстановленной базы пустой (`IDENTICAL`). `diff` снимка v1 до и после миграции 002 на заполненной базе тоже пустой; у старых строк `revoke_reason` остался `NULL` (`with_reason = 0`).

Дефекты на этом этапе не требовали правки кода.

Открытый вопрос: экраны, тексты ошибок интерфейса, окно однократного токена и скриншоты для отчёта — после макетов.

## Ревью PR #1, правки R-01–R-05

### R-01. Авторизация проекции после блокировок

RED на PostgreSQL 16, до правки `projection.py`: тест держал `FOR UPDATE` утверждения, проекция успевала посчитать `active_now = true`, ждала блокировку, срок проходил, текст менялся на `Edited after expiry`. Ответ был `200` с этим текстом.

GREEN после правки: тот же тест получает `403 permission_expired` и `records: []`. Порядок: `FOR SHARE` согласия, затем `FOR SHARE` утверждений по `id`, затем один запрос с `clock_timestamp()`, `EXISTS granted` и составом. Повторно прошли Grant↔Edit, Read↔Revoke, граница `expires_at` и новые Grant↔Archive. Дедлока нет.

### R-02. Runtime без admin URL

`app/config.py` больше не читает `ADMIN_DATABASE_URL`. Миграции, seed и backup по-прежнему требуют его сами. `ORTA_DISABLE_DOTENV=1` не подхватывает `.env`. Тест `test_backend_starts_without_admin_secrets` поднимает uvicorn без admin-переменных и получает `{"db":"ok"}`.

### R-03. OpenAPI

В схеме есть `ErrorResponse`, `ProjectionOk` / `ProjectionDenied`, коды `401`/`403`/`404`/`405`/`409`/`422`/`500` на соответствующих маршрутах и схема `ConsentToken` отдельно от `OwnerJWT`. `docs/openapi.json` совпадает с `app.openapi()`.

### R-04. Активное раскрытие

`active_consents` и `active_consent_count` считают только активное утверждение, действующее неистёкшее разрешение и событие `granted`. Архив и недовыданное разрешение в счётчик не входят. `GET /api/claims/{id}/consents` оставляет историю и поле `granted`. В сводке есть `recipient_role`.

### R-05. CHECK по типу события

Миграция `003_audit_details_by_event.sql` добавляет отдельный `CHECK` на `audit_events.details` для каждого `event_type`: у `granted` и `read_allowed` обязателен только `claim_count`; у `read_denied` только `reason`; у `revoked` обязательны `has_reason` и `via`. Без этого вторая вставка `revoked` с пустым `{}` не доходила бы до уникального индекса: её отвергает `audit_details_revoked_chk` раньше `uq_audit_single_revoke`. Это **E-22** в `docs/SPEC_ERRATA.md`. Негативные вставки покрыты `test_audit_details_shape_by_event_type`. Автотест шага 23 передаёт допустимый `details`, чтобы снова увидеть `23505`.

### Дополнительно

- CSP для `/docs` и `/redoc` разрешает CDN Swagger; на `/api` и `/static` политика прежняя.
- `restore.sh` принимает только имена из `RESTORE_ALLOWED_DBS` (по умолчанию `orta_restore`) и по-прежнему запрещает `orta_gateway`, `orta_test`, `postgres`.
- `backup.sh` держит `SHARE` на таблицах на время JSON-снимка и `pg_dump`.
- Тест 7 ходит в базу через `psycopg`, без `psql` на хосте.
- Статика для будущего интерфейса: `GET /static/app.js` и `GET /static/app.css`. Самих экранов нет.
- Оба порядка Grant↔Archive.
- Полный текст ТЗ: `docs/ORTA_Context_Gateway_TZ_v1.2.1.md`.
- CI: `.github/workflows/ci.yml`.
- В текстах API токен — однократный показ, не одноразовое использование.

Итог после этих правок, уже вместе с укреплением контракта ошибок: **84 passed, 0 skipped, 0 failed** (40.36 с, `docs/evidence/pytest_all.txt`).

## Дожим R-02 и R-05

### R-02. Runtime без admin-секретов по умолчанию

`.env` содержит только настройки `orta_app` и JWT. `.env.admin` — пароль администратора, `ADMIN_DATABASE_URL` и переменные Docker. `init_env.sh` создаёт оба файла и умеет разрезать старый общий `.env`. FastAPI читает только `.env` и завершается, если в процессе есть admin-переменные. `run_app_test.sh` и процессы uvicorn в тестах эти переменные снимают. Docker запускается как `docker compose --env-file .env.admin`.

### R-05. Миграция 004

`001`–`003` не менялись. `004_tighten_audit_details_checks.sql` пересоздаёт четыре CHECK из `003`. Причина — трёхзначная логика SQL: `jsonb_typeof(NULL)` и `NULL IN (...)` дают `UNKNOWN`, а `CHECK` пропускает `UNKNOWN`, поэтому JSON `null` и отсутствующий ключ в `003` считались успехом. Это **E-23** в `docs/SPEC_ERRATA.md`. `004` требует `IS NOT DISTINCT FROM` и `COALESCE(..., false)`, чтобы те же значения были `FALSE`. `granted.claim_count` — целое `1..20`. `read_allowed.claim_count` — целое `0..20` и не JSON `null`. `read_denied.reason` — строка из белого списка. `revoked.has_reason` — boolean, `revoked.via` — строка `api`. Учебный дамп снят заново уже с этой схемой.

## Контракт ошибок, заголовки и документация

Файлы миграций `001`–`004` не менялись. Интерфейс по п. 3.4 не добавлялся. Защита R-02 (процесс API без секретов администратора) не ослаблялась.

- Необработанный `500` несёт тот же словарь заголовков, что и `SecurityHeadersMiddleware`: `Content-Security-Policy`, `X-Content-Type-Options: nosniff`, `Cache-Control: no-store`, `Referrer-Policy: no-referrer`. `ServerErrorMiddleware` стоит снаружи, поэтому заголовки записаны и на сам `JSONResponse`.
- `HTTPException` отдаёт `{"error":{"code","message","details":{}}}`. `404` — `not_found`, `405` — `method_not_allowed`, прочие статусы сохраняются. `PATCH /api/consents/{id}` принимает любую строку, поэтому `not-a-uuid` — это `405`, а не `422`.
- При `APP_ENV=prod` у `FastAPI` выключены `docs_url`, `redoc_url` и `openapi_url`. `scripts/export_openapi.py` по-прежнему пишет схему вызовом `app.openapi()`, без HTTP.
- `jwt.decode` требует утверждения `exp` и `sub`. Подписанный токен без `exp` — `401`.
- `test_fail_closed_not_granted` явно проверяет вставку от `orta_admin` без `granted`, ответ `403 permission_not_granted`, пустой `records` и `read_denied` с `reason: "not_granted"`. Это прикладной fail-closed, он описан в тесте 6 отчёта.
- `003` и `004` описаны в `docs/DB_SCHEMA.md`, здесь и в разделе миграций `README.md`, со ссылками на **E-22** и **E-23**.

Итог этого прогона: **84 passed, 0 skipped, 0 failed** (40.36 с), `docs/evidence/pytest_all.txt`.
