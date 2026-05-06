-- Bootstrap extensions for the ICT trader storage layer.
--
-- The timescale/timescaledb-ha:pg16 image already bundles the timescaledb
-- extension and (currently) ships with pgvector available. Re-running
-- CREATE EXTENSION IF NOT EXISTS makes the bootstrap idempotent and
-- defends against silent regressions if the base image changes (e.g.
-- a swap to non-HA timescaledb that does not bundle pgvector).
--
-- Per docs/m2/storage_layer_contract.md §5.2.

CREATE EXTENSION IF NOT EXISTS timescaledb;
CREATE EXTENSION IF NOT EXISTS vector;
