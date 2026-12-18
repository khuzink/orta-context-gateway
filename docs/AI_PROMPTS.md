# Работа с AI

Инструмент — Cursor: реализация шла облачными сессиями, коммиты в `git log` подписаны `Cursor Agent`. Код фаз 1–2 собран по замороженному ТЗ v1.2.1 (`docs/ORTA_Context_Gateway_TZ_v1.2.1.md`, в репозиторий добавлен коммитом [`abb4e36`](https://github.com/khuzink/orta-context-gateway/commit/abb4e36fe42ac386afa1722d311533c8062242bb)). Задание, с которого начался код, — промпт №10 журнала ниже.

Ответы сверялись запуском, а не приёмом текста модели: `pytest` на PostgreSQL 16 в базе `orta_test`, `EXPLAIN (ANALYZE, BUFFERS)` до и после индекса, сравнение JSON-снимков миграции и backup/restore, прогон GitHub Actions там, где он записан в журнале. Полная выгрузка чата от 12.12.2026 лежит в [`docs/evidence/ai_work_log.md`](evidence/ai_work_log.md). Поля «что вернул AI» ниже взяты из этой выгрузки (что сделано, чем проверено, что изменилось). Отдельной дословной реплики модели в выгрузке нет.

Роль аудита выполнили внешние ревью: промпты 2, 4 и 6 (текст ТЗ) и промпты 11 и 12 (код PR #1). Замечание R-01 из промпта 11 подтверждено RED-тестом `test_projection_auth_is_not_stale_after_claim_lock_wait` на PostgreSQL 16: до правки проекция отвечала `200` с текстом `Edited after expiry`, после правки порядка блокировок — `403 permission_expired` и `records: []`.

Ниже два самых содержательных промпта выгрузки. Текст каждого приведён дословно. Сразу под ним отмечено, какие абзацы этого текста задают контекст, требования, ограничения и критерии результата.

## Промпт 1. Реализация (№10 выгрузки)

Дата в выгрузке: 12.12.2026, 12:53 (UTC+3). Своего текста у сообщения не было: это вложенный файл. Автор текста файла: `<впишите: я / ChatGPT / совместно>`.

```text
Согласовано. Начинай фазы 1–2: база данных и backend, не дожидаясь макетов интерфейса.

Перед реализацией: зафиксируй консолидированный контракт ТЗ.

Обязательные архитектурные решения:

* Сохранить пять предметных таблиц и семь инвариантов.
* Использовать claims.revision для защиты от устаревшего выбора утверждений.
* Использовать составные внешние ключи для контроля принадлежности данных.
* Реализовать отдельную прикладную роль PostgreSQL с минимальными привилегиями.
* Проверять наличие события granted при авторизации чтения.
* Исключить гонку между истечением срока разрешения, изменением утверждения и формированием проекции.
* Применить структурированные CHECK-ограничения Audit Log.
* Использовать HTTP-контракт 401/403/404 и поле consent_token.
* Обеспечить полноценную проверку миграции и backup/restore.
* Исправить выявленные дефекты тестовых сценариев.

Для независимости будущего frontend:

1. API владельца должен позволять получать связанные с утверждением действующие разрешения и их количество.
2. Поддержать навигацию в обоих направлениях: claim → consents и consent → claims.
3. Предусмотреть read-only endpoint GET /api/audit для общей истории доступа владельца.
4. Сохранить owner-preview без создания события внешнего чтения.
5. Возвращать структурированные ошибки, позволяющие интерфейсу различать конфликт ревизий, ограничения редактирования, отзыв и истечение срока.
6. Зафиксировать OpenAPI-контракт и примеры запросов и ответов для дальнейшей интеграции frontend.

Границы самостоятельной разработки:

* Не реализовывать окончательный пользовательский интерфейс до согласования макетов Figma.
* Не принимать самостоятельно решения по навигации, дизайну и пользовательской терминологии.
* Допускаются Swagger и временные технические формы для тестирования.
* Не расширять предметную модель и функциональный скоуп без согласования.

Создай отдельный репозиторий khuzink/orta-context-gateway. Сохраняй этапы реализации отдельными коммитами.

Для каждого этапа фиксируй реализованные требования, результаты тестов, обнаруженные дефекты, исправления и открытые вопросы.

После завершения backend предоставь ссылку на репозиторий, OpenAPI-спецификацию, инструкции запуска, отчёт о тестировании и перечень ограничений для интеграции frontend.

UI-зависимые проверки пока обозначай как ожидающие реализации интерфейса, а не как пройденные.
```

### Где в этом тексте контекст, требования, ограничения и критерии

Цитаты ниже — куски того же текста, без перефразирования.

| Часть | Где в тексте |
| --- | --- |
| Контекст | «Согласовано. Начинай фазы 1–2: база данных и backend, не дожидаясь макетов интерфейса.» «Перед реализацией: зафиксируй консолидированный контракт ТЗ.» Заголовок блока «Для независимости будущего frontend:». |
| Требования | Блок «Обязательные архитектурные решения:» (десять пунктов, от пяти таблиц и семи инвариантов до исправления дефектов тестов). Пункты 1–6 про API для будущего интерфейса. «Создай отдельный репозиторий khuzink/orta-context-gateway. Сохраняй этапы реализации отдельными коммитами.» «Для каждого этапа фиксируй реализованные требования, результаты тестов, обнаруженные дефекты, исправления и открытые вопросы.» |
| Ограничения | Блок «Границы самостоятельной разработки:»: не делать окончательный UI до макетов Figma; не выбирать навигацию, дизайн и терминологию; Swagger и временные формы допустимы; предметную модель и скоуп без согласования не расширять. |
| Критерии результата | «После завершения backend предоставь ссылку на репозиторий, OpenAPI-спецификацию, инструкции запуска, отчёт о тестировании и перечень ограничений для интеграции frontend.» «UI-зависимые проверки пока обозначай как ожидающие реализации интерфейса, а не как пройденные.» |

### Что просили, что вернул AI, чем проверено, что изменилось

Просили начать фазы 1–2 (база и backend) по консолидированному контракту ТЗ, с перечисленными архитектурными решениями и чтениями для будущего интерфейса, отдельным репозиторием и отдельными коммитами на этап. Окончательный интерфейс просили не делать.

По выгрузке AI создал публичный репозиторий `khuzink/orta-context-gateway`. Старт в журнале привязан к двум подтверждениям в карточках: «Да, запускай разработку фаз 1–2 в khuzink/orta-context-gateway» (12:56 и 12:58). Работа оформлена в [PR #1](https://github.com/khuzink/orta-context-gateway/pull/1) четырьмя коммитами этапов. `git diff --stat 05500d3..a119cfe` даёт те же 73 файла, что названы в выгрузке.

| Коммит | Что вошло |
| --- | --- |
| [`5223e28`](https://github.com/khuzink/orta-context-gateway/commit/5223e2841d9e39f746669edbbcf2dbbf510c4aef) | Схема, роли, миграции `001` и `002`, seed, снимки, Docker |
| [`829902f`](https://github.com/khuzink/orta-context-gateway/commit/829902f95ff7d65a5a31ce6d3e339230193ae90d) | FastAPI, OpenAPI, технические страницы |
| [`a26ea54`](https://github.com/khuzink/orta-context-gateway/commit/a26ea5440055f90ff1ff1350f8a6ffeea71e25f3) | Тесты 1–8, backup/restore, генератор нагрузки |
| [`a119cfe`](https://github.com/khuzink/orta-context-gateway/commit/a119cfe0e8cea952c0f09fae850893de3a411b60) | README, схема, отчёты, учебный дамп, `EXPLAIN` |

Проверка по выгрузке и по файлам этого коммита `a119cfe`: `pytest -v -rs tests/` на PostgreSQL 16 в `orta_test` — `72 passed`, 0 skipped, 0 failed, `72 passed in 30.97s` в `docs/evidence/pytest_all.txt` того коммита. `EXPLAIN (ANALYZE, BUFFERS)` на 300 208 событиях аудита: до индекса `Parallel Seq Scan` + `Sort`, 14.245 ms (`docs/evidence/explain_before.txt`); после `idx_audit_consent_created` — `Index Scan`, 0.107 ms (`docs/evidence/explain_after.txt`, `docs/PERFORMANCE.md`). Diff миграции `002` и backup/restore — `IDENTICAL`. `grep` секретов по `docs/evidence/` в выгрузке записан как чистый.

По итогам прогона в том же PR исправлены дефекты, которые выгрузка относит к `docs/SPEC_ERRATA.md` и `docs/STAGE_LOG.md`: `IndeterminateDatatype` при вставке событий журнала из seed и при `read_denied`; `BaseHTTPMiddleware`, из-за которого отказ проекции становился `500`; `ScopeMismatch` фикстуры `base_url` (E-16, фикстура сделана session-scoped); два CHECK сообщали не то имя ограничения в тесте 2 (E-18); `DROP DATABASE` в `restore.sh` при открытых сессиях (E-19, добавлен `pg_terminate_backend`). Отдельный RED → GREEN по именам CHECK в выгрузке: `test_db_rejects_invalid[01_status]` и `[19_event_type]`, затем `72 passed in 31.31s`. В коммите `a119cfe` сохранён итог `72 passed in 30.97s`.

## Промпт 2. Проверка и исправление (№11 выгрузки)

Дата в выгрузке: 12.12.2026, 15:14 (UTC+3). Своего текста у сообщения не было: это вложенный файл. Автор текста файла: `<впишите: я / ChatGPT / совместно>`.

```text
Проведено независимое ревью PR #1 на коммите a119cfe. Основная архитектура фаз 1–2 принята. До merge необходимо устранить замечания в существующей ветке.

Приоритетные исправления:

1. R-01. В projection.py авторизация в MATERIALIZED CTE выполняется до получения блокировок claims. В READ COMMITTED SELECT FOR SHARE после ожидания может вернуть обновлённую строку. Возможен сценарий: авторизация до expires_at → ожидание блокировки claim → истечение срока → изменение текста → получение новой версии строки при ранее вычисленном active_now=true. Сначала воспроизведи сценарий детерминированным RED-тестом на PostgreSQL 16. Если подтверждается, исправь порядок блокировок и авторизации. После получения всех необходимых блокировок проверяй срок и формируй проекцию. Проверь отсутствие новых deadlock.
2. R-02. Backend не должен требовать или загружать ADMIN_DATABASE_URL и административные секреты. Раздели runtime-конфигурацию и конфигурацию миграций, seed и backup/restore. Добавь тест запуска backend без административных реквизитов.
3. R-03. Синхронизируй OpenAPI с фактическим API: схемы проекции, Bearer consent token, структурированные ошибки, 401/403/404/405/409/422/500. Проверь соответствие контрактов, а не только наличие путей.
4. R-04. Исправь active_consents и active_consent_count: архивные утверждения и незавершённые разрешения без granted не должны считаться фактически раскрываемыми. Исторические связи сохрани. Добавь recipient_role в краткую сводку получателя.
5. R-05. Добавь CHECK-ограничения, определяющие обязательные и допустимые поля audit_events.details отдельно для каждого event_type. Добавь отрицательные тесты.

Дополнительные замечания:

* Проверь работу Swagger UI в браузере с текущим CSP, не ослабляя защиту основного приложения.
* Ограничь restore.sh белым списком допустимых восстановительных БД.
* Обеспечь согласованность снимка и дампа либо явно установи и проверь предусловие отсутствия записей.
* Устрани зависимость теста миграции от установленного на хосте psql или отрази её в README.
* Предусмотри раздачу статических JS/CSS для будущего frontend.
* Добавь проверки Grant↔Archive в обоих порядках.
* Сохрани полный текст замороженного ТЗ v1.2.1 в репозитории и актуализируй SPEC_ERRATA.
* Добавь CI-прогон pytest на PostgreSQL 16, если среда позволяет.
* Уточни терминологию: токен согласия показывается однократно, но допускает многократное чтение.

Не меняй пользовательские сценарии и не начинай разработку финального UI.

Исправления оформляй отдельными коммитами, сохраняя текущие 72 теста. Для выявленных дефектов предоставь RED/GREEN-доказательства, обновлённый TEST_REPORT, результаты полного прогона и OpenAPI.

Замечания, которые не подтвердятся при воспроизведении, не исправляй формально: представь доказательство отсутствия дефекта.

PR пока не мержить. После исправлений передать на повторное ревью.
```

### Где в этом тексте контекст, требования, ограничения и критерии

| Часть | Где в тексте |
| --- | --- |
| Контекст | «Проведено независимое ревью PR #1 на коммите a119cfe. Основная архитектура фаз 1–2 принята. До merge необходимо устранить замечания в существующей ветке.» |
| Требования | «Приоритетные исправления:» R-01 (порядок блокировок в `projection.py`, сначала RED-тест), R-02 (без административных секретов в backend), R-03 (OpenAPI), R-04 (`active_consents` / `active_consent_count`), R-05 (CHECK журнала по типу события). Блок «Дополнительные замечания:» — Swagger и CSP, белый список `restore.sh`, снимок и дамп, зависимость от `psql`, статика, оба порядка Grant↔Archive, текст ТЗ v1.2.1 и `SPEC_ERRATA`, CI, формулировка про однократный показ токена. |
| Ограничения | «Не меняй пользовательские сценарии и не начинай разработку финального UI.» «Исправления оформляй отдельными коммитами, сохраняя текущие 72 теста.» «Замечания, которые не подтвердятся при воспроизведении, не исправляй формально: представь доказательство отсутствия дефекта.» «PR пока не мержить.» |
| Критерии результата | «Для выявленных дефектов предоставь RED/GREEN-доказательства, обновлённый TEST_REPORT, результаты полного прогона и OpenAPI.» «После исправлений передать на повторное ревью.» |

### Что просили, что вернул AI, чем проверено, что изменилось

Просили устранить замечания ревью в уже открытой ветке PR #1, не мержить PR и не начинать финальный UI. Для дефекта, который воспроизводится, просили отдельный коммит и доказательство RED → GREEN.

По выгрузке замечания R-01–R-05 и девять дополнительных пунктов переданы в ту же облачную сессию, в ветку [PR #1](https://github.com/khuzink/orta-context-gateway/pull/1). PR на этом шаге не мержился (слияние — позже, [`e7f3698`](https://github.com/khuzink/orta-context-gateway/commit/e7f369881e768c7740ac7a46fea4d765197e2e96)). Коммиты совпадают с `git log`:

| Коммит | Что вошло |
| --- | --- |
| [`5951668`](https://github.com/khuzink/orta-context-gateway/commit/5951668234bbd5609fbc24a705b3b3e886237feb) | R-01: `app/services/projection.py` |
| [`248997e`](https://github.com/khuzink/orta-context-gateway/commit/248997ef9c18fb82a82b438e927b6ab6233feefe) | R-02: `app/config.py` |
| [`8bca1e3`](https://github.com/khuzink/orta-context-gateway/commit/8bca1e3f63081d14caa128b44cd667dd549d9560) | R-03 и R-04: OpenAPI и сводка раскрытия |
| [`b8506b6`](https://github.com/khuzink/orta-context-gateway/commit/b8506b69a208cd52d7582c7bf17c496c7e4e09b6) | R-05: миграция `003_audit_details_by_event.sql` |
| [`91bd8e8`](https://github.com/khuzink/orta-context-gateway/commit/91bd8e814533264a3bf1c61891917117edfe0c76) | Статика, CSP Swagger, backup/restore |
| [`2d912b1`](https://github.com/khuzink/orta-context-gateway/commit/2d912b183163270385c6f54bac231d8c0bcec76d) | Тесты на эти правки, включая `test_projection_auth_is_not_stale_after_claim_lock_wait` |
| [`abb4e36`](https://github.com/khuzink/orta-context-gateway/commit/abb4e36fe42ac386afa1722d311533c8062242bb) | CI, замороженное ТЗ, обновлённые `TEST_REPORT`, `SPEC_ERRATA`, `STAGE_LOG` |

Проверка по выгрузке: детерминированный RED-тест R-01 на PostgreSQL 16; `test_backend_starts_without_admin_secrets`; сверка `docs/openapi.json` с `app.openapi()`; негативные вставки для CHECK `details`; полный `pytest`; GitHub Actions на `abb4e36`. В файле `docs/evidence/pytest_all.txt` коммита `abb4e36` итог — `79 passed in 38.70s`. Выгрузка записывает этот CI как зелёный.

R-01 подтвердился. До правки `app/services/projection.py` тот же сценарий возвращал `200` и текст `Edited after expiry` уже после `expires_at`. После смены порядка блокировок тест получает `403 permission_expired` и `records: []`. Это зафиксировано в выгрузке (раздел «Случаи RED → GREEN», пункт 2), в `docs/TEST_REPORT.md` (R-01), в `docs/STAGE_LOG.md` и в `docs/SPEC_ERRATA.md` (E-21). `docs/STAGE_LOG.md` отдельно пишет: дедлока нет, повторно прошли Grant↔Edit, Read↔Revoke, граница `expires_at` и Grant↔Archive. Фрагмент кода «до» и «после» — в разделе «Пример изменения AI».

Повторное ревью коммита `abb4e36` (промпт 12) приняло R-01 и оставило два остаточных замечания, R-02 и R-05. Они закрыты следующими коммитами той же ветки, строка 12 таблицы.

## Таблица остальных значимых промптов

Номера — из [`docs/evidence/ai_work_log.md`](evidence/ai_work_log.md). Промпты 10 и 11 разобраны выше. Для вложенных файлов автор текста в выгрузке не назван.

| № | тип | суть | результат |
| --- | --- | --- | --- |
| 1 | документация | «Согласен давай соберем тз» | Создан `ORTA_Context_Gateway_TZ.md` (v1.0) в `/workspace/orta-custdev/`. Сверка с контрактами Context Lab по тексту. DDL и тесты в журнале не запускались. Отдельного коммита в этом репозитории нет. |
| 2 | проверка / аудит | Вложенный файл, ревью ТЗ v1.0. Автор текста: `<впишите: я / ChatGPT / совместно>` | Файлы не менялись. Замечания (хэш токена, отказ от `PATCH` разрешений, матрица блокировок, правки тестов) приняты к v1.1. |
| 3 | исправление / документация | «Да» — выпустить v1.1 | Создан `ORTA_Context_Gateway_TZ_v1.1.md` вне этого репозитория, с инвариантами `INV-01`…`INV-07`. v1.0 не менялась. |
| 4 | проверка / аудит | Вложенный файл, сравнение двух редакций v1.1. Автор текста: `<впишите: я / ChatGPT / совместно>` | Файлы не менялись. Анализ статический, SQL на PostgreSQL не исполнялся. Договорённость собрать v1.2 и после неё остановить расширение ТЗ. |
| 5 | исправление / документация | «Давай соберем финальный тз» | Создан `ORTA_Context_Gateway_TZ_v1.2.md`. На PostgreSQL 16.15 выполнены DDL п. 5.2, миграция `002`, seed, `snapshot_v2.sql`, SQL чтения проекции и `generate_load.sql` (~300 тыс. событий). `pg_dump` / роль `orta_app` оставлены на реализацию. |
| 6 | проверка / аудит | Вложенный файл, ревью ТЗ v1.2, с указанием критически отнестись к разделу про объём. Автор текста: `<впишите: я / ChatGPT / совместно>` | Файлы не менялись. Блоки 1, 2 и 4 приняты. Предложение блока 3 урезать `revision`, составные FK, fail-closed по `granted` и `orta_app` не принято. |
| 7 | исправление / документация | «Код пока не пиши, изменения внеси удобным тебе способом» | Создан `ORTA_Context_Gateway_TZ_v1.2.1.md`. На PostgreSQL 16.15 все 33 DB-шага теста 2 дали ожидаемые ошибки: шаг 6 — `23514` (INV-07), шаг 15 — `23503` составного FK. Прикладного репозитория ещё не было. |
| 8 | проверка / аудит | «Да есть еще соображения по тексту» и вложенный `SPEC_ERRATA` с открытыми E-11–E-14 | Файлы не менялись. E-11–E-14 и замечание про разделы 4–8 признаны обоснованными. |
| 9 | исправление / документация | «Сделай как тебе удобнее для работы» | E-11–E-14 влиты в текст v1.2.1, рядом сохранён `SPEC_ERRATA.md` со статусом «внесено». Python-блоки ТЗ проверены синтаксически, расхождений не найдено. В этот репозиторий текст ТЗ v1.2.1 попал коммитом `abb4e36`, журнал `docs/SPEC_ERRATA.md` — коммитом `a119cfe`. |
| 12 | исправление / документация | Повторное ревью `abb4e36`: довести R-02 (runtime без админских секретов) и R-05 (CHECK журнала и трёхзначная логика SQL), синхронизировать документы | В той же ветке PR #1: [`1dfa5ea`](https://github.com/khuzink/orta-context-gateway/commit/1dfa5eaf264e087c1e77fa5de4c49047a814d7b5) разделяет `.env` и `.env.admin`; [`f8a4d0a`](https://github.com/khuzink/orta-context-gateway/commit/f8a4d0a07181a5b55950c6da62865af85eee5818) добавляет миграцию `004`. `pytest`: `79 passed in 39.67s` (файл evidence этого коммита). Выгрузка записывает оба запуска GitHub Actions (`push` и `pull_request`) успешными. |
| 13 | исправление / документация | После слияния PR #1 развести в README админскую и прикладную сессии, не ослабляя R-02 | [PR #2](https://github.com/khuzink/orta-context-gateway/pull/2), ветка `cursor/readme-admin-shell-0eba`, коммит [`5222511`](https://github.com/khuzink/orta-context-gateway/commit/5222511a7b29262a78485aba5e8f14090acfc052), слияние [`1a7ef33`](https://github.com/khuzink/orta-context-gateway/commit/1a7ef330d826edf11098113f08f275ce2b453e8a). На чистом томе PostgreSQL 16.16: миграции, seed, `/api/health`, `79 passed`, backup/restore `IDENTICAL`. В README добавлен `docker compose up -d --wait` и полная команда `--reset`. |
| 14 | исправление / документация | Вложенный файл, список из 7 правок. Вступительная фраза сообщения: «Оцени еще эти и реализуй с чем согласен:». Автор текста файла: `<впишите: я / ChatGPT / совместно>` | Согласованы все 7 пунктов. [PR #3](https://github.com/khuzink/orta-context-gateway/pull/3), коммит [`6a50ca9`](https://github.com/khuzink/orta-context-gateway/commit/6a50ca9f992f4a703d90ab4b3e6167eb3ac4bf29), слияние [`54b74bf`](https://github.com/khuzink/orta-context-gateway/commit/54b74bfa2d24ccb00f88008a6f1aa4f96eb4bd5d). `pytest`: `84 passed in 40.36s` (файл evidence этого коммита). `grep -rn "72 passed"` по `docs` и `README.md` пустой. Выгрузка записывает оба CI `tests / pytest` зелёными. |

Сообщения, которые выгрузка сама не включила в нумерацию (custdev-опросники, выбор учебного проекта, план разработки), в таблицу не переносились.

## Пример изменения AI

Случай R-01. Файл `app/services/projection.py`, тест `tests/test_06_access.py::test_projection_auth_is_not_stale_after_claim_lock_wait`. Фрагменты сняты с `git show`: «до» — файл на коммите `a119cfe` (родитель `5951668`), «после» — файл на коммите `5951668`. Тест в истории появляется следующим коммитом `2d912b1`, уже поверх этой правки. Сам падающий прогон в git отдельным коммитом не сохранён: RED и GREEN записаны в выгрузке, в `docs/TEST_REPORT.md`, в `docs/STAGE_LOG.md` и в E-21 файла `docs/SPEC_ERRATA.md`.

### До (`a119cfe`)

Срок и признак `active_now` считаются в `MATERIALIZED` CTE того же запроса, который ниже берёт `FOR SHARE` на утверждения. Сразу после блокировки строки согласия выполняется этот запрос, без отдельной блокировки утверждений.

```python
# Valid = granted AND active_now, both computed once (MATERIALIZED, one clock_timestamp()).
_PROJECTION_SQL = """
WITH auth AS MATERIALIZED (
  SELECT c.id, c.status, c.expires_at, c.recipient_name, c.recipient_role, c.purpose,
         EXISTS (SELECT 1 FROM audit_events g
                  WHERE g.consent_id = c.id AND g.event_type = 'granted') AS granted,
         (c.status = 'active' AND c.expires_at > clock_timestamp()) AS active_now
    FROM consents c
   WHERE c.id = %s
)
SELECT a.status, a.expires_at, a.recipient_name, a.recipient_role, a.purpose,
       a.granted, a.active_now, (a.granted AND a.active_now) AS valid, r.records
  FROM auth a
 CROSS JOIN LATERAL (
        SELECT coalesce(jsonb_agg(jsonb_build_object(
                   'claim_id', s.id, 'category', s.category, 'text', s.text
               ) ORDER BY s.id), '[]'::jsonb) AS records
          FROM (SELECT cl.id, cl.category, cl.text
                  FROM consent_claims cc
                  JOIN claims cl ON cl.id = cc.claim_id AND cl.owner_id = cc.owner_id
                 WHERE cc.consent_id = a.id
                   AND a.granted AND a.active_now
                   AND cl.status = 'active'
                 ORDER BY cl.id
                   FOR SHARE OF cl) s
       ) r
"""
```

```python
                found = conn.execute(
                    "SELECT id FROM consents WHERE token_hash = %s FOR SHARE",
                    (digest,),
                ).fetchone()
                if found is None:
                    raise _UnknownToken()
                decision = conn.execute(_PROJECTION_SQL, (found["id"],)).fetchone()
```

### После (`5951668`)

Сначала отдельный оператор блокирует утверждения по `id`. Запрос, который заново считает срок и читает текст, выполняется только после этой блокировки. Из выборки текста `FOR SHARE OF cl` убран.

```python
# Locks are taken in a separate statement, before this query. Under READ COMMITTED,
# FOR SHARE that waits can return a row updated while we waited, so expires_at,
# status, granted and the claim text must all be read only after those locks.
_LOCK_CLAIMS_SQL = """
SELECT cl.id
  FROM consent_claims cc
  JOIN claims cl ON cl.id = cc.claim_id AND cl.owner_id = cc.owner_id
 WHERE cc.consent_id = %s
 ORDER BY cl.id
   FOR SHARE OF cl
"""

_PROJECTION_SQL = """
WITH auth AS MATERIALIZED (
  SELECT c.id, c.status, c.expires_at, c.recipient_name, c.recipient_role, c.purpose,
         EXISTS (SELECT 1 FROM audit_events g
                  WHERE g.consent_id = c.id AND g.event_type = 'granted') AS granted,
         (c.status = 'active' AND c.expires_at > clock_timestamp()) AS active_now
    FROM consents c
   WHERE c.id = %s
)
SELECT a.status, a.expires_at, a.recipient_name, a.recipient_role, a.purpose,
       a.granted, a.active_now, (a.granted AND a.active_now) AS valid, r.records
  FROM auth a
 CROSS JOIN LATERAL (
        SELECT coalesce(jsonb_agg(jsonb_build_object(
                   'claim_id', s.id, 'category', s.category, 'text', s.text
               ) ORDER BY s.id), '[]'::jsonb) AS records
          FROM (SELECT cl.id, cl.category, cl.text
                  FROM consent_claims cc
                  JOIN claims cl ON cl.id = cc.claim_id AND cl.owner_id = cc.owner_id
                 WHERE cc.consent_id = a.id
                   AND a.granted AND a.active_now
                   AND cl.status = 'active'
                 ORDER BY cl.id) s
       ) r
"""
```

```python
                found = conn.execute(
                    "SELECT id FROM consents WHERE token_hash = %s FOR SHARE",
                    (digest,),
                ).fetchone()
                if found is None:
                    raise _UnknownToken()
                # Consent row first, then claim rows by id. Authorization runs only after both.
                conn.execute(_LOCK_CLAIMS_SQL, (found["id"],))
                decision = conn.execute(_PROJECTION_SQL, (found["id"],)).fetchone()
```

### В чём была ошибка и почему правка её закрывает

Чтение проекции должно отдать текст утверждения только пока разрешение ещё действует. Старый запрос в одном операторе сначала запоминал «срок ещё не вышел» (`active_now`) в CTE, и только потом, в том же операторе, ждал блокировку строк утверждений.

В PostgreSQL при уровне `READ COMMITTED` ожидание `FOR SHARE` устроено так: когда блокировку наконец отдают, строка может уже быть новой, отредактированной, пока запрос ждал. Тест как раз держит `FOR UPDATE` на утверждении. Проекция успевает записать `active_now = true`, потом ждёт. За время ожидания срок разрешения кончается, и в утверждение записывается текст `Edited after expiry`. Старый код после ожидания читал уже новый текст, но решение о сроке оставалось старым `true`. Ответ был `200`, и получатель видел формулировку, которая появилась после конца разрешения.

Правка меняет порядок. Сначала блокируется строка согласия (`FOR SHARE` по хэшу токена), затем отдельным оператором — строки утверждений по `id` (`FOR SHARE`). Только когда обе блокировки уже есть, выполняется запрос с `clock_timestamp()`, проверкой `granted` и статуса и чтением текста. Ожидание происходит до решения о доступе. Если за время ожидания срок вышел, новая проверка это видит: тест получает `403 permission_expired`, пустой `records`, и текста `Edited after expiry` в ответе нет. `docs/STAGE_LOG.md` фиксирует, что на том же прогоне дедлока не было.
