-- migrations/0008_add_llm_audit_fields.sql
--
-- INN-193 (2026-05-07): SD2 e2e micro-blocker — extend LLM audit trail.
--
-- ``llm_call_log``:
--   message_id  TEXT  NULL  — provider response.id verbatim (not normalized)
--   cost_usd    NUMERIC(18, 8) NULL — input_tokens × input_price + output_tokens × output_price
--                                     per ``config/llm_pricing.yaml``; NULL when token usage
--                                     was not reported by the provider.
--
-- ``post_trade_reviews``:
--   llm_message_id  TEXT  NULL  — surfaced provider response id used for the review
--   llm_cost_usd    NUMERIC(18, 8) NULL — accumulated cost for the review LLM call
--
-- Each ALTER uses IF NOT EXISTS so the script is idempotent. To roll
-- back during development:
--
--     ALTER TABLE post_trade_reviews DROP COLUMN IF EXISTS llm_cost_usd;
--     ALTER TABLE post_trade_reviews DROP COLUMN IF EXISTS llm_message_id;
--     ALTER TABLE llm_call_log       DROP COLUMN IF EXISTS cost_usd;
--     ALTER TABLE llm_call_log       DROP COLUMN IF EXISTS message_id;
--
-- Operators apply this script once via:
--
--     psql "$DATABASE_URL" -f migrations/0008_add_llm_audit_fields.sql

BEGIN;

ALTER TABLE llm_call_log
    ADD COLUMN IF NOT EXISTS message_id TEXT NULL;
ALTER TABLE llm_call_log
    ADD COLUMN IF NOT EXISTS cost_usd NUMERIC(18, 8) NULL;

ALTER TABLE post_trade_reviews
    ADD COLUMN IF NOT EXISTS llm_message_id TEXT NULL;
ALTER TABLE post_trade_reviews
    ADD COLUMN IF NOT EXISTS llm_cost_usd NUMERIC(18, 8) NULL;

CREATE INDEX IF NOT EXISTS ix_llm_call_log_message_id
    ON llm_call_log (message_id);

CREATE INDEX IF NOT EXISTS ix_post_trade_reviews_llm_message_id
    ON post_trade_reviews (llm_message_id);

COMMIT;
