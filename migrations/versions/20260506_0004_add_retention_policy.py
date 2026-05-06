"""Add 5-year retention policy on ``market_data_candles``.

Revision ID: 0004_add_retention_policy
Revises: 0003_add_compression_policy
Create Date: 2026-05-06

Per ``docs/m2/storage_layer_contract.md`` §4.5.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0004_add_retention_policy"
down_revision: str | Sequence[str] | None = "0003_add_compression_policy"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        "SELECT add_retention_policy("
        "  'market_data_candles', "
        "  INTERVAL '5 years', "
        "  if_not_exists => TRUE"
        ");",
    )


def downgrade() -> None:
    op.execute(
        "SELECT remove_retention_policy('market_data_candles', if_exists => TRUE);",
    )
