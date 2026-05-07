"""Create 5 contract entity tables (account_state / risk_decision / daily_pnl_state /
setup_decisions / execution_report).

Revision ID: 0007_create_contract_entity_tables
Revises: 0005_create_notification_queue
Create Date: 2026-05-07

Per ``docs/m2/risk_layer_contract.md`` §2.3 / §4.3 / §10 +
``docs/m1/contracts.md`` §4 / §6.5. INN-189 lifts the previously
JSONB-only contract entity persistence into typed tables so analytics
queries no longer have to unpack ``audit_log.context`` for the high-
volume traffic patterns (per-candidate risk decisions, governor
state, setup decisions, execution reports).

Storage spec drift: ``storage_layer_contract.md`` §10 still treats
contract entity tables as CCR-required additions; INN-189 lands them
inside the trading-flow scope under Patrick's anti-laziness directive
(2026-05-07 20:50 CST) with the expectation that a follow-up storage
CCR ratifies the column / index choices. The migration is reversible
so the CCR can request adjustments without data loss.

The legacy ``trade_history`` table remains the primary persistence
surface for ``ExecutionReport`` rows; the new ``execution_report``
table is an append-only audit copy until the storage CCR consolidates
the two surfaces.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0007_create_contract_entity_tables"
down_revision: str | Sequence[str] | None = "0005_create_notification_queue"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "account_state",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("account_currency", sa.String(), nullable=False),
        sa.Column("account_equity", sa.Numeric(20, 8), nullable=False),
        sa.Column("point_value", sa.Numeric(20, 8), nullable=True),
        sa.Column("daily_loss_state", sa.String(), nullable=False),
        sa.Column("daily_loss_pct_realized", sa.Numeric(10, 4), nullable=False),
        sa.Column("last_session_open_equity", sa.Numeric(20, 8), nullable=False),
        sa.Column("consecutive_loss_streak", sa.Integer(), nullable=False),
        sa.Column("cooldown_state", sa.String(), nullable=False),
        sa.Column(
            "cooldown_until_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.Column("dead_man_state", sa.String(), nullable=False),
        sa.Column(
            "dead_man_last_check_at",
            sa.DateTime(timezone=True),
            nullable=False,
        ),
        sa.Column("dead_man_last_reason", sa.String(), nullable=True),
        sa.Column("open_positions_count", sa.Integer(), nullable=False),
        sa.Column(
            "current_concurrent_risk_amount",
            sa.Numeric(20, 8),
            nullable=False,
        ),
        sa.Column(
            "notes",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("snapshot_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "inserted_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.PrimaryKeyConstraint("id", name="pk_account_state"),
    )
    op.create_index(
        "ix_account_state_snapshot_at",
        "account_state",
        ["snapshot_at"],
    )
    op.create_index(
        "ix_account_state_dead_man_state_snapshot_at",
        "account_state",
        ["dead_man_state", "snapshot_at"],
    )

    op.create_table(
        "risk_decision",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "candidate_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "rejection_reasons",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "notes",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("account_risk_pct", sa.Numeric(10, 4), nullable=True),
        sa.Column("position_size", sa.Numeric(20, 8), nullable=True),
        sa.Column("max_loss_amount", sa.Numeric(20, 8), nullable=True),
        sa.Column("risk_engine_version", sa.String(), nullable=True),
        sa.Column(
            "correlation_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
        sa.Column(
            "inserted_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.PrimaryKeyConstraint("id", name="pk_risk_decision"),
    )
    op.create_index(
        "ix_risk_decision_candidate_id",
        "risk_decision",
        ["candidate_id"],
    )
    op.create_index(
        "ix_risk_decision_status_decided_at",
        "risk_decision",
        ["status", "decided_at"],
    )
    op.create_index(
        "ix_risk_decision_correlation_id",
        "risk_decision",
        ["correlation_id"],
    )

    op.create_table(
        "daily_pnl_state",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "session_open_at",
            sa.DateTime(timezone=True),
            nullable=False,
        ),
        sa.Column(
            "session_close_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.Column(
            "session_open_equity",
            sa.Numeric(20, 8),
            nullable=False,
        ),
        sa.Column(
            "daily_loss_pct_realized",
            sa.Numeric(10, 4),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "daily_loss_state",
            sa.String(),
            nullable=False,
            server_default=sa.text("'ok'"),
        ),
        sa.Column("breach_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "closed_position_count",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "realized_pnl_amount",
            sa.Numeric(20, 8),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column("risk_engine_version", sa.String(), nullable=False),
        sa.Column(
            "inserted_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.PrimaryKeyConstraint("id", name="pk_daily_pnl_state"),
        sa.UniqueConstraint(
            "session_open_at",
            name="uq_daily_pnl_state_session_open_at",
        ),
    )
    op.create_index(
        "ix_daily_pnl_state_session_open_at",
        "daily_pnl_state",
        ["session_open_at"],
    )
    op.create_index(
        "ix_daily_pnl_state_daily_loss_state",
        "daily_pnl_state",
        ["daily_loss_state"],
    )

    op.create_table(
        "setup_decisions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "snapshot_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column("plan_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("setup_model", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("direction", sa.String(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "evidence",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "missing_requirements",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "invalidation",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "explain",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "correlation_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
        sa.Column(
            "inserted_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.PrimaryKeyConstraint("id", name="pk_setup_decisions"),
    )
    op.create_index(
        "ix_setup_decisions_plan_id",
        "setup_decisions",
        ["plan_id"],
    )
    op.create_index(
        "ix_setup_decisions_snapshot_id",
        "setup_decisions",
        ["snapshot_id"],
    )
    op.create_index(
        "ix_setup_decisions_status_decided_at",
        "setup_decisions",
        ["status", "decided_at"],
    )
    op.create_index(
        "ix_setup_decisions_setup_model_decided_at",
        "setup_decisions",
        ["setup_model", "decided_at"],
    )

    op.create_table(
        "execution_report",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "order_intent_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column("symbol", sa.String(), nullable=False),
        sa.Column("side", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column(
            "intent_phase",
            sa.String(),
            nullable=False,
            server_default=sa.text("'entry'"),
        ),
        sa.Column("exit_reason", sa.String(), nullable=True),
        sa.Column(
            "reported_at",
            sa.DateTime(timezone=True),
            nullable=False,
        ),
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
        sa.Column("triggered_by", postgresql.JSONB(), nullable=True),
        sa.Column(
            "correlation_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
        sa.Column(
            "inserted_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.PrimaryKeyConstraint("id", name="pk_execution_report"),
    )
    op.create_index(
        "ix_execution_report_order_intent_id",
        "execution_report",
        ["order_intent_id"],
    )
    op.create_index(
        "ix_execution_report_symbol_reported_at",
        "execution_report",
        ["symbol", "reported_at"],
    )
    op.create_index(
        "ix_execution_report_status_reported_at",
        "execution_report",
        ["status", "reported_at"],
    )
    op.create_index(
        "ix_execution_report_correlation_id",
        "execution_report",
        ["correlation_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_execution_report_correlation_id",
        table_name="execution_report",
    )
    op.drop_index(
        "ix_execution_report_status_reported_at",
        table_name="execution_report",
    )
    op.drop_index(
        "ix_execution_report_symbol_reported_at",
        table_name="execution_report",
    )
    op.drop_index(
        "ix_execution_report_order_intent_id",
        table_name="execution_report",
    )
    op.drop_table("execution_report")

    op.drop_index(
        "ix_setup_decisions_setup_model_decided_at",
        table_name="setup_decisions",
    )
    op.drop_index(
        "ix_setup_decisions_status_decided_at",
        table_name="setup_decisions",
    )
    op.drop_index(
        "ix_setup_decisions_snapshot_id",
        table_name="setup_decisions",
    )
    op.drop_index(
        "ix_setup_decisions_plan_id",
        table_name="setup_decisions",
    )
    op.drop_table("setup_decisions")

    op.drop_index(
        "ix_daily_pnl_state_daily_loss_state",
        table_name="daily_pnl_state",
    )
    op.drop_index(
        "ix_daily_pnl_state_session_open_at",
        table_name="daily_pnl_state",
    )
    op.drop_table("daily_pnl_state")

    op.drop_index(
        "ix_risk_decision_correlation_id",
        table_name="risk_decision",
    )
    op.drop_index(
        "ix_risk_decision_status_decided_at",
        table_name="risk_decision",
    )
    op.drop_index(
        "ix_risk_decision_candidate_id",
        table_name="risk_decision",
    )
    op.drop_table("risk_decision")

    op.drop_index(
        "ix_account_state_dead_man_state_snapshot_at",
        table_name="account_state",
    )
    op.drop_index(
        "ix_account_state_snapshot_at",
        table_name="account_state",
    )
    op.drop_table("account_state")
