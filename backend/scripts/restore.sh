#!/bin/sh
# Restore a dump made by backup.sh into an EMPTY database.
#
#   DATABASE_URL=postgresql://user:pass@host:5432/restore_test sh scripts/restore.sh backups/samity_khata-....dump
#
# Restore into a scratch database first and check it (see docs/RUNBOOK.md,
# "Restore drill") before ever pointing it at production.
set -eu

: "${DATABASE_URL:?set DATABASE_URL to the database to restore into}"
DUMP="${1:?usage: restore.sh <file.dump>}"

# pgvector must exist before the tables that use it.
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -c "CREATE EXTENSION IF NOT EXISTS vector"
pg_restore --no-owner --no-privileges --exit-on-error --dbname="$DATABASE_URL" "$DUMP"

echo "restored $DUMP; row counts:"
psql "$DATABASE_URL" -c "SELECT 'samities' t, count(*) FROM samities UNION ALL SELECT 'members', count(*) FROM members UNION ALL SELECT 'transactions', count(*) FROM transactions UNION ALL SELECT 'loans', count(*) FROM loans"
