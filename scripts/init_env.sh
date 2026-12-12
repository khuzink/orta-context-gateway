#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f .env ] && { echo ".env уже существует — не трогаю"; exit 0; }
PGPASS=$(openssl rand -hex 16)
APPPASS=$(openssl rand -hex 16)
JWT=$(openssl rand -hex 32)
sed -e "s|POSTGRES_PASSWORD=__GENERATED__|POSTGRES_PASSWORD=$PGPASS|" \
    -e "s|APP_DB_PASSWORD=__GENERATED__|APP_DB_PASSWORD=$APPPASS|" \
    -e "s|orta_admin:__GENERATED__@|orta_admin:$PGPASS@|g" \
    -e "s|orta_app:__GENERATED__@|orta_app:$APPPASS@|g" \
    -e "s|JWT_SECRET=__GENERATED__|JWT_SECRET=$JWT|" .env.example > .env
chmod 600 .env
echo ".env создан (секреты сгенерированы локально, в git не попадают)"
