"""Create ``notification_queue`` durable producer/consumer table.

Revision ID: 0005_create_notification_queue
Revises: 0004_add_retention_policy
Create Date: 2026-05-06

Per ``docs/m2/notification_layer_contract.md`` §2.2 / §2.4:

- New ``notification_queue`` main hot-path table (PG durable queue
  replacement for the v3 Redis queue, drop-Redis form per
  ``production_tech_stack.md`` v4 §2.8).
- 4 indexes:

  - ``ix_notification_queue_status_next_retry`` — partial index on the
    pending hot path that backs ``SELECT ... FOR UPDATE SKIP LOCKED``
    worker claim.
  - ``ix_notification_queue_event_kind_enqueued`` — diagnostic /
    runbook index over the producer side.
  - ``uq_notification_queue_idempotency_key`` — UNIQUE that lets
    ``INSERT ... ON CONFLICT (idempotency_key) DO NOTHING`` dedup at
    DB layer.
  - ``ix_notification_queue_status_claimed`` — partial index on
    in-flight rows for stuck-claim diagnostics (per spec §4.6).

The existing ``notification_dlq`` table from migration ``0001`` is
**not** modified — it is reused as the dead-letter sink (per spec §2.3).

The migration is reversible: ``downgrade()`` drops the 4 indexes then
the table. No TimescaleDB hypertable / extension changes touched here,
so the standard storage migration roundtrip test in
``tests/integration/storage/test_migration_roundtrip.py`` covers this
revision automatically.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005_create_notification_queue"
down_revision: str | Sequence[str] | None = "0004_add_retention_policy"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "notification_queue",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("event_kind", sa.Text(), nullable=False),
        sa.Column("urgency", sa.Text(), nullable=False),
        sa.Column("channel", sa.Text(), nullable=False),
        sa.Column(
            "payload",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("idempotency_key", sa.Text(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "enqueued_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("next_retry_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "retry_count",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column("max_retry", sa.Integer(), nullable=False),
        sa.Column(
            "status",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'pending'"),
        ),
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("claimed_by", sa.Text(), nullable=True),
        sa.Column("last_error_class", sa.Text(), nullable=True),
        sa.Column("last_error_message", sa.Text(), nullable=True),
        sa.Column("last_attempted_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_notification_queue"),
    )
    op.execute(
        """
        CREATE INDEX ix_notification_queue_status_next_retry
            ON notification_queue (status, next_retry_at)
            WHERE status = 'pending';
        """,
    )
    op.execute(
        """
        CREATE INDEX ix_notification_queue_event_kind_enqueued
            ON notification_queue (event_kind, enqueued_at DESC);
        """,
    )
    op.execute(
        """
        CREATE UNIQUE INDEX uq_notification_queue_idempotency_key
            ON notification_queue (idempotency_key);
        """,
    )
    op.execute(
        """
        CREATE INDEX ix_notification_queue_status_claimed
            ON notification_queue (status, claimed_at)
            WHERE status = 'claimed';
        """,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_notification_queue_status_claimed",
        table_name="notification_queue",
    )
    op.drop_index(
        "uq_notification_queue_idempotency_key",
        table_name="notification_queue",
    )
    op.drop_index(
        "ix_notification_queue_event_kind_enqueued",
        table_name="notification_queue",
    )
    op.drop_index(
        "ix_notification_queue_status_next_retry",
        table_name="notification_queue",
    )
    op.drop_table("notification_queue")
