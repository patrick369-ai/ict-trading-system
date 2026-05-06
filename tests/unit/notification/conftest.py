"""Shared fixtures for ``tests/unit/notification`` (spec §8.1).

The unit suite uses SQLite in-memory + ``aiosqlite`` for the
``notification_queue`` repo + ``audit_log`` round-trips:

- :class:`NotificationBase` (notification ORM) + storage ``Base``
  (audit_log) are both materialised on the same engine so the worker's
  cross-table DLQ transition can be exercised.
- :class:`_FakeStorageEngine` mimics ``StorageEngine.session_factory``
  so production callers (``transactional_session``) see the same shape.
- ``in_memory_registry`` produces a fresh prometheus registry per test
  so the metric collectors do not accumulate state across cases.

Spec §8.2 disclaimer: SQLite ignores ``SELECT ... FOR UPDATE SKIP
LOCKED`` — concurrency / multi-worker assertions live in the
integration suite.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
import pytest_asyncio
from prometheus_client import CollectorRegistry
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from ict_trader.notification.config import NotificationConfig
from ict_trader.notification.metrics import (
    NotificationMetrics,
    create_notification_metrics,
)
from ict_trader.notification.repository import NotificationBase
from ict_trader.notification.types import NotificationUrgency
from ict_trader.storage.models import Base


class _FakeStorageEngine:
    """Mimics ``StorageEngine.session_factory`` for the unit suite.

    Production wires the real engine via ``StorageEngine.from_config``;
    the fake here is the same shape so ``transactional_session`` sees
    the exact attribute names it expects.
    """

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
    ) -> None:
        self.session_factory = session_factory


@pytest_asyncio.fixture
async def sqlite_engine() -> AsyncIterator[AsyncEngine]:
    """In-memory aiosqlite engine with both notification + storage tables."""

    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        future=True,
    )
    async with engine.begin() as conn:
        await conn.run_sync(NotificationBase.metadata.create_all)
        await conn.run_sync(Base.metadata.create_all)
    try:
        yield engine
    finally:
        await engine.dispose()


@pytest_asyncio.fixture
async def storage_engine(
    sqlite_engine: AsyncEngine,
) -> AsyncIterator[_FakeStorageEngine]:
    factory: async_sessionmaker[AsyncSession] = async_sessionmaker(
        bind=sqlite_engine,
        expire_on_commit=False,
    )
    yield _FakeStorageEngine(factory)


@pytest.fixture
def notification_config() -> NotificationConfig:
    """Hand-rolled config that bypasses ``!env`` resolution."""

    return NotificationConfig.model_validate(
        {
            "primary": "feishu",
            "feishu": {"webhook": "https://example.invalid/webhook"},
            "urgency_routing": {
                NotificationUrgency.INFO: ["feishu"],
                NotificationUrgency.WARNING: ["feishu"],
                NotificationUrgency.URGENT: ["feishu"],
                NotificationUrgency.CRITICAL: ["feishu"],
            },
            "defaults": {
                "max_retry_by_urgency": {
                    NotificationUrgency.INFO: 1,
                    NotificationUrgency.WARNING: 3,
                    NotificationUrgency.URGENT: 4,
                    NotificationUrgency.CRITICAL: 6,
                },
            },
        },
    )


@pytest.fixture
def isolated_metrics() -> NotificationMetrics:
    """Fresh prometheus registry so metric counters are deterministic."""

    return create_notification_metrics(registry=CollectorRegistry())
