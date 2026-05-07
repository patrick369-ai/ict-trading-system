"""Real-PG fixtures for the INN-185 Storage A4 acceptance suite.

The acceptance scope (per ``docs/m2/storage_layer_contract.md`` §10.4)
exercises the storage layer end-to-end: 5 repos CRUD + migration
roundtrip + ``check_db_health`` snapshot.

Activation
----------

The suite reuses the in-house ``multica-postgres-1`` container that
INN-168 (notification N1 acceptance) and INN-129 (storage A1) already
target:

- ``ICT_STORAGE_PG_DSN`` — asyncpg-style URL (default
  ``postgresql+asyncpg://multica:multica@localhost:5432/ict_qa_replay``).
  Skip the suite when the DSN is unreachable.

- ``TIMESCALEDB_AVAILABLE=1`` + ``DATABASE_URL`` (matches the storage
  integration suite) gates the migration / hypertable scenario only;
  the four CRUD scenarios run against the default DSN regardless.

Schema bootstrap
----------------

The Alembic migrations 0001-0004 require the ``timescaledb`` extension
that the in-house ``pgvector/pgvector:pg17`` image does not ship.
Following the same pattern as ``tests/acceptance/notification/conftest``,
the four CRUD scenarios bootstrap the five v0 ORM tables via
``Table.create_all`` so they stay tied to the real ORM definitions while
remaining independent of the TimescaleDB-only migrations. The migration
roundtrip scenario opts in via ``requires_timescaledb`` and uses the
canonical ``alembic`` driver against a TimescaleDB-enabled PG.

Each test starts with the five tables truncated; teardown also truncates
so consecutive tests do not interfere even when re-run inside the same
process.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator

import pytest
import pytest_asyncio
from sqlalchemy import MetaData, Table, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from ict_trader.storage.models import (
    AuditLogORM,
    LLMCallLogORM,
    MarketDataCandleORM,
    PositionLifecycleORM,
    TradeHistoryORM,
)

DEFAULT_DSN = "postgresql+asyncpg://multica:multica@localhost:5432/ict_qa_replay"
DSN_ENV_VAR = "ICT_STORAGE_PG_DSN"
SKIP_REASON = (
    f"{DSN_ENV_VAR} unreachable; storage A4 acceptance needs the "
    "multica-postgres docker container running on the configured DSN. "
    "See tests/acceptance/storage/conftest.py."
)

# Spec §2.2 truncation order: only the 5 v0 ORM-managed tables. The
# hypertable migration (0002) is exercised by the migration scenario
# under requires_timescaledb; the CRUD scenarios stick to plain PG.
_ACCEPTANCE_TABLES = (
    "trade_history",
    "position_lifecycle",
    "audit_log",
    "llm_call_log",
    "market_data_candles",
)


def _resolved_dsn() -> str:
    return os.environ.get(DSN_ENV_VAR, DEFAULT_DSN).strip() or DEFAULT_DSN


async def _ping(engine: AsyncEngine) -> bool:
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception:
        return False
    return True


class AcceptanceStorageEngine:
    """Mimic the ``StorageEngine`` shape consumed by ``transactional_session``.

    Production wires ``StorageEngine.from_config`` which loads
    ``config/system.yaml`` + ``POSTGRES_PASSWORD`` from env. The
    acceptance suite spins up its own engine against the dev DSN so
    it does not depend on the system.yaml secret being populated in
    a CI worker. The ``healthcheck`` mirrors the production helper
    so the health-snapshot scenario can probe the same surface as the
    daemon entry point.
    """

    def __init__(
        self,
        engine: AsyncEngine,
        session_factory: async_sessionmaker[AsyncSession],
    ) -> None:
        self._engine = engine
        self.session_factory = session_factory

    @property
    def engine(self) -> AsyncEngine:
        return self._engine

    async def healthcheck(self) -> bool:
        try:
            async with self._engine.connect() as conn:
                result = await conn.execute(text("SELECT 1"))
                value = result.scalar_one()
        except Exception:
            return False
        return bool(value == 1)


@pytest_asyncio.fixture
async def pg_engine() -> AsyncIterator[AsyncEngine]:
    """Bring up the five v0 ORM tables in the multica-postgres container.

    The fixture asserts every test starts with a clean slate; teardown
    truncates the tables so a re-run inside the same process is safe.
    """

    dsn = _resolved_dsn()
    engine = create_async_engine(dsn, future=True, pool_pre_ping=True)
    if not await _ping(engine):
        await engine.dispose()
        pytest.skip(SKIP_REASON)

    selective = MetaData()
    for orm in (
        MarketDataCandleORM,
        TradeHistoryORM,
        PositionLifecycleORM,
        AuditLogORM,
        LLMCallLogORM,
    ):
        table: Table = orm.__table__  # type: ignore[assignment]
        table.to_metadata(selective)

    async with engine.begin() as conn:
        await conn.run_sync(selective.create_all)

    async with engine.begin() as conn:
        for tbl in _ACCEPTANCE_TABLES:
            await conn.execute(text(f"TRUNCATE {tbl} RESTART IDENTITY"))

    try:
        yield engine
    finally:
        async with engine.begin() as conn:
            for tbl in _ACCEPTANCE_TABLES:
                await conn.execute(text(f"TRUNCATE {tbl}"))
        await engine.dispose()


@pytest_asyncio.fixture
async def pg_storage(pg_engine: AsyncEngine) -> AsyncIterator[AcceptanceStorageEngine]:
    factory: async_sessionmaker[AsyncSession] = async_sessionmaker(
        bind=pg_engine,
        expire_on_commit=False,
    )
    yield AcceptanceStorageEngine(pg_engine, factory)


__all__ = [
    "DEFAULT_DSN",
    "DSN_ENV_VAR",
    "SKIP_REASON",
    "AcceptanceStorageEngine",
]
