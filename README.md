# ORTA Context Gateway

Учебное веб-приложение: владелец ведёт короткую Personal Model, выдаёт разрешение конкретному получателю и может его отозвать. Получатель по одноразовому токену видит только согласованную проекцию. Спецификация — ТЗ v1.2.1 (заморожена). Этот репозиторий содержит базу PostgreSQL 16, backend FastAPI и автотесты 1–8.

Пользовательский интерфейс по п. 3.4 ТЗ **не входит в эту поставку**: экраны будут подключены после макетов. Сейчас доступны API, Swagger (`/docs`, со своим CSP), заготовки `/static/app.js` и `/static/app.css`, а также технические заглушки `/` и `/recipient.html`.

Токен согласия показывается один раз и затем читается получателем повторно, пока разрешение действует. Это не одноразовый пароль. Полный текст ТЗ: `docs/ORTA_Context_Gateway_TZ_v1.2.1.md`.

Автотесты на GitHub запускает `.github/workflows/ci.yml` (PostgreSQL 16 через `docker compose`, затем `pytest -v -rs tests/`). Хостовый `psql` тестам не нужен.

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

```bash
git clone <ваш-репозиторий> orta-context-gateway && cd orta-context-gateway
./scripts/init_env.sh
set -a; source .env; set +a
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

docker compose up -d db
python -m scripts.migrate
python -m app.seed
```

База слушает только `127.0.0.1:5432`. При первом создании тома `db/init/000_roles.sh` создаёт роль `orta_app` и базу `orta_test`.

Обычный запуск (рабочая база `orta_gateway`):

```bash
APP_ENV=dev uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

- интерфейс-заглушка: `http://127.0.0.1:8000/`
- Swagger: `http://127.0.0.1:8000/docs`
- проверка: `curl -s http://127.0.0.1:8000/api/health` → `{"status":"ok","db":"ok"}`

Пароли владельцев и токены согласий печатает `python -m app.seed` и пишет в `.seed_secrets.env` (в git не попадает). Повторный засев рабочей базы — только явно:

```bash
RESET_ALLOWED_DBS=orta_gateway python -m app.seed --reset
```

По умолчанию `--reset` разрешён для `orta_test`.

Ручной запуск с fault injection на учебной базе:

```bash
./scripts/run_app_test.sh
```

Это `APP_ENV=test`, `ENABLE_TEST_FAULT_INJECTION=true` и `DATABASE_URL` базы `orta_test`.

## Тесты

Предусловие: контейнер базы запущен и `.env` подключён. Фикстуры сами накатывают миграции и seed в `orta_test` и поднимают uvicorn на свободных портах.

```bash
docker compose up -d db
set -a; source .env; set +a
pytest -v -rs tests/
```

Ожидаемый итог: все тесты пройдены, `0 skipped`. Рабочая база `orta_gateway` автотестами не изменяется. В прогоне этой поставки: **72 passed, 0 skipped**.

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

Интерфейс по п. 3.4 (экраны «Модель» и «Доступ», окно однократного токена, честная сетевая ошибка, блокировка двойного клика) **ожидает макеты** и в этой поставке не реализован.

## Восстановление из резервной копии

Учебный дамп без открытых паролей и токенов: `docs/evidence/sample_seed.dump`. Рядом лежит JSON-снимок `docs/evidence/sample_seed.snap.txt`. Рабочие файлы `backup/` в git не коммитятся.

```bash
docker compose up -d db
./scripts/restore.sh docs/evidence/sample_seed.dump orta_restore
diff docs/evidence/sample_seed.snap.txt backup/snap_restore.txt && echo IDENTICAL
docker compose exec -T db psql -U orta_admin -d orta_restore -Atc \
  "SELECT (SELECT count(*) FROM users), (SELECT count(*) FROM claims), (SELECT count(*) FROM consents), (SELECT count(*) FROM audit_events), (SELECT count(*) FROM pg_trigger WHERE NOT tgisinternal)"
```

Ожидаемые счётчики учебного дампа: 2 пользователя, 8 утверждений, 4 разрешения, 8 событий журнала, 6 триггеров. `diff` пустой: совпали данные, определения объектов, sequence и права `orta_app`.

Проверка приложением на отдельном порту, не вместо рабочей базы:

```bash
set -a; source .env; set +a
DATABASE_URL="${DATABASE_URL%/*}/orta_restore" APP_ENV=test \
  uvicorn app.main:app --host 127.0.0.1 --port 8001 --no-access-log
```

`GET /api/health` на порту 8001 должен вернуть `db: ok`. Пароль для входа — из того `.seed_*_secrets.env`, которым засеивали базу **до** дампа. В учебном дампе репозитория открытых паролей нет: в дампе только bcrypt-хэши и SHA-256 токенов.

Скрипт восстанавливает только в базу из `RESTORE_ALLOWED_DBS` (по умолчанию одна `orta_restore`) и в любом случае отказывается от `orta_gateway`, `orta_test` и `postgres`. `backup.sh` на время снимка и `pg_dump` держит `SHARE`-блокировку таблиц, чтобы между ними не зафиксировалась запись.

**Воскрешение согласий.** Восстановление старой копии возвращает базу в прошлое. Разрешение, отозванное после снимка, в копии снова становится действующим, а журнал теряет более поздние чтения. `orta_restore` — только изолированная проверка, её нельзя подставлять вместо рабочей базы. В production перед таким восстановлением нужна отдельная процедура повторного отзыва.

## Документы

- [docs/DB_SCHEMA.md](docs/DB_SCHEMA.md) — таблицы, ограничения, триггеры, транзакция отзыва и права `orta_app`
- [docs/PERFORMANCE.md](docs/PERFORMANCE.md) — индексы и `EXPLAIN (ANALYZE, BUFFERS)` на 300 208 строках журнала
- [docs/TEST_REPORT.md](docs/TEST_REPORT.md) — восемь обязательных тестов
- [docs/API_CONTRACT.md](docs/API_CONTRACT.md) — примеры запросов и ответов
- [docs/FRONTEND_INTEGRATION.md](docs/FRONTEND_INTEGRATION.md) — ограничения для будущего интерфейса
- [docs/openapi.json](docs/openapi.json) — выгруженная спецификация OpenAPI
- [docs/SPEC_ERRATA.md](docs/SPEC_ERRATA.md) — журнал расхождений ТЗ
- [docs/STAGE_LOG.md](docs/STAGE_LOG.md) — журнал этапов реализации
- [docs/AI_PROMPTS.md](docs/AI_PROMPTS.md) — как сверялась реализация с ТЗ
