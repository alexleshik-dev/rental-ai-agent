#!/usr/bin/env bash
# Пересоздаёт базу с нуля и применяет миграции по порядку.
# Использование:
#   ./backend/scripts/reset_db.sh          # пересоздать и засеять
#   ./backend/scripts/reset_db.sh --keep   # только применить миграции, не удаляя базу
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
DB_CONTAINER="${DB_CONTAINER:-rental_db}"
DB_USER="${DB_USER:-rental}"
DB_NAME="${DB_NAME:-rental}"
MIGRATIONS_DIR="$ROOT_DIR/backend/migrations"

KEEP=0
[[ "${1:-}" == "--keep" ]] && KEEP=1

echo "==> контейнер $DB_CONTAINER"
docker inspect -f '{{.State.Health.Status}}' "$DB_CONTAINER" >/dev/null 2>&1 || {
  echo "контейнер $DB_CONTAINER не запущен. Сначала: docker compose up -d db"; exit 1; }

if [[ $KEEP -eq 0 ]]; then
  echo "==> удаляю схему public и создаю заново"
  docker exec -i "$DB_CONTAINER" psql -U "$DB_USER" -d "$DB_NAME" -q \
    -c "DROP SCHEMA public CASCADE; CREATE SCHEMA public;"
fi

echo "==> применяю миграции"
for f in $(ls "$MIGRATIONS_DIR"/*.sql | sort); do
  echo "    $(basename "$f")"
  docker exec -i "$DB_CONTAINER" psql -U "$DB_USER" -d "$DB_NAME" -q -v ON_ERROR_STOP=1 < "$f"
done

echo "==> состояние"
docker exec "$DB_CONTAINER" psql -U "$DB_USER" -d "$DB_NAME" -c "
SELECT
  (SELECT count(*) FROM rental_properties) AS объектов,
  (SELECT count(*) FROM rental_units)      AS номеров,
  (SELECT count(*) FROM rental_unit_rates) AS тарифов,
  (SELECT count(*) FROM bookings)          AS броней,
  (SELECT count(*) FROM canonical_assistant_knowledge_entries) AS вопросов_в_базе;"
echo "==> готово"
