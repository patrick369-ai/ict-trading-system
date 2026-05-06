"""Storage layer (PostgreSQL 16 + TimescaleDB + pgvector).

See ``docs/m2/storage_layer_contract.md`` v0 for the full contract.

This package only contains the cross-cutting persistence infrastructure
required by INN-EXEC-A1 (schema + extensions + hypertable + Alembic init +
docker). Repo classes (A2), config wiring (A3), and acceptance harness (A4)
land in subsequent issues.
"""

from __future__ import annotations

from ict_trader.storage.config import StorageConfig
from ict_trader.storage.db import StorageEngine, transactional_session

__all__ = ["StorageConfig", "StorageEngine", "transactional_session"]
