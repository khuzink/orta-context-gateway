# Чек-лист защиты ORTA Context Gateway · 19.12.2026

[Протокол Mac](MANUAL_ACCEPTANCE_2026-12-19.md) · [Тесты](TEST_REPORT.md) · [Реальные задания Cursor](AI_PROMPTS.md) · [Запуск](../README.md)

## Готовность

- [x] Развёртывание с нуля, миграции 001–004 и вход владельца.
- [x] Создание, правка и архивирование. Форма сохранила ввод при недоступном сервере.
- [x] После рестарта Uvicorn список и SQL показывают прежнюю редакцию.
- [x] Выбор одной записи, два чтения, отзыв и отдельная выдача с отказом после отзыва.
- [x] Ручной T4 в orta_test и последовательный повтор отзыва. Параллельные запросы проверены в CI.
- [x] Свой дамп восстановлен в отдельную БД. Контрольные снимки совпали.
- [ ] Подтвердить адрес окна с историей на 8001 и подключение этого сервера к orta_restore. На кадре Safari порт скрыт.
- [ ] Провести очный показ, объяснить составные ключи, транзакцию и исправление R-01.

## Показ T4 на подготовленном стенде

Работать из корня проекта с активированной .venv. Запустить БД по README. Использовать только локальную тестовую базу. Остановить обычный Uvicorn на порту 8000. Не запускать pytest параллельно. Для уже настроенной базы с действующим .seed_test_secrets.env сразу перейти к запуску сервера.

Для пустой тестовой базы предварительно проверить, что TEST_DATABASE_URL из .env и TEST_ADMIN_DATABASE_URL из .env.admin ведут в одну локальную orta_test. Не показывать значения на экране. Выполнить один раз в Bash.

```bash
(
  set -eu
  set -a
  source .env.admin
  set +a
  [[ "${TEST_ADMIN_DATABASE_URL##*/}" == "orta_test" ]] || exit 1
  ADMIN_DATABASE_URL="$TEST_ADMIN_DATABASE_URL" python -m scripts.migrate
  APP_ENV=test ADMIN_DATABASE_URL="$TEST_ADMIN_DATABASE_URL" python -m app.seed --secrets-file .seed_test_secrets.env >/dev/null
)
```

В первом терминале запустить тестовый сервер и дождаться готовности.

```bash
./scripts/run_app_test.sh
```

Во втором терминале проверить, что health показывает db=ok и fault_injection=true. Скрипт добавит синтетические записи в тестовую БД и сверит ответы API с SQL.

```bash
curl -fsS http://127.0.0.1:8000/api/health
python scripts/ORTA_demo_rollback.py
```

[Ожидаемая последовательность на примере прогона](evidence/manual-2026-12-19/rollback.txt). После показа остановить тестовый сервер и вернуть обычный запуск по README. Не включать имитацию сбоя на основной базе.

## Показ T8 без повторной перезаписи копии

Если копия уже есть, не запускать restore.sh повторно. Он удаляет и создаёт базу назначения заново. В отдельном чистом терминале без административных переменных, из корня проекта с активированной .venv запустить приложение на существующей локальной копии.

```bash
(
  set -eu
  set -a
  source .env
  set +a
  [[ "${TEST_DATABASE_URL##*/}" == "orta_test" ]] || exit 1
  export DATABASE_URL="${TEST_DATABASE_URL%/*}/orta_restore"
  export APP_ENV=test ENABLE_TEST_FAULT_INJECTION=false
  python -c 'import os, psycopg
with psycopg.connect(os.environ["DATABASE_URL"]) as db:
    name = db.execute("SELECT current_database()").fetchone()[0]
    print(name)
    if name != "orta_restore":
        raise SystemExit(1)'
  uvicorn app.main:app --host 127.0.0.1 --port 8001 --no-access-log
)
```

Сверить имя БД в терминале и открыть http://127.0.0.1:8001/ в новом окне. Войти с учётными данными исходного учебного владельца, открыть историю и показать полный адрес. Один ответ health не указывает имя БД. Остановить процесс после показа.
