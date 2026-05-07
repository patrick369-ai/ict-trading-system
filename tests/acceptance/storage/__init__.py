"""INN-185 — Storage A4 acceptance suite.

Five end-to-end scenarios that verify the v0 storage layer (5 repos +
migration roundtrip + ``check_db_health`` snapshot) against a real
PostgreSQL container, per ``docs/m2/storage_layer_contract.md`` §10.4
acceptance for the QA Replay agent.
"""

from __future__ import annotations
