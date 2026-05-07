-- migrations/0007_create_contract_entity_tables.sql
--
-- Contract entity persistence tables for the trading flow (INN-189):
--   account_state      -- risk_layer §2.3 governance snapshot
--   risk_decision      -- risk_layer §10 evaluate result archive
--   daily_pnl_state    -- risk_layer §4.3 governor state
--   setup_decisions    -- SetupDecision archive
--   execution_report   -- typed mirror of trade_history (parallel audit copy)
--
-- This script is the production-PG bootstrap companion to the Alembic
-- migration (migrations/versions/20260507_0007_create_contract_entity_tables.py).
-- Operators who run psql directly may apply this file once via:
--
--     psql "$DATABASE_URL" -f migrations/0007_create_contract_entity_tables.sql
--
-- Each CREATE uses IF NOT EXISTS so the script is idempotent. To roll
-- back during development:
--
--     DROP TABLE IF EXISTS execution_report;
--     DROP TABLE IF EXISTS setup_decisions;
--     DROP TABLE IF EXISTS daily_pnl_state;
--     DROP TABLE IF EXISTS risk_decision;
--     DROP TABLE IF EXISTS account_state;
--
-- A storage CCR is expected to ratify the column / index choices —
-- see PR body for INN-189.

BEGIN;

-- ---------------------------------------------------------------------------
-- account_state
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS account_state (
    id                              UUID            NOT NULL PRIMARY KEY,
    account_currency                TEXT            NOT NULL,
    account_equity                  NUMERIC(20, 8)  NOT NULL,
    point_value                     NUMERIC(20, 8),
    daily_loss_state                TEXT            NOT NULL,
    daily_loss_pct_realized         NUMERIC(10, 4)  NOT NULL,
    last_session_open_equity        NUMERIC(20, 8)  NOT NULL,
    consecutive_loss_streak         INTEGER         NOT NULL,
    cooldown_state                  TEXT            NOT NULL,
    cooldown_until_at               TIMESTAMPTZ,
    dead_man_state                  TEXT            NOT NULL,
    dead_man_last_check_at          TIMESTAMPTZ     NOT NULL,
    dead_man_last_reason            TEXT,
    open_positions_count            INTEGER         NOT NULL,
    current_concurrent_risk_amount  NUMERIC(20, 8)  NOT NULL,
    notes                           JSONB           NOT NULL DEFAULT '{}'::jsonb,
    snapshot_at                     TIMESTAMPTZ     NOT NULL,
    inserted_at                     TIMESTAMPTZ     NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_account_state_snapshot_at
    ON account_state(snapshot_at);
CREATE INDEX IF NOT EXISTS ix_account_state_dead_man_state_snapshot_at
    ON account_state(dead_man_state, snapshot_at);

-- ---------------------------------------------------------------------------
-- risk_decision
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS risk_decision (
    id                       UUID            NOT NULL PRIMARY KEY,
    candidate_id             UUID            NOT NULL,
    status                   TEXT            NOT NULL,
    decided_at               TIMESTAMPTZ     NOT NULL,
    rejection_reasons        JSONB           NOT NULL DEFAULT '[]'::jsonb,
    notes                    JSONB           NOT NULL DEFAULT '[]'::jsonb,
    account_risk_pct         NUMERIC(10, 4),
    position_size            NUMERIC(20, 8),
    max_loss_amount          NUMERIC(20, 8),
    risk_engine_version      TEXT,
    correlation_id           UUID,
    inserted_at              TIMESTAMPTZ     NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_risk_decision_candidate_id
    ON risk_decision(candidate_id);
CREATE INDEX IF NOT EXISTS ix_risk_decision_status_decided_at
    ON risk_decision(status, decided_at);
CREATE INDEX IF NOT EXISTS ix_risk_decision_correlation_id
    ON risk_decision(correlation_id);

-- ---------------------------------------------------------------------------
-- daily_pnl_state
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS daily_pnl_state (
    id                       UUID            NOT NULL PRIMARY KEY,
    session_open_at          TIMESTAMPTZ     NOT NULL,
    session_close_at         TIMESTAMPTZ,
    session_open_equity      NUMERIC(20, 8)  NOT NULL,
    daily_loss_pct_realized  NUMERIC(10, 4)  NOT NULL DEFAULT 0,
    daily_loss_state         TEXT            NOT NULL DEFAULT 'ok',
    breach_at                TIMESTAMPTZ,
    closed_position_count    INTEGER         NOT NULL DEFAULT 0,
    realized_pnl_amount      NUMERIC(20, 8)  NOT NULL DEFAULT 0,
    risk_engine_version      TEXT            NOT NULL,
    inserted_at              TIMESTAMPTZ     NOT NULL DEFAULT now(),
    CONSTRAINT uq_daily_pnl_state_session_open_at UNIQUE (session_open_at)
);
CREATE INDEX IF NOT EXISTS ix_daily_pnl_state_session_open_at
    ON daily_pnl_state(session_open_at);
CREATE INDEX IF NOT EXISTS ix_daily_pnl_state_daily_loss_state
    ON daily_pnl_state(daily_loss_state);

-- ---------------------------------------------------------------------------
-- setup_decisions
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS setup_decisions (
    id                       UUID            NOT NULL PRIMARY KEY,
    snapshot_id              UUID            NOT NULL,
    plan_id                  UUID            NOT NULL,
    setup_model              TEXT            NOT NULL,
    status                   TEXT            NOT NULL,
    direction                TEXT,
    decided_at               TIMESTAMPTZ     NOT NULL,
    evidence                 JSONB           NOT NULL DEFAULT '[]'::jsonb,
    missing_requirements     JSONB           NOT NULL DEFAULT '[]'::jsonb,
    invalidation             JSONB           NOT NULL DEFAULT '[]'::jsonb,
    explain                  JSONB           NOT NULL DEFAULT '[]'::jsonb,
    correlation_id           UUID,
    inserted_at              TIMESTAMPTZ     NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_setup_decisions_plan_id
    ON setup_decisions(plan_id);
CREATE INDEX IF NOT EXISTS ix_setup_decisions_snapshot_id
    ON setup_decisions(snapshot_id);
CREATE INDEX IF NOT EXISTS ix_setup_decisions_status_decided_at
    ON setup_decisions(status, decided_at);
CREATE INDEX IF NOT EXISTS ix_setup_decisions_setup_model_decided_at
    ON setup_decisions(setup_model, decided_at);

-- ---------------------------------------------------------------------------
-- execution_report  (parallel audit copy of trade_history; consolidation
-- pending storage CCR per INN-189 PR body)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS execution_report (
    id                       UUID            NOT NULL PRIMARY KEY,
    order_intent_id          UUID            NOT NULL,
    symbol                   TEXT            NOT NULL,
    side                     TEXT            NOT NULL,
    status                   TEXT            NOT NULL,
    source                   TEXT            NOT NULL,
    intent_phase             TEXT            NOT NULL DEFAULT 'entry',
    exit_reason              TEXT,
    reported_at              TIMESTAMPTZ     NOT NULL,
    filled_at                TIMESTAMPTZ,
    filled_quantity          NUMERIC(20, 8),
    avg_fill_price           NUMERIC(20, 8),
    fees                     NUMERIC(20, 8),
    slippage                 NUMERIC(20, 8),
    rejection_reasons        JSONB           NOT NULL DEFAULT '[]'::jsonb,
    raw_ref                  JSONB,
    triggered_by             JSONB,
    correlation_id           UUID,
    inserted_at              TIMESTAMPTZ     NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_execution_report_order_intent_id
    ON execution_report(order_intent_id);
CREATE INDEX IF NOT EXISTS ix_execution_report_symbol_reported_at
    ON execution_report(symbol, reported_at);
CREATE INDEX IF NOT EXISTS ix_execution_report_status_reported_at
    ON execution_report(status, reported_at);
CREATE INDEX IF NOT EXISTS ix_execution_report_correlation_id
    ON execution_report(correlation_id);

COMMIT;
