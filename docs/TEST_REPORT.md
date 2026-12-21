# Отчёт по тестам 1–8 — Educational Edition

Актуализация документации: 19.12.2026. Проверенная версия приложения: [`5d5c554`](https://github.com/khuzink/orta-context-gateway/tree/5d5c554339be872f96a6d72caeca1c995ea77140). Изменения отчёта не изменяют код, исходные тесты или замороженное ТЗ.

[Ручная проверка на Mac от 19.12.2026](MANUAL_ACCEPTANCE_2026-12-19.md) на `137dcdc` дополняет результаты CI. [Чек-лист защиты](DEFENSE_CHECKLIST_2026-12-19.md).

Прогон: PostgreSQL 16 в Docker, порт только `127.0.0.1:5432`, база автотестов `orta_test`, `APP_ENV=test`. Команда: `pytest -v -rs tests/`.

Фактический итог, зафиксированный в `docs/evidence/pytest_all.txt`: **84 passed, 0 skipped, 0 failed** (40.36 с). Пропусков и `xfail` в `tests/` нет. Схема включает миграцию `004`. Ожидаемые результаты T1–T8 ниже не переписывались.

Поле *Expected result* сохранено из исходного отчёта и ТЗ v1.2.1: ожидания не подгоняются под факт. В исторических карточках «схема v2» означает схему с полем `revoke_reason`; проверенный итоговый срез содержит также миграции 003–004. Для T7 отдельно уточнён фактический список применённых версий.

Повторная сверка итоговой версии: [backend 84 теста](https://github.com/khuzink/orta-context-gateway/actions/runs/49855894369), [frontend smoke (mock HTTP)](https://github.com/khuzink/orta-context-gateway/actions/runs/49855894046), [live PostgreSQL + FastAPI + Chromium](https://github.com/khuzink/orta-context-gateway/actions/runs/49855894066) — все три CI-запуска завершились success на `5d5c554`. Live охватывает Day/Mobile и Night/Desktop; см. [приёмку frontend](FRONTEND_ACCEPTANCE.md). Это не новый локальный прогон 18.12.

**Воспроизводимость.** Запуск и подготовка изолированной `orta_test` — по [README](../README.md). Шаги каждого теста ниже описывают реальные исполняемые действия в указанных файлах. Полный прогон: `pytest -v -rs tests/`; отдельный тест-файл можно запускать по указанной команде. Автотесты могут пересоздавать тестовые данные: не запускать их одновременно с ручным показом на той же базе. Не публиковать seed-секреты, JWT и открытые токены. Для браузерных проверок использовать отдельные CI-скрипты либо их команды из README.

## Сводка

| Тест | Автотесты | Проверки UI |
| --- | --- | --- |
| T1 CRUD и сквозной сценарий | PASS | PASS — live CRUD, выдача, чтение, отзыв, аудит; smoke неизвестный итог выдачи. На Mac форма сохранила ввод при остановке Uvicorn. Индикацию загрузки на каждом шаге отдельно не проверяли. |
| T2 Неверные данные API и БД | PASS | PASS в проверенном объёме — XSS как текст (smoke), неверный вход, изменение состава, лимит (live); отдельный скриншот подсветки всех полей не получен |
| T3 Сохранность после перезапуска | PASS | После перезапуска Uvicorn цель в редакции 2 видна в списке и в SQL. Отдельный повторный вход после перезапуска БД не проверяли вручную. |
| T4 Откат при сбое | PASS | — |
| T5 Гонки отзыва, Grant↔Edit, Read↔Revoke | PASS | — |
| T6 Права, fail-closed, CSP, граница срока | PASS | PASS — live отказ при неверном/истёкшем/отозванном токене, изоляция A/B, очистка сессии и отсутствие токена в URL/storage |
| T7 Миграция v2 | PASS | — |
| T8 Backup/restore | PASS | Локальная копия совпала по снимкам. На экране истории видны нужные события, порт Safari скрыт. |

### T1 — Основной сценарий и CRUD

| Поле | Значение |
| --- | --- |
| Test ID | T1 (`tests/test_01_crud.py::test_claim_crud`, `::test_grant_projection_revoke_flow`) |
| Initial state | Схема v2, свежий seed в `orta_test`, `APP_ENV=test`, фикстуры `test_db`, `fresh_seed`, `app` |
| Шаги или запрос | 1. `POST /api/claims` с вымышленным текстом и категорией `goal`; `GET /api/claims?status=active` и `GET /api/claims/{id}`. 2. `PATCH /api/claims/{id}` с новым текстом, проверить revision; `POST /api/claims/{id}/archive`, сравнить active/archived и `SELECT status, archived_at FROM claims WHERE id = %s`. 3. Создать и изменить другое утверждение; `POST /api/consents` с актуальными `{id, revision}`, затем с устаревшей revision; проверить карточку без токена и `projection-preview` без событий. 4. `GET /api/projection` с Bearer токеном согласия; повторить правку раскрытого утверждения, `POST /api/consents/{id}/revoke`, повторить чтение, сверить audit и архив в БД. 5. Выполнить `pytest -v -rs tests/test_01_crud.py`; отдельно живой браузер: создать/найти/изменить/архивировать, выдать доступ, завершить просмотр и повторно использовать тот же токен до отзыва, проверить отказ и журнал. Скрипт `scripts/frontend_live.py`. |
| Expected result | Создание утверждения `201`, `revision = 1`; правка поднимает `revision` до 2; выдача возвращает `consent_token` ровно один раз (43 символа) и не возвращает `token_hash`; устаревшая ревизия → `409 claim_revision_mismatch`; превью не пишет журнал; проекция `status=ok` и только ключи `category`, `claim_id`, `text`; правка раскрытого утверждения → `409 claim_in_active_consent`; отзыв → `200`, повторное чтение `403 permission_revoked` и пустой `records`; журнал `read_denied`, `revoked`, `read_allowed`, `granted`; архивация убирает утверждение из списка `active`. В UI на каждом шаге виден индикатор загрузки, токен показан один раз и не попадает в адрес |
| Actual result | Перечисленные автотесты прошли в общем прогоне 84 passed (40.36 с). Дополнительно проверены `active_consent_count`, `GET /api/claims/{id}/consents` и `GET /api/audit` (`test_claim_consent_navigation`). Итоговый live Chromium (две темы) подтвердил CRUD, окно однократного показа токена (скриншот с маской), проекцию, блокировку правки, архив, отзыв, события, потерянный и повторно использованный действующий токен. Smoke подтвердил ошибку неопределённого результата выдачи, отсутствие автоматического повтора POST и возврат к форме. На Mac при остановленном Uvicorn форма показала неопределённый результат и сохранила поля. После проверки списка и ручного повтора в архиве одна запись. Сетевые попытки в этом прогоне не считали. |
| Evidence | `docs/evidence/pytest_all.txt`; [live CI](https://github.com/khuzink/orta-context-gateway/actions/runs/49855894066), [smoke CI](https://github.com/khuzink/orta-context-gateway/actions/runs/49855894046); [FRONTEND_ACCEPTANCE](FRONTEND_ACCEPTANCE.md) |
| Status | PASS в описанном объёме API, БД, UI и локальной проверки отказа. Отдельная проверка индикаторов всех шагов остаётся открытой. |
| Fix | — |
| Retest | — |

### T2 — Неверные и граничные данные

| Поле | Значение |
| --- | --- |
| Test ID | T2 (`tests/test_02_validation.py`) |
| Initial state | Схема v2, свежий seed, `APP_ENV=test` |
| Шаги или запрос | 1. `POST /api/claims` с пустым текстом, пробелами, неизвестной категорией, 1000 и 1001 символом, лишним полем и синтетическим XSS-текстом; считать сохранённый текст. 2. `POST /api/consents` с просроченным/слишком далёким сроком, недопустимой ролью, пустым/повторным составом, чужим/архивным/несуществующим id и старой/неверной revision. 3. `PATCH /api/claims/{id}` пустым телом и теми же значениями; сравнить `xmin`, `revision`, `updated_at`; проверить запрет правки раскрытого утверждения, `PATCH` разрешения, неизвестный маршрут, токен в URL и неверный вход. 4. Выполнить параметризованную матрицу 33 некорректных прямых SQL-команд в `test_db_rejects_invalid`, проверить SQLSTATE и конкретное ограничение, сверить число seed-строк и типы `audit_events.details`. 5. `pytest -v -rs tests/test_02_validation.py`; браузер smoke: строка с HTML видна буквально, элемент img не создан; live: неверный вход, устаревший/архивный состав и лимит 20. |
| Expected result | Невалидные запросы → `422` с полем в `details`, кроме устаревшей ревизии (`409 claim_revision_mismatch`), архивного, чужого и несуществующего UUID (`404 claim_not_found`), правки раскрытого утверждения (`409`), `PATCH` разрешения (`405`), токена в URL (`401`) и неверного пароля (`401` с общим текстом). Ровно 1000 символов → `201`. `PATCH {}` → `422` без изменения строки. Те же `text`/`category` → `200` без роста `revision` и без смены `xmin`. 33 прямых команды в БД завершаются ошибкой с ожидаемым ограничением. XSS-строка сохраняется как текст и в UI показывается буквально |
| Actual result | API-случаи, no-op и 33 команды БД прошли. `PATCH /api/consents/not-a-uuid` → `405` `method_not_allowed`, `GET /api/nope` → `404` `not_found`. Первый прогон двух команд БД упал не из-за допуска строки, а из-за другого имени CHECK (E-18): `status='deleted'` сообщал `claims_archive_consistency_chk`, `event_type='deleted'` — `audit_actor_event_pair_chk`. После сужения этих CHECK повторный прогон зелёный, имена совпали с ТЗ, данные seed не разъехались (10 утверждений = 8 seed + два успешных `201`). В итоговом smoke проверена видимость XSS буквально и отсутствие img-элемента; в live — неверный вход с общим сообщением, лимит 20 и возврат к актуальному составу при конфликте revision или архивировании. Отдельный скриншот подсветки всех полей/всей матрицы валидации не заявляется |
| Evidence | `docs/evidence/pytest_all.txt`; запись E-18 в `docs/SPEC_ERRATA.md`; [smoke CI](https://github.com/khuzink/orta-context-gateway/actions/runs/49855894046), [live CI](https://github.com/khuzink/orta-context-gateway/actions/runs/49855894066) |
| Status | PASS API и БД; PASS проверенных UI-сценариев. Не заявляется визуальная проверка каждого невалидного поля |
| Fix | E-18: archive-consistency и actor/event pair больше не дублируют отказ CHECK типа. Ожидаемый результат теста не переписывался |
| Retest | Полный `pytest -v -rs tests/`: 84 passed, 0 skipped, 0 failed (40.36 с) |

### T3 — Сохранность после перезапуска

| Поле | Значение |
| --- | --- |
| Test ID | T3 (`tests/test_03_restart.py::test_data_survives_app_restart`, `::test_data_survives_db_restart`) |
| Initial state | Схема v2, данные после тестов 1–2 не пересеивались. Перезапускается отдельный процесс `app_restartable`, сессионный `app` не гасится. Флаг fault injection сохраняется |
| Шаги или запрос | 1. В `app_restartable` авторизовать А, снять JSON списков `GET /api/claims?status=all`, `/api/consents` и `/api/consents/{id}/audit`. 2. Вызвать `app_restartable.restart()`, проверить health, сравнить сериализованные списки до/после и прочитать проекцию seed-токеном. 3. `docker compose restart db`; дождаться health обоих процессов, снова войти и получить не менее 5 утверждений. 4. `pytest -v -rs tests/test_03_restart.py`. Для дополнительной проверки UI вручную: создать вымышленную запись, остановить/запустить обычный backend на том же томе БД, открыть браузер и повторно войти, найти запись. Последний шаг не входит в выполненный автотест. |
| Expected result | Списки утверждений, разрешений и журнала до и после перезапуска процесса совпадают. `GET /api/health` показывает `fault_injection: true`. Проекция по seed-токену отвечает `200`. После `docker compose restart db` следующее успешное чтение видит данные. В UI после повторного входа записи видны |
| Actual result | JSON до и после перезапуска uvicorn совпал, `fault_injection` остался `true`, проекция вернула `200`. После перезапуска контейнера базы оба процесса снова ответили `200` на `/api/health`, список утверждений не пуст. UI реализован: live подтвердил перезагрузку страницы и очистку клиентской сессии; после реального перезапуска Uvicorn 19.12 в списке и SQL сохранилась цель с revision=2. |
| Evidence | `docs/evidence/pytest_all.txt` |
| Status | PASS API/БД и повторное открытие списка после рестарта сервера. Новый вход после перезапуска контейнера БД отдельно не зафиксирован. |
| Fix | — |
| Retest | — |

### T4 — Откат транзакции при контролируемом сбое

| Поле | Значение |
| --- | --- |
| Test ID | T4 (`tests/test_04_rollback.py::test_rollback_on_fault`, `::test_fault_ignored_when_disabled`, `::test_prod_refuses_fault_injection`) |
| Initial state | Схема v2, `APP_ENV=test`, `ENABLE_TEST_FAULT_INJECTION=true` на сессионном приложении (`fault_injection: true`). Отдельный процесс с флагом `false` для шага «заголовок игнорируется» |
| Шаги или запрос | 1. На изолированной `orta_test` проверить `GET /api/health`, `fault_injection=true`; выдать новое разрешение. 2. `POST /api/consents/{id}/revoke` с заголовком `X-Simulate-Failure: after-consent-update`. 3. `SELECT status, revoked_at, revoke_reason FROM consents WHERE id = %s`; `SELECT count(*) FROM audit_events WHERE consent_id = %s AND event_type = 'revoked'`; прочитать проекцию. 4. Повторить POST без заголовка; проверить журнал по `ORDER BY id`, `details`, причину только в consents и отсутствие её в логе. 5. Отдельно отправить заголовок задержки 6000, проверить отзыв на процессе с выключенным флагом и отказ старта при prod + fault. Команда: `pytest -v -rs tests/test_04_rollback.py`. Для защиты: до сбоя дополнительно выполнить те же SELECT и повторить после успешного отзыва; не включать fault injection публично. |
| Expected result | Сбой между `UPDATE` и `INSERT` → `500 simulated_failure`; в базе статус остаётся `active`, `revoked_at` и `revoke_reason` пустые, события `revoked` нет. Чтение проекции после сбоя — `200`. Повтор без сбоя — `200`. Журнал ровно `granted`, `read_allowed`, `revoked`; в `details` нет текста причины. При выключенном флаге заголовок игнорируется и отзыв проходит. `APP_ENV=prod` вместе с флагом не даёт процессу стартовать. `X-Simulate-Delay-Ms: 6000` → `422 delay_too_large` |
| Actual result | Все три теста прошли. В логе процесса есть строка `revoke rolled back` и нет текста причины `fault test`. Причина после успешного отзыва лежит только в `consents.revoke_reason`. Ручной T4 на Mac также прошёл — [вывод скрипта](evidence/manual-2026-12-19/rollback.txt). |
| Evidence | `docs/evidence/pytest_all.txt` |
| Status | PASS |
| Fix | — |
| Retest | — |

### T5 — Повтор, два параллельных отзыва, Grant↔Edit и Read↔Revoke

| Поле | Значение |
| --- | --- |
| Test ID | T5 (`tests/test_05_concurrency.py`) |
| Initial state | Схема v2, `APP_ENV=test`, пул приложения не меньше 4 соединений. Порядок задаёт `LockGate` и `pg_blocking_pids`, без `sleep` как способа синхронизации |
| Шаги или запрос | 1. Выдать разрешение, дважды вызвать `POST /api/consents/{id}/revoke`. 2. Выдать новое разрешение, удержать блокировку через `LockGate`, запустить два отзыва и дождаться ожидающих соединений по `pg_blocking_pids`; освободить блокировку. Сверить HTTP, `COUNT(*)` событий `revoked` и причину победителя. 3. Аналогично задать оба порядка Grant↔Edit, Grant↔Archive и Read↔Revoke; проверить коды ответов, revision, состав проекции и порядок событий. Повторить гонки с неопределённым порядком. 4. `pytest -v -rs tests/test_05_concurrency.py` (`tests/helpers.py` синхронизирует без угадывания порядка по sleep). |
| Expected result | Повторный отзыв: `200`, затем `409`. Два параллельных: один `200`, один `409 already_revoked`, в журнале одна `revoked`, `revoke_reason` равен причине победителя. `grant_first`: выдача `201`, правка `409 claim_in_active_consent`, в проекции исходный текст. `edit_first`: правка `200` и `revision = 2`, выдача со старой ревизией `409 claim_revision_mismatch` без токена и без нового текста. Любой порядок даёт только пару `(201, 409)` или `(409, 200)`. `read_first`: чтение `200`, затем отзыв, журнал `granted`, `read_allowed`, `revoked`. `revoke_first`: чтение `403 permission_revoked` и журнал `granted`, `revoked`, `read_denied`. После отзыва нет `read_allowed` с большим `id` |
| Actual result | `test_revoke_repeat`, `test_revoke_two_parallel`, оба порядка `test_grant_vs_edit`, `test_grant_vs_edit_any_order`, оба порядка `test_read_vs_revoke_ordered` и 10 прогонов `test_read_vs_revoke_any_order` прошли. Локально 19.12 проверили последовательный повтор (409, одно событие). Параллельность подтверждают автотесты. |
| Evidence | `docs/evidence/pytest_all.txt`; синхронизация в `tests/helpers.py` |
| Status | PASS |
| Fix | — |
| Retest | — |

### T6 — Права доступа

| Поле | Значение |
| --- | --- |
| Test ID | T6 (`tests/test_06_access.py`, в том числе `test_fail_closed_not_granted`) |
| Initial state | Свежий seed. Пользователь Б не меняет seed-утверждения А. Для архивации создаётся отдельное утверждение |
| Шаги или запрос | 1. Войти как А и Б; от Б запросить/править/архивировать утверждения А, выдавать на чужие id, открывать карточку/предпросмотр/аудит/отзыв чужого разрешения; сверить списки и неизменный статус. 2. Проверить неверные JWT, подпись, отсутствие `exp`, `alg=none`, подмену двух видов токенов, отсутствие Authorization, токен в URL. 3. `GET /api/projection` с действующим, истёкшим, отозванным и неизвестным токеном; проверить минимальный состав и журнал, архивирование. Прямым SQL создать разрешение без `granted`, запросить проекцию; воспроизвести истечение срока при ожидании блокировки. 4. Выполнить 11 запрещённых команд под `orta_app`, сверить права и заголовки `/`, `/recipient.html`, `/api/health`, ошибку API; проверить статику на запрещённые способы хранения. 5. `pytest -v -rs tests/test_06_access.py`; live: отдельные контексты владельца/получателя, отказ по трём видам токена, смена А→Б, перезагрузка, проверка URL/storage. |
| Expected result | Восемь попыток Б против данных А → `404`, списки Б не содержат объектов А, разрешение А остаётся `active`. Неверный, подделанный, `alg=none` и чужой JWT, токен согласия вместо JWT, JWT вместо токена согласия, отсутствие заголовка и токен в URL → `401`. `PATCH` разрешения → `405`. Действующий токен: только утверждения 1–3 и ключи `category`, `claim_id`, `text`. Отозванный и истёкший → `403` с пустым `records`. Неизвестный токен → `401` без записи в журнале. Число событий выросло на 3, токена в `details` нет. Архивация убирает утверждение из проекции. 11 команд под `orta_app` → `42501`, `rolsuper = false`, `pg_default_acl` пуст. Разрешение без `granted` → `403 permission_not_granted`. Запрос, вставший в очередь до `expires_at` и получивший блокировку после, → `403 permission_expired`, не `200` с пустым составом. На `/`, `/recipient.html`, `/api/health` и `401` от `/api/claims` есть заданный CSP |
| Actual result | Все перечисленные автотесты, включая `test_projection_expiry_boundary` и `test_app_role_least_privilege`, прошли. Доказательство прикладного fail-closed — `test_fail_closed_not_granted`: подключение `orta_admin` вставляет разрешение прямым SQL без события `granted`, проекция отвечает `403 permission_not_granted` и `records: []`, в журнале одна строка `read_denied` с `reason: "not_granted"`. В финальном срезе тест `test_static_does_not_store_tokens` проверяет всю итоговую статику. Live отдельно подтвердил отказ на неверном, истёкшем и отозванном токене, снимки состояний A13, отсутствие данных А в поиске Б и 404/пустой audit через API, очистку сессии при reload, отсутствие хранения в localStorage/sessionStorage/cookie и токена в URL. Smoke подтвердил XSS как текст |
| Evidence | `docs/evidence/pytest_all.txt`; [backend CI](https://github.com/khuzink/orta-context-gateway/actions/runs/49855894369), [live CI](https://github.com/khuzink/orta-context-gateway/actions/runs/49855894066); [FRONTEND_ACCEPTANCE](FRONTEND_ACCEPTANCE.md) |
| Status | PASS API, БД, роли и заголовков; PASS проверенных UI-сценариев |
| Fix | — |
| Retest | — |

### T7 — Миграция со старыми данными

| Поле | Значение |
| --- | --- |
| Test ID | T7 (`tests/test_07_migration.py::test_migration_preserves_v1_rows`) |
| Initial state | Отдельная база `orta_migr`, только миграция `001`, seed со своим файлом секретов. Рабочая база и `.seed_test_secrets.env` не используются |
| Шаги или запрос | 1. Создать отдельную `orta_migr`, `python -m scripts.migrate --to 001`; seed в эту изолированную базу с отдельным файлом секретов. 2. Проверить отсутствие `revoke_reason` через `information_schema.columns`, снять `scripts/snapshot_v1.sql`. 3. Запустить полный `python -m scripts.migrate` (001→002–004), повторить снимок v1 и сравнить, проверить NULL у старых причин, версии `schema_migrations`, недопустимую вставку с причиной. 4. Повторно запустить миграции (no-op); поднять API на этой базе, войти, получить список, открыть старую проекцию и отозвать с причиной; проверить SQL-строку и audit. 5. `pytest -v -rs tests/test_07_migration.py`. |
| Expected result | До `002` колонки `revoke_reason` нет. Снимок v1 до и после миграции совпадает. `with_reason = 0`. В `schema_migrations` версии `001` и `002`. Вставка действующего разрешения с непустым `revoke_reason` → `23514 consents_revoke_reason_status_chk`. Повторный запуск миграции ничего не применяет. Приложение читает 5 активных утверждений А, проекция по старому токену работает, отзыв сохраняет причину только в `consents.revoke_reason`, а в журнале — `has_reason` и `via` |
| Actual result | Тест прошёл. Отдельная проверка на `orta_evidence_migr` (8 утверждений до появления колонки) дала пустой diff; файл `docs/evidence/migration_v2_diff.txt` содержит `IDENTICAL`. `with_reason = 0`. В исходном Expected перечислены 001–002 для миграции v2; текущий исполняемый T7 накатывает также 003–004 и явно проверяет список `001, 002, 003, 004`, затем no-op и рабочий API; старые строки совпали |
| Evidence | `docs/evidence/pytest_all.txt`, `docs/evidence/migration_v2_diff.txt`, `db/migrations/002_add_revoke_reason.sql` |
| Status | PASS |
| Fix | — |
| Retest | — |

### T8 — Восстановление резервной копии

| Поле | Значение |
| --- | --- |
| Test ID | T8 (`tests/test_08_backup.py::test_backup_and_restore`) |
| Initial state | `orta_test` на схеме v2 после предыдущих тестов. Тест сам создаёт разрешение и отзывает его с причиной, затем снимает снимок v2 строго до `pg_dump`. Восстановление идёт в отдельную базу |
| Шаги или запрос | 1. На `orta_test` создать разрешение, отозвать с причиной, проверить наличие причины и роли `orta_app`. 2. `./scripts/backup.sh orta_test backup/orta_test.dump` (снимок до дампа), проверить ненулевой файл и 16 ключей. 3. `POST /api/claims` с маркером «Создано после бэкапа». 4. `./scripts/restore.sh backup/orta_test.dump orta_restore` (только заведомо утилизируемая отдельная БД); сравнить `backup/snap_before_dump.txt` и `backup/snap_restore.txt`, права, триггер, отсутствие маркера в копии и наличие в оригинале. 5. Поднять отдельный `AppProc` на восстановленной БД, войти, сверить число активных утверждений и проекцию; остановить процесс. Команда `pytest -v -rs tests/test_08_backup.py`. Дополнительно заранее открыть браузер на восстановленной копии собственного вымышленного seed, сверить маркер и существующие записи (отдельная проверка с маркером). |
| Expected result | Дамп ненулевой. `diff` снимка до дампа и снимка восстановленной базы пуст по всем 16 ключам, включая `password_hash`, `revoke_reason`, `schema_migrations`, sequence, определения объектов и права `orta_app`. Запись «Создано после бэкапа» в копии отсутствует и есть в исходной базе. Прямой `UPDATE audit_events` в копии отклоняется триггером. Приложение на восстановленной базе входит под пользователем А, число утверждений совпадает со снимком, проекция по seed-токену отвечает `200`. Скриншот UI на восстановленной базе — отдельно |
| Actual result | Тест прошёл: снимки совпали, четыре строки `privileges:orta_app` на месте, триггер append-only сработал, приложение на восстановленной базе ответило `200` и на список, и на проекцию. Учебный дамп seed без прогона тестов сверен отдельно: `docs/evidence/restore_diff.txt` содержит `IDENTICAL`. UI реализован и работает с тем же API, но live frontend CI запускается на `orta_test`, не на `orta_restore`. 19.12 восстановили собственный дамп в `orta_restore`. Команда `cmp` подтвердила совпадение контрольных снимков. На снимке Safari видна история, но порт скрыт. |
| Evidence | `docs/evidence/pytest_all.txt`, `docs/evidence/sample_seed.dump`, `docs/evidence/sample_seed.snap.txt`, `docs/evidence/restore_diff.txt` |
| Status | PASS БД и API по T8, локально PASS восстановления и сравнения снимков. Привязка окна Safari к копии отдельно не подтверждена. |
| Fix | E-19: `restore.sh` снимает чужие сессии перед `DROP DATABASE`, иначе повторный прогон не мог удалить базу. По ревью цель восстановления ещё и должна входить в `RESTORE_ALLOWED_DBS` |
| Retest | Полный `pytest -v -rs tests/`: 84 passed, 0 skipped, 0 failed (40.36 с) |

## Дополнение после ревью PR #1

### R-01 — авторизация проекции не должна устаревать за время ожидания блокировки

| Поле | Значение |
| --- | --- |
| Test ID | `tests/test_06_access.py::test_projection_auth_is_not_stale_after_claim_lock_wait` |
| Initial state | Новое утверждение и разрешение со сроком около 6 секунд. Админское соединение держит `FOR UPDATE` утверждения до истечения срока и записывает текст `Edited after expiry` |
| Шаги или запрос | Удержать `FOR UPDATE` утверждения в административном соединении, запустить чтение по действующему разрешению, дождаться блокировки и истечения срока; изменить текст, снять блокировку. Проверить HTTP и пустой records. Команда `pytest -v -rs tests/test_06_access.py::test_projection_auth_is_not_stale_after_claim_lock_wait`. |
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
| Шаги или запрос | Запустить новый uvicorn с runtime `DATABASE_URL` роли `orta_app`, без admin-переменных и автозагрузки dotenv; запросить health. Команда `pytest -v -rs tests/test_06_access.py::test_backend_starts_without_admin_secrets`. |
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
| Шаги или запрос | Создать утверждение, прямым SQL вставить разрешение без события granted, проверить счётчик и историю; выдать обычное разрешение, архивировать утверждение и ещё раз проверить счётчик и сохранность истории. Команда `pytest -v -rs tests/test_01_crud.py::test_active_disclosure_ignores_archive_and_ungranted`. |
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
| Initial state | Первоначальное ограничение введено в 003; итоговый негативный тест выполняется на схеме 004 |
| Шаги или запрос | Выполнить негативные вставки `audit_events` с отсутствующими/чужими ключами, JSON null, неправильными типами и значениями; сверить SQLSTATE 23514 и CHECK; повторно вставить revoked с допустимыми details и проверить 23505. Команда `pytest -v -rs tests/test_02_validation.py::test_audit_details_shape_by_event_type`. |
| Expected result | Для каждого `event_type` вставка без обязательного ключа и вставка с ключом другого события дают `23514` и имя соответствующего CHECK |
| Actual result | Негативные вставки прошли ожидание, включая `granted` с `claim_count` 0 и JSON `null`, `read_allowed` с JSON `null`, `read_denied` с `reason: null`, `revoked` с `via: null` и с `has_reason: null`. Это миграция `004`: сравнение с SQL NULL больше не проходит `CHECK`. Повторный `revoked` с допустимым `details` по-прежнему даёт `23505 uq_audit_single_revoke` (E-22). Недопустимые `reason` и `claim_count` вне диапазона сообщает уже ограничение типа события, а не `audit_details_values_chk` |
| Evidence | `docs/evidence/pytest_all.txt`, `db/migrations/003_audit_details_by_event.sql`, `db/migrations/004_tighten_audit_details_checks.sql`; [STAGE_LOG](STAGE_LOG.md) (E-23) |
| Status | PASS |
| Fix | — |
| Retest | — |

## Ручная проверка 19.12.2026

[Протокол, снимки интерфейса и вывод SQL](MANUAL_ACCEPTANCE_2026-12-19.md) фиксируют остановку backend, сохранность записи, аудит двух выдач, откат T4 и восстановление T8. Для повторного показа см. [чек-лист](DEFENSE_CHECKLIST_2026-12-19.md).
