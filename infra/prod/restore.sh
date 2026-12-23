#!/usr/bin/env bash
# Restore a backup made by backup.sh into a database.
#   ./restore.sh /var/backups/aslitotal/aslitotal-nightly-20270101T203000Z.dump [target_db]
# Default target is a scratch database "aslitotal_restore" so a drill never touches production.
# To restore production itself: stop api + worker first, then pass target "aslitotal" and
# set CONFIRM_PRODUCTION_RESTORE=yes.
set -euo pipefail
cd "$(dirname "$0")"
COMPOSE=${COMPOSE:-"docker compose -f docker-compose.yml"}
dump=${1:?usage: restore.sh <dump file> [target_db]}
target=${2:-aslitotal_restore}
[ -f "$dump" ] || { echo "no such file: $dump"; exit 1; }
if [ -f "$dump.sha256" ]; then (cd "$(dirname "$dump")" && sha256sum -c "$(basename "$dump").sha256"); fi
if [ "$target" = "aslitotal" ] && [ "${CONFIRM_PRODUCTION_RESTORE:-}" != "yes" ]; then
  echo "refusing to overwrite production without CONFIRM_PRODUCTION_RESTORE=yes"; exit 1
fi

psql() { $COMPOSE exec -T postgres sh -c "psql -v ON_ERROR_STOP=1 -U \"\$POSTGRES_USER\" -d postgres $*"; }
psql "-c 'DROP DATABASE IF EXISTS \"$target\" WITH (FORCE)'"
psql "-c 'CREATE DATABASE \"$target\"'"
$COMPOSE exec -T postgres sh -c "psql -U \"\$POSTGRES_USER\" -d \"$target\" -c 'CREATE EXTENSION IF NOT EXISTS vector'" >/dev/null
$COMPOSE exec -T postgres sh -c "pg_restore -U \"\$POSTGRES_USER\" -d \"$target\" --no-owner --exit-on-error" < "$dump"

# Sanity: the schema is at a known Alembic revision and core tables have rows.
$COMPOSE exec -T postgres sh -c "psql -U \"\$POSTGRES_USER\" -d \"$target\" -Atc \"select 'alembic='||version_num from alembic_version; select 'platforms='||count(*) from platforms; select 'products='||count(*) from products; select 'price_observations='||count(*) from price_observations;\""
echo "restored $dump into $target"
