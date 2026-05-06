#!/usr/bin/env bash
# Local PostgreSQL 16 + TimescaleDB + pgvector bootstrap for the ICT trader
# storage layer. Per docs/m2/storage_layer_contract.md §5.3 / §10.3:
#
#   1. require POSTGRES_PASSWORD env var
#   2. start docker compose (timescale/timescaledb-ha:pg16)
#   3. wait until the container reports pg_isready
#   4. run `alembic upgrade head` against the freshly started instance
#   5. smoke-check: timescaledb + vector extensions + market_data_candles
#      registered as a hypertable
#
# Any failure aborts the script via `set -euo pipefail` so partial state
# never silently passes review.
#
# Usage:
#   POSTGRES_PASSWORD=... bash scripts/setup_local_pg.sh
#
# Optional env knobs:
#   ICT_PG_HOST_PORT       Host port to publish PG on (default 5432;
#                          mirrors docker/postgres-compose.yaml).
#   ICT_PG_WAIT_SECONDS    Max seconds to wait for pg_isready (default 60).

set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
COMPOSE_FILE="$ROOT/docker/postgres-compose.yaml"
PG_HOST_PORT="${ICT_PG_HOST_PORT:-5432}"
WAIT_SECONDS="${ICT_PG_WAIT_SECONDS:-60}"

cd "$ROOT"

if [ -z "${POSTGRES_PASSWORD:-}" ]; then
    echo "error: POSTGRES_PASSWORD env var is required" >&2
    echo "       see docs/m2/storage_layer_contract.md §9.2 / .env.example" >&2
    exit 1
fi

if ! command -v docker >/dev/null 2>&1; then
    echo "error: docker CLI not found on PATH" >&2
    exit 1
fi

if [ ! -f "$COMPOSE_FILE" ]; then
    echo "error: compose file not found at $COMPOSE_FILE" >&2
    exit 1
fi

echo "==> starting timescaledb-ha:pg16 via docker compose"
docker compose -f "$COMPOSE_FILE" up -d

echo "==> waiting up to ${WAIT_SECONDS}s for postgres pg_isready"
attempts=0
until docker compose -f "$COMPOSE_FILE" exec -T postgres \
        pg_isready -U ict_trader -d ict_trader >/dev/null 2>&1; do
    attempts=$((attempts + 1))
    if [ "$attempts" -ge "$WAIT_SECONDS" ]; then
        echo "error: postgres did not become ready within ${WAIT_SECONDS}s" >&2
        docker compose -f "$COMPOSE_FILE" logs --tail=50 postgres >&2 || true
        exit 1
    fi
    sleep 1
done
echo "    pg_isready after ${attempts}s"

# pg_isready returns OK while the timescaledb-ha image is still
# completing extension setup; the first init pass briefly bounces the
# server, which surfaces to clients as ``ConnectionResetError``. Confirm
# we can complete a real ``SELECT 1`` over the published TCP port before
# handing off to alembic.
echo "==> confirming TCP SELECT 1 round-trip via psql"
attempts=0
until docker compose -f "$COMPOSE_FILE" exec -T postgres \
        psql -h localhost -U ict_trader -d ict_trader -tA -c "SELECT 1;" \
        >/dev/null 2>&1; do
    attempts=$((attempts + 1))
    if [ "$attempts" -ge "$WAIT_SECONDS" ]; then
        echo "error: postgres did not accept SELECT 1 within ${WAIT_SECONDS}s" >&2
        docker compose -f "$COMPOSE_FILE" logs --tail=50 postgres >&2 || true
        exit 1
    fi
    sleep 1
done
echo "    accepting queries after ${attempts}s"

# A1 defect workaround (see issue [INN-140] final comment): four
# revision identifiers in migrations/versions/ exceed 32 characters
# (e.g. ``0002_create_hypertable_market_data_candles`` is 43 chars),
# but Alembic 1.18.x hardcodes ``alembic_version.version_num`` as
# ``String(32)`` and the ``configure(version_table_column_type=…)``
# parameter is not yet exposed in the runtime API. Pre-creating the
# version table with ``VARCHAR(64)`` lets Alembic's
# ``checkfirst=True`` create() find the wider table and fall through
# untouched. Track via the upstream A1 fix (rename revisions to ≤32
# chars or land an alembic upgrade); remove this block once that's done.
echo "==> ensuring alembic_version table accepts revision IDs >32 chars"
docker compose -f "$COMPOSE_FILE" exec -T postgres \
    psql -U ict_trader -d ict_trader -v ON_ERROR_STOP=1 -c \
    "CREATE TABLE IF NOT EXISTS alembic_version (
         version_num VARCHAR(64) NOT NULL
             CONSTRAINT alembic_version_pkc PRIMARY KEY
     );" >/dev/null

echo "==> running alembic upgrade head"
DATABASE_URL="postgresql+asyncpg://ict_trader:${POSTGRES_PASSWORD}@localhost:${PG_HOST_PORT}/ict_trader" \
    alembic -c "$ROOT/migrations/alembic.ini" upgrade head

echo "==> smoke check: extensions + hypertable presence"
ext_output="$(
    docker compose -f "$COMPOSE_FILE" exec -T postgres \
        psql -U ict_trader -d ict_trader -tA -c \
        "SELECT extname FROM pg_extension WHERE extname IN ('timescaledb', 'vector') ORDER BY extname;"
)"
echo "    extensions: $(echo "$ext_output" | tr '\n' ' ')"
if ! echo "$ext_output" | grep -qx "timescaledb"; then
    echo "error: timescaledb extension is missing" >&2
    exit 1
fi
if ! echo "$ext_output" | grep -qx "vector"; then
    echo "error: vector extension is missing" >&2
    exit 1
fi

hypertable_output="$(
    docker compose -f "$COMPOSE_FILE" exec -T postgres \
        psql -U ict_trader -d ict_trader -tA -c \
        "SELECT hypertable_name FROM timescaledb_information.hypertables;"
)"
echo "    hypertables: $(echo "$hypertable_output" | tr '\n' ' ')"
if ! echo "$hypertable_output" | grep -qx "market_data_candles"; then
    echo "error: market_data_candles hypertable not registered" >&2
    exit 1
fi

echo "setup_local_pg: OK"
