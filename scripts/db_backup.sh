#!/usr/bin/env bash
# Nightly PostgreSQL full backup via pg_dump --format=custom.
#
# Per docs/m2/storage_layer_contract.md §6.1 / §6.2 / §10.3:
#
#   - Uses the custom format so pg_restore --jobs / --list works on the
#     resulting .dump file.
#   - Retention is 7 days; older artifacts are deleted after a successful
#     dump (the dump must succeed first; we never prune on a failed run).
#   - Driven by an independent cron entry per spec §6.2 — this script does
#     NOT touch ~/InnerCircleTrader/HANDOFF/nightly_backup.sh.
#
# Usage:
#   POSTGRES_PASSWORD=... bash scripts/db_backup.sh
#
# Optional env knobs:
#   ICT_PG_HOST_PORT  Host port PG is listening on (default 5432).
#   PG_BACKUP_DIR     Output directory (default <repo>/data/pg_backups).
#   PG_BACKUP_HOST    Override hostname (default localhost).

set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
TS="$(date -u +%Y%m%d_%H%M%S)"

if [ -z "${POSTGRES_PASSWORD:-}" ]; then
    echo "error: POSTGRES_PASSWORD env var is required" >&2
    exit 1
fi

if ! command -v pg_dump >/dev/null 2>&1; then
    echo "error: pg_dump not found on PATH (install postgresql-client)" >&2
    exit 1
fi

BACKUP_DIR="${PG_BACKUP_DIR:-$ROOT/data/pg_backups}"
PG_HOST="${PG_BACKUP_HOST:-localhost}"
PG_PORT="${ICT_PG_HOST_PORT:-5432}"
mkdir -p "$BACKUP_DIR"

DEST="$BACKUP_DIR/ict_trader_${TS}.dump"

echo "==> pg_dump --format=custom -> $DEST"
PGPASSWORD="$POSTGRES_PASSWORD" pg_dump \
    --host="$PG_HOST" \
    --port="$PG_PORT" \
    --username=ict_trader \
    --dbname=ict_trader \
    --format=custom \
    --compress=9 \
    --no-owner \
    --no-privileges \
    --file="$DEST"

# Retention: 7 days. Only prune AFTER a successful dump so a transient
# failure does not erode the existing backup history.
echo "==> retention: deleting dumps older than 7 days under $BACKUP_DIR"
find "$BACKUP_DIR" -maxdepth 1 -name 'ict_trader_*.dump' -mtime +7 -print -delete || true

echo "backed up: $DEST"
