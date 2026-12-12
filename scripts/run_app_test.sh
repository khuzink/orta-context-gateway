#!/usr/bin/env bash
# Ручная демонстрация: APP_ENV=test, fault injection, БД orta_test.
# Подхватывает только runtime-.env и снимает admin-переменные, если они были в оболочке.
set -euo pipefail
cd "$(dirname "$0")/.."
if [ -f .env ]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
fi
exec env \
  -u ADMIN_DATABASE_URL \
  -u TEST_ADMIN_DATABASE_URL \
  -u POSTGRES_PASSWORD \
  -u APP_DB_PASSWORD \
  APP_ENV=test \
  ENABLE_TEST_FAULT_INJECTION=true \
  DATABASE_URL="${TEST_DATABASE_URL:?TEST_DATABASE_URL is required}" \
  uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
