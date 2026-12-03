#!/usr/bin/env bash
# Готовит отдельную базу для тестов: rental_test.
#
# По умолчанию база пересоздаётся с нуля: так прогон тестов всегда начинается
# с одного и того же состояния и не зависит от прошлых запусков.
#
# Использование:
#   ./backend/scripts/prepare_test_db.sh          # пересоздать и наполнить
#   ./backend/scripts/prepare_test_db.sh --keep   # только применить миграции
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
DB_CONTAINER="${DB_CONTAINER:-rental_db}"
DB_USER="${DB_USER:-rental}"
TEST_DB="${TEST_DB:-rental_test}"
MIGRATIONS_DIR="$ROOT_DIR/backend/migrations"

KEEP=0
[[ "${1:-}" == "--keep" ]] && KEEP=1

docker inspect -f '{{.State.Health.Status}}' "$DB_CONTAINER" >/dev/null 2>&1 || {
  echo "контейнер $DB_CONTAINER не запущен. Сначала: docker compose up -d db"; exit 1; }

if [[ $KEEP -eq 0 ]]; then
  echo "==> пересоздаю базу $TEST_DB"
  docker exec -i "$DB_CONTAINER" psql -U "$DB_USER" -d postgres -q -c \
    "DROP DATABASE IF EXISTS $TEST_DB WITH (FORCE);"
  docker exec -i "$DB_CONTAINER" psql -U "$DB_USER" -d postgres -q -c \
    "CREATE DATABASE $TEST_DB;"
else
  echo "==> создаю базу $TEST_DB, если её нет"
  docker exec -i "$DB_CONTAINER" psql -U "$DB_USER" -d postgres -q -c \
    "SELECT 1 FROM pg_database WHERE datname='$TEST_DB'" | grep -q 1 \
    || docker exec -i "$DB_CONTAINER" psql -U "$DB_USER" -d postgres -q -c "CREATE DATABASE $TEST_DB"
fi

echo "==> накатываю миграции"
for f in $(ls "$MIGRATIONS_DIR"/*.sql | sort); do
  echo "    $(basename "$f")"
  docker exec -i "$DB_CONTAINER" psql -U "$DB_USER" -d "$TEST_DB" -q -v ON_ERROR_STOP=1 < "$f"
done

echo "==> готово: база $TEST_DB наполнена"
