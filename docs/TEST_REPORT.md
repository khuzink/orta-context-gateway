# Отчёт по тестам 1–8

Прогон: PostgreSQL 16 в Docker, порт только `127.0.0.1:5432`, база автотестов `orta_test`, `APP_ENV=test`. Команда: `pytest -v -rs tests/`.

Фактический итог, зафиксированный в `docs/evidence/pytest_all.txt`: **84 passed, 0 skipped, 0 failed** (40.36 с). Пропусков и `xfail` в `tests/` нет. Схема включает миграцию `004`. Ожидаемые результаты T1–T8 ниже не переписывались.

Поле *Expected result* взято из ТЗ v1.2.1 и после прогона не переписывалось. Проверки, которым нужен интерфейс п. 3.4, не помечаются как пройденные.

## Сводка

| Тест | Автотесты | Проверки UI |
| --- | --- | --- |
| T1 CRUD и сквозной сценарий | PASS | Ожидает реализации UI |
| T2 Неверные данные API и БД | PASS | Ожидает реализации UI |
| T3 Сохранность после перезапуска | PASS | Ожидает реализации UI |
| T4 Откат при сбое | PASS | — |
| T5 Гонки отзыва, Grant↔Edit, Read↔Revoke | PASS | — |
| T6 Права, fail-closed, CSP, граница срока | PASS | Ожидает реализации UI |
| T7 Миграция v2 | PASS | — |
| T8 Backup/restore | PASS | Ожидает реализации UI |

### T1 — Основной сценарий и CRUD

| Поле | Значение |
| --- | --- |
| Test ID | T1 (`tests/test_01_crud.py::test_claim_crud`, `::test_grant_projection_revoke_flow`) |
| Initial state | Схема v2, свежий seed в `orta_test`, `APP_ENV=test`, фикстуры `test_db`, `fresh_seed`, `app` |
| Expected result | Создание утверждения `201`, `revision = 1`; правка поднимает `revision` до 2; выдача возвращает `consent_token` ровно один раз (43 символа) и не возвращает `token_hash`; устаревшая ревизия → `409 claim_revision_mismatch`; превью не пишет журнал; проекция `status=ok` и только ключи `category`, `claim_id`, `text`; правка раскрытого утверждения → `409 claim_in_active_consent`; отзыв → `200`, повторное чтение `403 permission_revoked` и пустой `records`; журнал `read_denied`, `revoked`, `read_allowed`, `granted`; архивация убирает утверждение из списка `active`. В UI на каждом шаге виден индикатор загрузки, токен показан один раз и не попадает в адрес |
| Actual result | Перечисленные автотесты прошли в общем прогоне 84 passed (40.36 с). Дополнительно проверены `active_consent_count`, `GET /api/claims/{id}/consents` и `GET /api/audit` (`test_claim_consent_navigation`). Индикатор загрузки, окно однократного токена, страница специалиста и скриншоты — **Ожидает реализации UI** |
| Evidence | `docs/evidence/pytest_all.txt` |
| Status | PASS для API и БД. Проверки UI: **Ожидает реализации UI** |
| Fix | — |
| Retest | — |

### T2 — Неверные и граничные данные

| Поле | Значение |
| --- | --- |
| Test ID | T2 (`tests/test_02_validation.py`) |
| Initial state | Схема v2, свежий seed, `APP_ENV=test` |
| Expected result | Невалидные запросы → `422` с полем в `details`, кроме устаревшей ревизии (`409 claim_revision_mismatch`), архивного, чужого и несуществующего UUID (`404 claim_not_found`), правки раскрытого утверждения (`409`), `PATCH` разрешения (`405`), токена в URL (`401`) и неверного пароля (`401` с общим текстом). Ровно 1000 символов → `201`. `PATCH {}` → `422` без изменения строки. Те же `text`/`category` → `200` без роста `revision` и без смены `xmin`. 33 прямых команды в БД завершаются ошибкой с ожидаемым ограничением. XSS-строка сохраняется как текст и в UI показывается буквально |
| Actual result | API-случаи, no-op и 33 команды БД прошли. `PATCH /api/consents/not-a-uuid` → `405` `method_not_allowed`, `GET /api/nope` → `404` `not_found`. Первый прогон двух команд БД упал не из-за допуска строки, а из-за другого имени CHECK (E-18): `status='deleted'` сообщал `claims_archive_consistency_chk`, `event_type='deleted'` — `audit_actor_event_pair_chk`. После сужения этих CHECK повторный прогон зелёный, имена совпали с ТЗ, данные seed не разъехались (10 утверждений = 8 seed + два успешных `201`). Скриншот XSS как текста и скриншот подсветки полей формы — **Ожидает реализации UI** |
| Evidence | `docs/evidence/pytest_all.txt`; запись E-18 в `docs/SPEC_ERRATA.md` |
| Status | PASS для API и БД. Проверки UI: **Ожидает реализации UI** |
| Fix | E-18: archive-consistency и actor/event pair больше не дублируют отказ CHECK типа. Ожидаемый результат теста не переписывался |
| Retest | Полный `pytest -v -rs tests/`: 84 passed, 0 skipped, 0 failed (40.36 с) |

### T3 — Сохранность после перезапуска

| Поле | Значение |
| --- | --- |
| Test ID | T3 (`tests/test_03_restart.py::test_data_survives_app_restart`, `::test_data_survives_db_restart`) |
| Initial state | Схема v2, данные после тестов 1–2 не пересеивались. Перезапускается отдельный процесс `app_restartable`, сессионный `app` не гасится. Флаг fault injection сохраняется |
| Expected result | Списки утверждений, разрешений и журнала до и после перезапуска процесса совпадают. `GET /api/health` показывает `fault_injection: true`. Проекция по seed-токену отвечает `200`. После `docker compose restart db` следующее успешное чтение видит данные. В UI после повторного входа записи видны |
| Actual result | JSON до и после перезапуска uvicorn совпал, `fault_injection` остался `true`, проекция вернула `200`. После перезапуска контейнера базы оба процесса снова ответили `200` на `/api/health`, список утверждений не пуст. Повторный вход в UI — **Ожидает реализации UI** |
| Evidence | `docs/evidence/pytest_all.txt` |
| Status | PASS для процесса и базы. Проверка UI: **Ожидает реализации UI** |
| Fix | — |
| Retest | — |

### T4 — Откат транзакции при контролируемом сбое

| Поле | Значение |
| --- | --- |
| Test ID | T4 (`tests/test_04_rollback.py::test_rollback_on_fault`, `::test_fault_ignored_when_disabled`, `::test_prod_refuses_fault_injection`) |
| Initial state | Схема v2, `APP_ENV=test`, `ENABLE_TEST_FAULT_INJECTION=true` на сессионном приложении (`fault_injection: true`). Отдельный процесс с флагом `false` для шага «заголовок игнорируется» |
| Expected result | Сбой между `UPDATE` и `INSERT` → `500 simulated_failure`; в базе статус остаётся `active`, `revoked_at` и `revoke_reason` пустые, события `revoked` нет. Чтение проекции после сбоя — `200`. Повтор без сбоя — `200`. Журнал ровно `granted`, `read_allowed`, `revoked`; в `details` нет текста причины. При выключенном флаге заголовок игнорируется и отзыв проходит. `APP_ENV=prod` вместе с флагом не даёт процессу стартовать. `X-Simulate-Delay-Ms: 6000` → `422 delay_too_large` |
| Actual result | Все три теста прошли. В логе процесса есть строка `revoke rolled back` и нет текста причины `fault test`. Причина после успешного отзыва лежит только в `consents.revoke_reason` |
| Evidence | `docs/evidence/pytest_all.txt` |
| Status | PASS |
| Fix | — |
| Retest | — |

### T5 — Повтор, два параллельных отзыва, Grant↔Edit и Read↔Revoke

| Поле | Значение |
| --- | --- |
| Test ID | T5 (`tests/test_05_concurrency.py`) |
| Initial state | Схема v2, `APP_ENV=test`, пул приложения не меньше 4 соединений. Порядок задаёт `LockGate` и `pg_blocking_pids`, без `sleep` как способа синхронизации |
| Expected result | Повторный отзыв: `200`, затем `409`. Два параллельных: один `200`, один `409 already_revoked`, в журнале одна `revoked`, `revoke_reason` равен причине победителя. `grant_first`: выдача `201`, правка `409 claim_in_active_consent`, в проекции исходный текст. `edit_first`: правка `200` и `revision = 2`, выдача со старой ревизией `409 claim_revision_mismatch` без токена и без нового текста. Любой порядок даёт только пару `(201, 409)` или `(409, 200)`. `read_first`: чтение `200`, затем отзыв, журнал `granted`, `read_allowed`, `revoked`. `revoke_first`: чтение `403 permission_revoked` и журнал `granted`, `revoked`, `read_denied`. После отзыва нет `read_allowed` с большим `id` |
| Actual result | `test_revoke_repeat`, `test_revoke_two_parallel`, оба порядка `test_grant_vs_edit`, `test_grant_vs_edit_any_order`, оба порядка `test_read_vs_revoke_ordered` и 10 прогонов `test_read_vs_revoke_any_order` прошли |
| Evidence | `docs/evidence/pytest_all.txt`; синхронизация в `tests/helpers.py` |
| Status | PASS |
| Fix | — |
| Retest | — |

### T6 — Права доступа

| Поле | Значение |
| --- | --- |
| Test ID | T6 (`tests/test_06_access.py`, в том числе `test_fail_closed_not_granted`) |
| Initial state | Свежий seed. Пользователь Б не меняет seed-утверждения А. Для архивации создаётся отдельное утверждение |
| Expected result | Восемь попыток Б против данных А → `404`, списки Б не содержат объектов А, разрешение А остаётся `active`. Неверный, подделанный, `alg=none` и чужой JWT, токен согласия вместо JWT, JWT вместо токена согласия, отсутствие заголовка и токен в URL → `401`. `PATCH` разрешения → `405`. Действующий токен: только утверждения 1–3 и ключи `category`, `claim_id`, `text`. Отозванный и истёкший → `403` с пустым `records`. Неизвестный токен → `401` без записи в журнале. Число событий выросло на 3, токена в `details` нет. Архивация убирает утверждение из проекции. 11 команд под `orta_app` → `42501`, `rolsuper = false`, `pg_default_acl` пуст. Разрешение без `granted` → `403 permission_not_granted`. Запрос, вставший в очередь до `expires_at` и получивший блокировку после, → `403 permission_expired`, не `200` с пустым составом. На `/`, `/recipient.html`, `/api/health` и `401` от `/api/claims` есть заданный CSP |
| Actual result | Все перечисленные автотесты, включая `test_projection_expiry_boundary` и `test_app_role_least_privilege`, прошли. Доказательство прикладного fail-closed — `test_fail_closed_not_granted`: подключение `orta_admin` вставляет разрешение прямым SQL без события `granted`, проекция отвечает `403 permission_not_granted` и `records: []`, в журнале одна строка `read_denied` с `reason: "not_granted"`. Поиск `localStorage` / `sessionStorage` / `document.cookie` по текущим заглушкам в `static/` пуст; это не приёмка экранов. Скриншот страницы специалиста с отказом — **Ожидает реализации UI** |
| Evidence | `docs/evidence/pytest_all.txt` |
| Status | PASS для API, роли и заголовков. Проверки UI: **Ожидает реализации UI** |
| Fix | — |
| Retest | — |

### T7 — Миграция со старыми данными

| Поле | Значение |
| --- | --- |
| Test ID | T7 (`tests/test_07_migration.py::test_migration_preserves_v1_rows`) |
| Initial state | Отдельная база `orta_migr`, только миграция `001`, seed со своим файлом секретов. Рабочая база и `.seed_test_secrets.env` не используются |
| Expected result | До `002` колонки `revoke_reason` нет. Снимок v1 до и после миграции совпадает. `with_reason = 0`. В `schema_migrations` версии `001` и `002`. Вставка действующего разрешения с непустым `revoke_reason` → `23514 consents_revoke_reason_status_chk`. Повторный запуск миграции ничего не применяет. Приложение читает 5 активных утверждений А, проекция по старому токену работает, отзыв сохраняет причину только в `consents.revoke_reason`, а в журнале — `has_reason` и `via` |
| Actual result | Тест прошёл. Отдельная проверка на `orta_evidence_migr` (8 утверждений до появления колонки) дала пустой diff; файл `docs/evidence/migration_v2_diff.txt` содержит `IDENTICAL`. `with_reason = 0` |
| Evidence | `docs/evidence/pytest_all.txt`, `docs/evidence/migration_v2_diff.txt`, `db/migrations/002_add_revoke_reason.sql` |
| Status | PASS |
| Fix | — |
| Retest | — |

### T8 — Восстановление резервной копии

| Поле | Значение |
| --- | --- |
| Test ID | T8 (`tests/test_08_backup.py::test_backup_and_restore`) |
| Initial state | `orta_test` на схеме v2 после предыдущих тестов. Тест сам создаёт разрешение и отзывает его с причиной, затем снимает снимок v2 строго до `pg_dump`. Восстановление идёт в отдельную базу |
| Expected result | Дамп ненулевой. `diff` снимка до дампа и снимка восстановленной базы пуст по всем 16 ключам, включая `password_hash`, `revoke_reason`, `schema_migrations`, sequence, определения объектов и права `orta_app`. Запись «Создано после бэкапа» в копии отсутствует и есть в исходной базе. Прямой `UPDATE audit_events` в копии отклоняется триггером. Приложение на восстановленной базе входит под пользователем А, число утверждений совпадает со снимком, проекция по seed-токену отвечает `200`. Скриншот UI на восстановленной базе — отдельно |
| Actual result | Тест прошёл: снимки совпали, четыре строки `privileges:orta_app` на месте, триггер append-only сработал, приложение на восстановленной базе ответило `200` и на список, и на проекцию. Учебный дамп seed без прогона тестов сверен отдельно: `docs/evidence/restore_diff.txt` содержит `IDENTICAL`. Скриншот UI — **Ожидает реализации UI** |
| Evidence | `docs/evidence/pytest_all.txt`, `docs/evidence/sample_seed.dump`, `docs/evidence/sample_seed.snap.txt`, `docs/evidence/restore_diff.txt` |
| Status | PASS для базы и API на копии. Проверка UI: **Ожидает реализации UI** |
| Fix | E-19: `restore.sh` снимает чужие сессии перед `DROP DATABASE`, иначе повторный прогон не мог удалить базу. По ревью цель восстановления ещё и должна входить в `RESTORE_ALLOWED_DBS` |
| Retest | Полный `pytest -v -rs tests/`: 84 passed, 0 skipped, 0 failed (40.36 с) |

## Дополнение после ревью PR #1

### R-01 — авторизация проекции не должна устаревать за время ожидания блокировки

| Поле | Значение |
| --- | --- |
| Test ID | `tests/test_06_access.py::test_projection_auth_is_not_stale_after_claim_lock_wait` |
| Initial state | Новое утверждение и разрешение со сроком около 6 секунд. Админское соединение держит `FOR UPDATE` утверждения до истечения срока и записывает текст `Edited after expiry` |
| Expected result | После ожидания блокировки решение о сроке принимается заново. Проекция не отдаёт текст, изменённый уже после `expires_at`: `403 permission_expired`, `records: []` |
| Actual result | RED до правки: `200`, `status=ok`, в `records` текст `Edited after expiry` (CTE успел записать `active_now=true` до `FOR SHARE` утверждения). GREEN после правки: `403 permission_expired`, пустой `records`, этого текста в ответе нет. Grant↔Edit, Read↔Revoke, граница срока и Grant↔Archive в том же прогоне прошли |
| Evidence | `docs/evidence/pytest_all.txt`; описание порядка блокировок в `docs/STAGE_LOG.md` |
| Status | PASS |
| Fix | `app/services/projection.py`: сначала `FOR SHARE` согласия, затем `FOR SHARE` утверждений по `id`, затем проверка `granted`, `status` и `expires_at > clock_timestamp()` |
| Retest | 84 passed, 0 skipped, 0 failed (40.36 с) |

### R-02 — процесс API без секретов администратора

| Поле | Значение |
| --- | --- |
| Test ID | `tests/test_06_access.py::test_backend_starts_without_admin_secrets` |
| Initial state | Окружение процесса без `ADMIN_DATABASE_URL`, `POSTGRES_PASSWORD` и без чтения `.env` (`ORTA_DISABLE_DOTENV=1`). `DATABASE_URL` указывает на `orta_app` |
| Expected result | Процесс стартует, `GET /api/health` возвращает `db: ok` |
| Actual result | Тест прошёл |
| Evidence | `docs/evidence/pytest_all.txt` |
| Status | PASS |
| Fix | — |
| Retest | — |

### R-04 — что считается активным раскрытием

| Поле | Значение |
| --- | --- |
| Test ID | `tests/test_01_crud.py::test_active_disclosure_ignores_archive_and_ungranted` |
| Initial state | Новое утверждение. Прямой SQL создаёт разрешение без `granted`. Затем API выдаёт другое разрешение и архивирует утверждение |
| Expected result | Без `granted` счётчик `active_consent_count` равен 0, история в `GET /api/claims/{id}/consents` сохраняется с `granted: false` и `recipient_role`. После архивации счётчик снова 0, выданное разрешение в истории остаётся |
| Actual result | Тест прошёл |
| Evidence | `docs/evidence/pytest_all.txt` |
| Status | PASS |
| Fix | — |
| Retest | — |

### R-05 — состав `details` по типу события

| Поле | Значение |
| --- | --- |
| Test ID | `tests/test_02_validation.py::test_audit_details_shape_by_event_type` |
| Initial state | Схема с миграцией `003` |
| Expected result | Для каждого `event_type` вставка без обязательного ключа и вставка с ключом другого события дают `23514` и имя соответствующего CHECK |
| Actual result | Негативные вставки прошли ожидание, включая `granted` с `claim_count` 0 и JSON `null`, `read_allowed` с JSON `null`, `read_denied` с `reason: null`, `revoked` с `via: null` и с `has_reason: null`. Это миграция `004`: сравнение с SQL NULL больше не проходит `CHECK`. Повторный `revoked` с допустимым `details` по-прежнему даёт `23505 uq_audit_single_revoke` (E-22). Недопустимые `reason` и `claim_count` вне диапазона сообщает уже ограничение типа события, а не `audit_details_values_chk` |
| Evidence | `docs/evidence/pytest_all.txt`, `db/migrations/003_audit_details_by_event.sql` |
| Status | PASS |
| Fix | — |
| Retest | — |
