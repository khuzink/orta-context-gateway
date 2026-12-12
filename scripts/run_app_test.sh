#!/usr/bin/env bash
# Ручная демонстрация тестов 3–6: APP_ENV=test, fault injection включён, БД orta_test.
set -euo pipefail
cd "$(dirname "$0")/.."
if [ -f .env ]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
fi
exec env APP_ENV=test ENABLE_TEST_FAULT_INJECTION=true \
  DATABASE_URL="${TEST_DATABASE_URL:?TEST_DATABASE_URL is required}" \
  uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
