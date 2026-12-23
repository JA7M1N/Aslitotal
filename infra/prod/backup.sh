#!/usr/bin/env bash
# Nightly Postgres backup: compressed custom-format dump, kept 14 days locally, optionally copied
# off-box to S3-compatible storage (BACKUP_S3_URI, e.g. s3://aslitotal-backups/db).
# Cron (host): 30 20 * * *  /opt/aslitotal/infra/prod/backup.sh >> /var/log/aslitotal-backup.log 2>&1
# (20:30 UTC = 02:00 IST, a quiet time.)
set -euo pipefail
cd "$(dirname "$0")"
COMPOSE=${COMPOSE:-"docker compose -f docker-compose.yml"}
BACKUP_DIR=${BACKUP_DIR:-/var/backups/aslitotal}
KEEP_DAYS=${KEEP_DAYS:-14}
LABEL=${1:-nightly}
mkdir -p "$BACKUP_DIR"
stamp=$(date -u +%Y%m%dT%H%M%SZ)
name="aslitotal-${LABEL}-${stamp}.dump"

# Streamed out of the container, so no bind mount is needed; partial files are removed on failure.
trap 'rm -f "$BACKUP_DIR/$name.part"' EXIT
$COMPOSE exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" -d aslitotal -Fc -Z 6' > "$BACKUP_DIR/$name.part"
mv "$BACKUP_DIR/$name.part" "$BACKUP_DIR/$name"
size=$(stat -c %s "$BACKUP_DIR/$name")
[ "$size" -gt 1024 ] || { echo "backup too small ($size bytes)"; exit 1; }
sha256sum "$BACKUP_DIR/$name" > "$BACKUP_DIR/$name.sha256"
echo "$(date -u +%FT%TZ) wrote $BACKUP_DIR/$name ($size bytes)"

if [ -n "${BACKUP_S3_URI:-}" ]; then
  aws s3 cp --only-show-errors "$BACKUP_DIR/$name" "$BACKUP_S3_URI/$name"
  aws s3 cp --only-show-errors "$BACKUP_DIR/$name.sha256" "$BACKUP_S3_URI/$name.sha256"
fi

find "$BACKUP_DIR" -name 'aslitotal-*.dump*' -mtime +"$KEEP_DAYS" -delete
echo "$BACKUP_DIR/$name"
