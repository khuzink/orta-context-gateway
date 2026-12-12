#!/usr/bin/env bash
# Creates .env (FastAPI / orta_app only) and .env.admin (migrations, seed, backup, Docker).
set -euo pipefail
cd "$(dirname "$0")/.."

split_legacy() {
  echo "разделяю существующий .env на runtime (.env) и admin (.env.admin)"
  grep -E '^(DATABASE_URL|TEST_DATABASE_URL|JWT_SECRET|JWT_TTL_MINUTES|APP_ENV|ENABLE_TEST_FAULT_INJECTION|MAX_TEST_DELAY_MS)=' .env > .env.runtime.new
  grep -E '^(POSTGRES_DB|POSTGRES_USER|POSTGRES_PASSWORD|APP_DB_PASSWORD|ADMIN_DATABASE_URL|TEST_ADMIN_DATABASE_URL|RESET_ALLOWED_DBS)=' .env > .env.admin
  mv .env.runtime.new .env
  chmod 600 .env .env.admin
  echo "готово: .env без секретов orta_admin, .env.admin для миграций и Docker"
}

if [[ -f .env && -f .env.admin ]]; then
  echo ".env и .env.admin уже существуют — не трогаю"
  exit 0
fi

if [[ -f .env && ! -f .env.admin ]] && grep -q '^ADMIN_DATABASE_URL=' .env; then
  split_legacy
  exit 0
fi

if [[ -f .env || -f .env.admin ]]; then
  echo "найден только один из файлов .env / .env.admin и это не старый общий .env — не перезаписываю" >&2
  exit 1
fi

PGPASS=$(openssl rand -hex 16)
APPPASS=$(openssl rand -hex 16)
JWT=$(openssl rand -hex 32)
sed -e "s|orta_app:__GENERATED__@|orta_app:${APPPASS}@|g" \
    -e "s|JWT_SECRET=__GENERATED__|JWT_SECRET=${JWT}|" \
    .env.example > .env
sed -e "s|POSTGRES_PASSWORD=__GENERATED__|POSTGRES_PASSWORD=${PGPASS}|" \
    -e "s|APP_DB_PASSWORD=__GENERATED__|APP_DB_PASSWORD=${APPPASS}|" \
    -e "s|orta_admin:__GENERATED__@|orta_admin:${PGPASS}@|g" \
    .env.admin.example > .env.admin
chmod 600 .env .env.admin
echo ".env (runtime) и .env.admin созданы; секреты в git не попадают"
