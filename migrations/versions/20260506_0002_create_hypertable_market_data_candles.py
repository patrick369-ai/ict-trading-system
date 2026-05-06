"""Convert ``market_data_candles`` into a TimescaleDB hypertable.

Revision ID: 0002_create_hypertable_market_data_candles
Revises: 0001_init_extensions_and_schema
Create Date: 2026-05-06

Per ``docs/m2/storage_layer_contract.md`` §4.4. Downgrade is a designed
no-op: TimescaleDB has no "drop hypertable" operation; ``0001`` already
drops the underlying table on downgrade, which removes hypertable
metadata as well.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0002_create_hypertable_market_data_candles"
down_revision: str | Sequence[str] | None = "0001_init_extensions_and_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        "SELECT create_hypertable("
        "  'market_data_candles', "
        "  'ts_utc', "
        "  chunk_time_interval => INTERVAL '7 days', "
        "  if_not_exists => TRUE"
        ");",
    )


def downgrade() -> None:
    # Hypertable conversion is undone by 0001's drop_table; intentional no-op.
    pass
