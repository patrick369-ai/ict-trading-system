"""Real-PG + httpx-mock fixtures for the N1 acceptance suite.

Per ``docs/m2/notification_layer_contract.md`` §8.4 acceptance verifies
the worker against a real PostgreSQL — multi-worker SKIP LOCKED row
locking, ``INSERT ... ON CONFLICT`` dedup, cross-table DLQ transition,
and crash-resume cannot be expressed against the SQLite unit suite.

Activation
----------

Two env vars gate the suite:

- ``ICT_NOTIFICATION_PG_DSN`` — asyncpg-style URL (e.g.
  ``postgresql+asyncpg://multica:multica@localhost:5432/ict_qa_replay``).
  Defaults to that DSN so the in-house ``multica-postgres-1`` container
  spec'd by INN-168 can be used without touching env. Skip if the DSN
  is empty or unreachable.
- ``ICT_FEISHU_REAL_SEND=1`` + ``FEISHU_BOT_WEBHOOK=<dev URL>`` — opt-in
  for the lone real-send smoke test. When unset the test is skipped
  with a clear reason; the worker / dedup / backoff / DLQ scenarios are
  fully exercised against PG without needing a live Feishu webhook.

Schema bootstrap
----------------

The acceptance suite avoids ``alembic upgrade head`` because migrations
0002-0004 require the TimescaleDB extension that the in-house
``pgvector/pgvector:pg17`` image does not ship. Instead the three
tables this issue actually touches —
``notification_queue`` (spec §2.2), ``notification_dlq``
(``storage_layer_contract.md`` §2.2), and ``audit_log`` (same) — are
created via SQLAlchemy ``Table.create``. That keeps the acceptance
suite tied to the real ORM definitions while staying independent of
TimescaleDB hypertable migrations that belong to the storage track.

A per-test ``pg_engine`` fixture wipes the three tables before yielding
so consecutive tests do not interfere.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator

import pytest
import pytest_asyncio
from prometheus_client import CollectorRegistry
from sqlalchemy import MetaData, Table, text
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
from ict_trader.notification.repository import (
    NotificationBase,
    NotificationQueueORM,
)
from ict_trader.notification.types import NotificationUrgency
from ict_trader.storage.models import AuditLogORM, NotificationDLQORM

DEFAULT_DSN = "postgresql+asyncpg://multica:multica@localhost:5432/ict_qa_replay"
DSN_ENV_VAR = "ICT_NOTIFICATION_PG_DSN"
SKIP_REASON = (
    "ICT_NOTIFICATION_PG_DSN unreachable; acceptance suite needs the "
    "multica-postgres docker container running on the configured DSN. "
    "See tests/acceptance/notification/conftest.py."
)


class AcceptanceStorageEngine:
    """Mimic the ``StorageEngine`` shape expected by ``transactional_session``.

    Production wires ``StorageEngine.from_config`` which loads
    ``config/system.yaml`` + ``POSTGRES_PASSWORD`` from env. The acceptance
    suite spins up its own engine against the dev DSN so it does not
    depend on the system.yaml secret being populated in a CI worker.
    """

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
    ) -> None:
        self.session_factory = session_factory


def _resolved_dsn() -> str:
    return os.environ.get(DSN_ENV_VAR, DEFAULT_DSN).strip() or DEFAULT_DSN


async def _ping(engine: AsyncEngine) -> bool:
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception:
        return False
    return True


@pytest_asyncio.fixture
async def pg_engine() -> AsyncIterator[AsyncEngine]:
    dsn = _resolved_dsn()
    engine = create_async_engine(dsn, future=True, pool_pre_ping=True)
    if not await _ping(engine):
        await engine.dispose()
        pytest.skip(SKIP_REASON)

    selective = MetaData()
    for orm in (NotificationQueueORM, AuditLogORM, NotificationDLQORM):
        table: Table = orm.__table__  # type: ignore[assignment]
        table.to_metadata(selective)

    async with engine.begin() as conn:
        await conn.run_sync(selective.create_all)

    async with engine.begin() as conn:
        await conn.execute(text("TRUNCATE notification_queue RESTART IDENTITY"))
        await conn.execute(text("TRUNCATE notification_dlq RESTART IDENTITY"))
        await conn.execute(text("TRUNCATE audit_log RESTART IDENTITY"))

    try:
        yield engine
    finally:
        async with engine.begin() as conn:
            await conn.execute(text("TRUNCATE notification_queue"))
            await conn.execute(text("TRUNCATE notification_dlq"))
            await conn.execute(text("TRUNCATE audit_log"))
        await engine.dispose()


@pytest_asyncio.fixture
async def pg_storage(pg_engine: AsyncEngine) -> AsyncIterator[AcceptanceStorageEngine]:
    factory: async_sessionmaker[AsyncSession] = async_sessionmaker(
        bind=pg_engine,
        expire_on_commit=False,
    )
    yield AcceptanceStorageEngine(factory)


@pytest.fixture
def notification_config() -> NotificationConfig:
    """Hand-rolled config with a fast 0.1s poll + 1-step short backoff.

    The production default ``[60, 300, 1800, 7200]`` is asserted in
    ``test_n1_acceptance.test_backoff_table_matches_production_defaults``;
    the worker-driven tests use a sub-second table so the suite finishes
    in well under a minute even when verifying multiple retries.
    """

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
            "worker": {
                "poll_interval_seconds": 0.1,
                "batch_size": 32,
                "claim_timeout_seconds": 5.0,
                "parallelism": 1,
                "backoff_seconds_table": [0.2, 0.4, 0.8, 1.2],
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
    return create_notification_metrics(registry=CollectorRegistry())


__all__ = [
    "DEFAULT_DSN",
    "DSN_ENV_VAR",
    "SKIP_REASON",
    "AcceptanceStorageEngine",
    "NotificationBase",
]
