"""Init extensions + schema (6 tables).

Revision ID: 0001_init_extensions_and_schema
Revises:
Create Date: 2026-05-06

Per ``docs/m2/storage_layer_contract.md`` §4.3:

- Enables ``timescaledb`` + ``vector`` extensions.
- Creates the 6 v0 tables (``market_data_candles`` + 5 OLTP tables).
- ``market_data_candles`` is a plain PG table here; the hypertable
  transformation is applied by migration ``0002``.
- ``scheduler_jobstore`` is intentionally not declared (managed by
  APScheduler at startup, per spec §2.2).

Downgrade reverses everything in opposite dependency order.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_init_extensions_and_schema"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS timescaledb;")
    op.execute("CREATE EXTENSION IF NOT EXISTS vector;")

    op.create_table(
        "market_data_candles",
        sa.Column("symbol", sa.String(), nullable=False),
        sa.Column("timeframe", sa.String(), nullable=False),
        sa.Column("ts_utc", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source_id", sa.String(), nullable=False),
        sa.Column("open", sa.Numeric(20, 8), nullable=False),
        sa.Column("high", sa.Numeric(20, 8), nullable=False),
        sa.Column("low", sa.Numeric(20, 8), nullable=False),
        sa.Column("close", sa.Numeric(20, 8), nullable=False),
        sa.Column("volume", sa.Numeric(20, 8), nullable=True),
        sa.Column("dataset_id", sa.String(), nullable=True),
        sa.Column(
            "inserted_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.PrimaryKeyConstraint(
            "symbol",
            "timeframe",
            "ts_utc",
            "source_id",
            name="pk_market_data_candles",
        ),
    )

    op.create_table(
        "trade_history",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "order_intent_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column("symbol", sa.String(), nullable=False),
        sa.Column("side", sa.String(), nullable=False),
        sa.Column("intent_phase", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("exit_reason", sa.String(), nullable=True),
        sa.Column("triggered_by", postgresql.JSONB(), nullable=True),
        sa.Column("reported_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("filled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("filled_quantity", sa.Numeric(20, 8), nullable=True),
        sa.Column("avg_fill_price", sa.Numeric(20, 8), nullable=True),
        sa.Column("fees", sa.Numeric(20, 8), nullable=True),
        sa.Column("slippage", sa.Numeric(20, 8), nullable=True),
        sa.Column(
            "rejection_reasons",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("raw_ref", postgresql.JSONB(), nullable=True),
        sa.Column(
            "inserted_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.PrimaryKeyConstraint("id", name="pk_trade_history"),
    )
    op.create_index(
        "ix_trade_history_order_intent_id",
        "trade_history",
        ["order_intent_id"],
    )
    op.create_index(
        "ix_trade_history_symbol_reported_at",
        "trade_history",
        ["symbol", "reported_at"],
    )
    op.create_index(
        "ix_trade_history_reported_at",
        "trade_history",
        ["reported_at"],
    )

    op.create_table(
        "position_lifecycle",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "position_state_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column(
            "order_intent_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column("symbol", sa.String(), nullable=False),
        sa.Column("from_status", sa.String(), nullable=True),
        sa.Column("to_status", sa.String(), nullable=False),
        sa.Column("event_kind", sa.String(), nullable=False),
        sa.Column(
            "execution_report_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
        sa.Column("realized_pnl_delta", sa.Numeric(20, 8), nullable=True),
        sa.Column("realized_pnl_running", sa.Numeric(20, 8), nullable=True),
        sa.Column("transition_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "notes",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "inserted_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.PrimaryKeyConstraint("id", name="pk_position_lifecycle"),
    )
    op.create_index(
        "ix_position_lifecycle_position_state_transition_at",
        "position_lifecycle",
        ["position_state_id", "transition_at"],
    )
    op.create_index(
        "ix_position_lifecycle_order_intent_id",
        "position_lifecycle",
        ["order_intent_id"],
    )
    op.create_index(
        "ix_position_lifecycle_symbol_transition_at",
        "position_lifecycle",
        ["symbol", "transition_at"],
    )
    op.create_index(
        "ix_position_lifecycle_execution_report_id",
        "position_lifecycle",
        ["execution_report_id"],
    )

    op.create_table(
        "audit_log",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("stage", sa.String(), nullable=False),
        sa.Column("subject_kind", sa.String(), nullable=False),
        sa.Column("subject_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("outcome", sa.String(), nullable=False),
        sa.Column("failure_reason", sa.String(), nullable=True),
        sa.Column(
            "context",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "correlation_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "inserted_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.PrimaryKeyConstraint("id", name="pk_audit_log"),
    )
    op.create_index(
        "ix_audit_log_stage_recorded_at",
        "audit_log",
        ["stage", "recorded_at"],
    )
    op.create_index("ix_audit_log_subject_id", "audit_log", ["subject_id"])
    op.create_index(
        "ix_audit_log_correlation_id",
        "audit_log",
        ["correlation_id"],
    )

    op.create_table(
        "llm_call_log",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("event", sa.String(), nullable=False),
        sa.Column("provider", sa.String(), nullable=False),
        sa.Column("model", sa.String(), nullable=False),
        sa.Column("model_tier", sa.String(), nullable=False),
        sa.Column("tier_short", sa.String(), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("prompt_cache_hit", sa.Boolean(), nullable=True),
        sa.Column(
            "response_cache_hit",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column(
            "attempt",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("1"),
        ),
        sa.Column(
            "fallback_index",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column("error_class", sa.String(), nullable=True),
        sa.Column("error_message", sa.String(), nullable=True),
        sa.Column(
            "correlation_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "inserted_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.PrimaryKeyConstraint("id", name="pk_llm_call_log"),
    )
    op.create_index(
        "ix_llm_call_log_provider_recorded_at",
        "llm_call_log",
        ["provider", "recorded_at"],
    )
    op.create_index(
        "ix_llm_call_log_model_tier_recorded_at",
        "llm_call_log",
        ["model_tier", "recorded_at"],
    )
    op.create_index(
        "ix_llm_call_log_correlation_id",
        "llm_call_log",
        ["correlation_id"],
    )

    op.create_table(
        "notification_dlq",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("event_kind", sa.String(), nullable=False),
        sa.Column("urgency", sa.String(), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.Column("error_class", sa.String(), nullable=True),
        sa.Column("error_message", sa.String(), nullable=True),
        sa.Column(
            "attempt_count",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "last_attempted_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("enqueued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "inserted_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.PrimaryKeyConstraint("id", name="pk_notification_dlq"),
    )
    op.create_index(
        "ix_notification_dlq_event_kind_enqueued_at",
        "notification_dlq",
        ["event_kind", "enqueued_at"],
    )
    op.create_index(
        "ix_notification_dlq_resolved_at_enqueued_at",
        "notification_dlq",
        ["resolved_at", "enqueued_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_notification_dlq_resolved_at_enqueued_at",
        table_name="notification_dlq",
    )
    op.drop_index(
        "ix_notification_dlq_event_kind_enqueued_at",
        table_name="notification_dlq",
    )
    op.drop_table("notification_dlq")

    op.drop_index(
        "ix_llm_call_log_correlation_id",
        table_name="llm_call_log",
    )
    op.drop_index(
        "ix_llm_call_log_model_tier_recorded_at",
        table_name="llm_call_log",
    )
    op.drop_index(
        "ix_llm_call_log_provider_recorded_at",
        table_name="llm_call_log",
    )
    op.drop_table("llm_call_log")

    op.drop_index("ix_audit_log_correlation_id", table_name="audit_log")
    op.drop_index("ix_audit_log_subject_id", table_name="audit_log")
    op.drop_index("ix_audit_log_stage_recorded_at", table_name="audit_log")
    op.drop_table("audit_log")

    op.drop_index(
        "ix_position_lifecycle_execution_report_id",
        table_name="position_lifecycle",
    )
    op.drop_index(
        "ix_position_lifecycle_symbol_transition_at",
        table_name="position_lifecycle",
    )
    op.drop_index(
        "ix_position_lifecycle_order_intent_id",
        table_name="position_lifecycle",
    )
    op.drop_index(
        "ix_position_lifecycle_position_state_transition_at",
        table_name="position_lifecycle",
    )
    op.drop_table("position_lifecycle")

    op.drop_index(
        "ix_trade_history_reported_at",
        table_name="trade_history",
    )
    op.drop_index(
        "ix_trade_history_symbol_reported_at",
        table_name="trade_history",
    )
    op.drop_index(
        "ix_trade_history_order_intent_id",
        table_name="trade_history",
    )
    op.drop_table("trade_history")

    op.drop_table("market_data_candles")

    op.execute("DROP EXTENSION IF EXISTS vector;")
    op.execute("DROP EXTENSION IF EXISTS timescaledb CASCADE;")
