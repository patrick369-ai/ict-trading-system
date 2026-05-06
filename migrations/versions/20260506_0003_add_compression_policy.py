"""Enable TimescaleDB compression on ``market_data_candles`` + add policy.

Revision ID: 0003_add_compression_policy
Revises: 0002_create_hypertable_market_data_candles
Create Date: 2026-05-06

Per ``docs/m2/storage_layer_contract.md`` §4.5. Compression segments by
``(symbol, timeframe, source_id)`` and orders by ``ts_utc DESC`` (the
typical query order for replay / backtests). Compression policy fires
after 7 days of chunk age.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0003_add_compression_policy"
down_revision: str | Sequence[str] | None = "0002_create_hypertable_market_data_candles"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE market_data_candles SET ("
        "  timescaledb.compress, "
        "  timescaledb.compress_segmentby = 'symbol, timeframe, source_id', "
        "  timescaledb.compress_orderby = 'ts_utc DESC'"
        ");",
    )
    op.execute(
        "SELECT add_compression_policy("
        "  'market_data_candles', "
        "  INTERVAL '7 days', "
        "  if_not_exists => TRUE"
        ");",
    )


def downgrade() -> None:
    op.execute(
        "SELECT remove_compression_policy('market_data_candles', if_exists => TRUE);",
    )
    op.execute(
        "ALTER TABLE market_data_candles SET (timescaledb.compress = false);",
    )
