"""Storage layer (PostgreSQL 16 + TimescaleDB + pgvector).

See ``docs/m2/storage_layer_contract.md`` v0 for the full contract.

The package collects the cross-cutting persistence infrastructure used by
the M2 trading flow: SQLAlchemy 2 async engine + ``transactional_session``
(``db``), Pydantic settings (``config``), repository classes
(``repositories``), and INN-EXEC-A3 operational helpers — health probing
(``health``) and Prometheus metric definitions (``metrics``).
"""

from __future__ import annotations

from ict_trader.storage.config import StorageConfig
from ict_trader.storage.db import StorageEngine, transactional_session
from ict_trader.storage.health import (
    StorageHealthSnapshot,
    check_db_health,
    get_expected_alembic_head,
)
from ict_trader.storage.metrics import StorageMetrics, create_storage_metrics

__all__ = [
    "StorageConfig",
    "StorageEngine",
    "StorageHealthSnapshot",
    "StorageMetrics",
    "check_db_health",
    "create_storage_metrics",
    "get_expected_alembic_head",
    "transactional_session",
]
