#!/usr/bin/env bash
# scripts/restore.sh ДАМП [БД-назначения]   по умолчанию: orta_restore
# Target must be on RESTORE_ALLOWED_DBS (default: orta_restore). orta_gateway and orta_test are never accepted.
set -euo pipefail
cd "$(dirname "$0")/.."
# Compose interpolation stays inside this process. The parent shell is unchanged.
if [[ -z "${POSTGRES_USER:-}" && -f .env.admin ]]; then
  set -a
  # shellcheck disable=SC1091
  source .env.admin
  set +a
fi
DUMP=${1:?usage: restore.sh ДАМП [БД]}; TARGET=${2:-orta_restore}
if [[ ! "$TARGET" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]]; then
  echo "отказ: имя БД должно быть идентификатором"
  exit 2
fi
case "$TARGET" in
  orta_gateway|orta_test|postgres)
    echo "отказ: восстанавливать в $TARGET нельзя"
    exit 2
    ;;
esac
ALLOWED="${RESTORE_ALLOWED_DBS:-orta_restore}"
ok=0
IFS=',' read -ra NAMES <<< "$ALLOWED"
for name in "${NAMES[@]}"; do
  name="${name#"${name%%[![:space:]]*}"}"
  name="${name%"${name##*[![:space:]]}"}"
  if [[ "$TARGET" == "$name" ]]; then
    ok=1
  fi
done
if [[ "$ok" -ne 1 ]]; then
  echo "отказ: цель должна входить в RESTORE_ALLOWED_DBS (по умолчанию только orta_restore)"
  exit 2
fi
docker compose exec -T db psql -U orta_admin -d postgres -v ON_ERROR_STOP=1 \
  -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '$TARGET' AND pid <> pg_backend_pid();" \
  -c "DROP DATABASE IF EXISTS \"$TARGET\"" \
  -c "CREATE DATABASE \"$TARGET\""
docker compose exec -T db pg_restore -U orta_admin -d "$TARGET" --no-owner --exit-on-error < "$DUMP"
mkdir -p backup
docker compose exec -T db psql -U orta_admin -d "$TARGET" -qAtX -f - < scripts/snapshot_v2.sql > backup/snap_restore.txt
echo "восстановлено в $TARGET; снимок: backup/snap_restore.txt"
