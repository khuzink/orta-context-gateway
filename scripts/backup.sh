#!/usr/bin/env bash
# scripts/backup.sh [БД] [файл-дампа]   по умолчанию: orta_gateway → backup/orta_gateway.dump
# Snapshot and pg_dump run while SHARE locks block writers, so the two cannot diverge.
set -euo pipefail
cd "$(dirname "$0")/.."
DB=${1:-orta_gateway}; OUT=${2:-backup/$DB.dump}
mkdir -p backup "$(dirname "$OUT")"
if [[ -z "${ADMIN_DATABASE_URL:-}" && -f .env.admin ]]; then
  set -a
  # shellcheck disable=SC1091
  source .env.admin
  set +a
fi
if [[ -z "${ADMIN_DATABASE_URL:-}" ]]; then
  echo "отказ: ADMIN_DATABASE_URL нужен для согласованной блокировки перед дампом" >&2
  exit 2
fi
export BACKUP_ADMIN_URL="${ADMIN_DATABASE_URL%/*}/$DB"
LOCK_DIR=$(mktemp -d)
export LOCK_READY="$LOCK_DIR/ready"
export LOCK_RELEASE="$LOCK_DIR/release"
PY=python3
if [[ -x .venv/bin/python ]]; then PY=.venv/bin/python; fi
"$PY" - <<'PY' &
import os, sys, time
import psycopg
url = os.environ["BACKUP_ADMIN_URL"]
ready = os.environ["LOCK_READY"]
release = os.environ["LOCK_RELEASE"]
conn = psycopg.connect(url, autocommit=False)
try:
    conn.execute("SET lock_timeout = '5s'")
    conn.execute(
        "LOCK TABLE users, claims, consents, consent_claims, audit_events, schema_migrations IN SHARE MODE"
    )
except Exception as exc:
    print(f"отказ: не удалось заблокировать таблицы для согласованного снимка: {exc}", file=sys.stderr)
    sys.exit(3)
open(ready, "w", encoding="utf-8").write("ready\n")
while not os.path.exists(release):
    time.sleep(0.05)
conn.commit()
PY
LOCK_PID=$!
for _ in $(seq 1 100); do
  [[ -f "$LOCK_READY" ]] && break
  if ! kill -0 "$LOCK_PID" 2>/dev/null; then
    wait "$LOCK_PID" || true
    rm -rf "$LOCK_DIR"
    exit 3
  fi
  sleep 0.05
done
if [[ ! -f "$LOCK_READY" ]]; then
  echo "отказ: блокировка не получена" >&2
  kill "$LOCK_PID" 2>/dev/null || true
  rm -rf "$LOCK_DIR"
  exit 3
fi
cleanup() {
  touch "$LOCK_RELEASE"
  wait "$LOCK_PID" || true
  rm -rf "$LOCK_DIR"
}
trap cleanup EXIT
docker compose exec -T db psql -U orta_admin -d "$DB" -qAtX -f - < scripts/snapshot_v2.sql > backup/snap_before_dump.txt
docker compose exec -T db pg_dump -U orta_admin -d "$DB" -Fc --no-owner > "$OUT"
test -s "$OUT" && echo "OK: $OUT ($(wc -c < "$OUT") байт); снимок: backup/snap_before_dump.txt"
