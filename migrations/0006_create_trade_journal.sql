-- migrations/0006_create_trade_journal.sql
--
-- Trade journal bootstrap for the Review Engine v1
-- Per docs/m2/review_engine_spec.md §6.1 / §6.2
--
-- This SQL is the production-PG bootstrap companion to the engine PR;
-- it intentionally lives outside the Alembic chain (migrations/versions/*.py)
-- because docs/m2/review_engine_spec.md §6.4 hands ownership of the
-- formally-managed alembic migration to the storage spec owner in a
-- follow-up PR (cross-spec drift flag §11.2). Until that follow-up
-- merges, operators apply this script once via:
--
--     psql "$DATABASE_URL" -f migrations/0006_create_trade_journal.sql
--
-- The script is idempotent: each CREATE uses IF NOT EXISTS so a re-run
-- is safe. Dropping the tables in dev rolls back via:
--
--     DROP TABLE IF EXISTS daily_reviews;
--     DROP TABLE IF EXISTS post_trade_reviews;
--
-- Unit tests bypass this file entirely — they boot SQLite-in-memory and
-- call ``Base.metadata.create_all`` against the ORM models declared in
-- ``src/ict_trader/review_engine/journal.py``.

BEGIN;

-- ---------------------------------------------------------------------------
-- post_trade_reviews — spec §6.1
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS post_trade_reviews (
    id                       UUID            NOT NULL PRIMARY KEY,
    trade_review_id          UUID            NOT NULL,
    position_state_id        UUID            NOT NULL,
    trade_id                 UUID            NOT NULL,
    plan_id                  UUID            NOT NULL,
    setup_decision_id        UUID            NOT NULL,
    candidate_id             UUID            NOT NULL,
    risk_decision_id         UUID            NOT NULL,
    order_intent_id          UUID            NOT NULL,
    symbol                   TEXT            NOT NULL,
    review_date              DATE            NOT NULL,
    reviewed_at              TIMESTAMPTZ     NOT NULL,
    correlation_id           UUID            NOT NULL,
    outcome                  TEXT            NOT NULL,
    realized_pnl             NUMERIC(20, 8)  NOT NULL,
    actual_rr                NUMERIC(20, 8),
    planned_rr               NUMERIC(20, 8),
    rr_delta                 NUMERIC(20, 8),
    setup_quality_score      NUMERIC(5, 4),
    bias_alignment_ex_post   TEXT            NOT NULL,
    checklist_outcome        TEXT            NOT NULL,
    checklist_passed_items   INTEGER         NOT NULL,
    checklist_failed_items   JSONB           NOT NULL DEFAULT '[]'::jsonb,
    entry_deviation_ticks    INTEGER,
    sl_deviation_ticks       INTEGER,
    tp_deviation_ticks       INTEGER,
    htf_narrative_match      BOOLEAN,
    reflection_highlights    JSONB           NOT NULL DEFAULT '[]'::jsonb,
    reflection_errors        JSONB           NOT NULL DEFAULT '[]'::jsonb,
    reflection_improvements  JSONB           NOT NULL DEFAULT '[]'::jsonb,
    lesson_labels            JSONB           NOT NULL DEFAULT '[]'::jsonb,
    harness_label            TEXT,
    screenshot_path          TEXT,
    engine_version           TEXT            NOT NULL,
    taxonomy_version         TEXT            NOT NULL,
    llm_provider             TEXT,
    llm_model_tier           TEXT            NOT NULL DEFAULT 'post_trade_review',
    llm_response_cache_hit   BOOLEAN         NOT NULL DEFAULT FALSE,
    warnings                 JSONB           NOT NULL DEFAULT '[]'::jsonb,
    inserted_at              TIMESTAMPTZ     NOT NULL DEFAULT now()
);

CREATE UNIQUE INDEX IF NOT EXISTS ix_post_trade_reviews_trade_id
    ON post_trade_reviews (trade_id);

CREATE UNIQUE INDEX IF NOT EXISTS ix_post_trade_reviews_trade_review_id
    ON post_trade_reviews (trade_review_id);

CREATE INDEX IF NOT EXISTS ix_post_trade_reviews_position_state_id
    ON post_trade_reviews (position_state_id);

CREATE INDEX IF NOT EXISTS ix_post_trade_reviews_plan_id
    ON post_trade_reviews (plan_id);

CREATE INDEX IF NOT EXISTS ix_post_trade_reviews_setup_decision_id
    ON post_trade_reviews (setup_decision_id);

CREATE INDEX IF NOT EXISTS ix_post_trade_reviews_candidate_id
    ON post_trade_reviews (candidate_id);

CREATE INDEX IF NOT EXISTS ix_post_trade_reviews_order_intent_id
    ON post_trade_reviews (order_intent_id);

CREATE INDEX IF NOT EXISTS ix_post_trade_reviews_symbol_review_date
    ON post_trade_reviews (symbol, review_date DESC);

CREATE INDEX IF NOT EXISTS ix_post_trade_reviews_correlation_id
    ON post_trade_reviews (correlation_id);

CREATE INDEX IF NOT EXISTS ix_post_trade_reviews_outcome_review_date
    ON post_trade_reviews (outcome, review_date DESC);

CREATE INDEX IF NOT EXISTS ix_post_trade_reviews_review_date
    ON post_trade_reviews (review_date DESC);


-- ---------------------------------------------------------------------------
-- daily_reviews — spec §6.2
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS daily_reviews (
    id                          UUID            NOT NULL PRIMARY KEY,
    target_date                 DATE            NOT NULL,
    reviewed_at                 TIMESTAMPTZ     NOT NULL,
    correlation_id              UUID            NOT NULL,
    trade_count                 INTEGER         NOT NULL,
    win_count                   INTEGER         NOT NULL,
    loss_count                  INTEGER         NOT NULL,
    breakeven_count             INTEGER         NOT NULL DEFAULT 0,
    invalidated_count           INTEGER         NOT NULL DEFAULT 0,
    cancelled_count             INTEGER         NOT NULL DEFAULT 0,
    win_rate                    NUMERIC(5, 4),
    daily_pnl                   NUMERIC(20, 8)  NOT NULL,
    daily_bias_accuracy         TEXT            NOT NULL,
    bias_direction_planned      TEXT            NOT NULL,
    bias_direction_realized     TEXT            NOT NULL,
    primary_dol_hit             BOOLEAN,
    dol_targets_achievement     JSONB           NOT NULL DEFAULT '{}'::jsonb,
    matched_daily_profile       TEXT,
    matched_weekday_behavior    TEXT            NOT NULL DEFAULT '',
    session_pnl_breakdown       JSONB           NOT NULL DEFAULT '{}'::jsonb,
    entry_model_breakdown       JSONB           NOT NULL DEFAULT '{}'::jsonb,
    pnl_reconciliation_drift    NUMERIC(20, 8),
    matched_expected_profile    BOOLEAN,
    repeated_error_scenarios    JSONB           NOT NULL DEFAULT '[]'::jsonb,
    next_day_focus              TEXT            NOT NULL DEFAULT '',
    key_observations            JSONB           NOT NULL DEFAULT '[]'::jsonb,
    aggregated_lesson_labels    JSONB           NOT NULL DEFAULT '[]'::jsonb,
    weekly_tracking_delta       JSONB           NOT NULL,
    engine_version              TEXT            NOT NULL,
    taxonomy_version            TEXT            NOT NULL,
    llm_provider                TEXT,
    llm_model_tier              TEXT            NOT NULL DEFAULT 'daily_review',
    llm_response_cache_hit      BOOLEAN         NOT NULL DEFAULT FALSE,
    warnings                    JSONB           NOT NULL DEFAULT '[]'::jsonb,
    inserted_at                 TIMESTAMPTZ     NOT NULL DEFAULT now()
);

CREATE UNIQUE INDEX IF NOT EXISTS ix_daily_reviews_target_date
    ON daily_reviews (target_date);

CREATE INDEX IF NOT EXISTS ix_daily_reviews_reviewed_at
    ON daily_reviews (reviewed_at DESC);

CREATE INDEX IF NOT EXISTS ix_daily_reviews_bias_accuracy_target_date
    ON daily_reviews (daily_bias_accuracy, target_date DESC);

CREATE INDEX IF NOT EXISTS ix_daily_reviews_correlation_id
    ON daily_reviews (correlation_id);

COMMIT;
