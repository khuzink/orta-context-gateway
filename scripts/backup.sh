#!/usr/bin/env bash
# scripts/backup.sh [БД] [файл-дампа]   по умолчанию: orta_gateway → backup/orta_gateway.dump
set -euo pipefail
cd "$(dirname "$0")/.."
DB=${1:-orta_gateway}; OUT=${2:-backup/$DB.dump}
mkdir -p backup "$(dirname "$OUT")"
docker compose exec -T db psql -U orta_admin -d "$DB" -qAtX -f - < scripts/snapshot_v2.sql > backup/snap_before_dump.txt
docker compose exec -T db pg_dump -U orta_admin -d "$DB" -Fc --no-owner > "$OUT"
test -s "$OUT" && echo "OK: $OUT ($(wc -c < "$OUT") байт); снимок: backup/snap_before_dump.txt"
