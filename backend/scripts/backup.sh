#!/bin/sh
# Back up the database to backups/samity_khata-<UTC time>.dump (pg_dump custom format).
#
#   DATABASE_URL=postgresql://user:pass@host:5432/db sh scripts/backup.sh
#
# Keeps the newest $KEEP dumps (default 14). Run it nightly (cron, or a Render
# cron job) and copy backups/ off the server (S3, Google Drive, Backblaze).
set -eu

: "${DATABASE_URL:?set DATABASE_URL (postgresql://user:pass@host:port/db)}"
KEEP="${KEEP:-14}"
DIR="${BACKUP_DIR:-backups}"
mkdir -p "$DIR"

FILE="$DIR/samity_khata-$(date -u +%Y%m%dT%H%M%SZ).dump"
pg_dump --format=custom --no-owner --no-privileges --dbname="$DATABASE_URL" --file="$FILE"
echo "wrote $FILE ($(du -h "$FILE" | cut -f1))"

# Delete all but the newest $KEEP dumps.
ls -1t "$DIR"/samity_khata-*.dump | tail -n +"$((KEEP + 1))" | xargs -r rm --
