# Журнал этапов

Реализация фаз 1–2 ТЗ v1.2.1: база, FastAPI, тесты 1–8 и документация. Интерфейс по п. 3.4 не делался.

Итоговый прогон, который лёг в `docs/evidence/pytest_all.txt`: **72 passed, 0 skipped, 0 failed**, около 31 с, PostgreSQL 16, база `orta_test`.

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

Проверка: `pytest -v -rs tests/` → 72 passed, 0 skipped. В том числе оба порядка Grant↔Edit и Read↔Revoke, граница `expires_at`, роль `orta_app` (`42501`), миграция v1→v2 с пустым diff снимка v1, backup/restore с побайтовым совпадением 16 ключей снимка v2.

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
