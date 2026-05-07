#!/usr/bin/env bash
# Wrapper for pg_restore + alembic head verification.
#
# Per docs/m2/storage_layer_contract.md §6.3 (storage spec) and the
# systemd_and_paper_live_acceptance_contract.md §10.2 cross-spec drift
# (storage spec referenced this wrapper without locking its path; SD1 EXEC
# introduces it here).
#
# Two responsibilities, in order:
#   1. pg_restore --clean --if-exists --no-owner --no-privileges <dump>
#   2. (post-restore) `alembic current` so the operator confirms the
#      restored DB head matches the deployed migration tree.
#
# Usage (as the service user, with POSTGRES_PASSWORD exported):
#   POSTGRES_PASSWORD=... bash scripts/db_restore.sh /path/to/ict_trader_YYYYMMDD_HHMMSS.dump
#
# Optional env knobs (mirror db_backup.sh for symmetry):
#   ICT_PG_HOST_PORT  Host port PG is listening on (default 5432).
#   PG_BACKUP_HOST    Override hostname (default localhost).

set -euo pipefail

if [ "$#" -ne 1 ]; then
    echo "usage: $0 <path-to-dump>" >&2
    exit 2
fi

DUMP_PATH="$1"

if [ -z "${POSTGRES_PASSWORD:-}" ]; then
    echo "error: POSTGRES_PASSWORD env var is required" >&2
    exit 1
fi

if [ ! -f "$DUMP_PATH" ]; then
    echo "error: dump file not found: $DUMP_PATH" >&2
    exit 1
fi

if ! command -v pg_restore >/dev/null 2>&1; then
    echo "error: pg_restore not found on PATH (install postgresql-client)" >&2
    exit 1
fi

PG_HOST="${PG_BACKUP_HOST:-localhost}"
PG_PORT="${ICT_PG_HOST_PORT:-5432}"

echo "==> pg_restore $DUMP_PATH -> ${PG_HOST}:${PG_PORT}/ict_trader"
PGPASSWORD="$POSTGRES_PASSWORD" pg_restore \
    --host="$PG_HOST" \
    --port="$PG_PORT" \
    --username=ict_trader \
    --dbname=ict_trader \
    --clean \
    --if-exists \
    --no-owner \
    --no-privileges \
    --jobs=4 \
    "$DUMP_PATH"

# Per storage spec §6.3 the operator must verify the alembic head after
# every restore. We do not auto-upgrade — divergence is an explicit
# operator decision (the dump may be older than the deployed code).
if command -v alembic >/dev/null 2>&1; then
    echo "==> alembic current (verify head)"
    alembic current
else
    echo "warning: alembic not on PATH; run 'alembic current' manually under the venv to verify head" >&2
fi

echo "restored: $DUMP_PATH"
