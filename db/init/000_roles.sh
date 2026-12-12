#!/usr/bin/env bash
set -euo pipefail
psql -v ON_ERROR_STOP=1 -v app_password="$APP_DB_PASSWORD" -v dbname="$POSTGRES_DB" \
     --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'SQL'
CREATE ROLE orta_app LOGIN PASSWORD :'app_password'
    NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION;
GRANT CONNECT ON DATABASE :"dbname" TO orta_app;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO orta_app;

-- тестовая БД: те же роли и права (миграции и seed накатывает фикстура pytest)
CREATE DATABASE orta_test;
GRANT CONNECT ON DATABASE orta_test TO orta_app;
\connect orta_test
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO orta_app;
SQL
