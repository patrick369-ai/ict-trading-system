"""Shared fixtures for storage integration tests.

Tests in this package require a live PostgreSQL 16 instance with the
``timescaledb`` and ``vector`` extensions available. Per
``docs/m2/storage_layer_contract.md`` §7.2, that means running the
``timescale/timescaledb-ha:pg16`` image (see ``docker/postgres-compose.yaml``).

Activation:

- Set ``TIMESCALEDB_AVAILABLE=1`` and ``DATABASE_URL`` to the asyncpg URL
  of a freshly-started PG that the test may freely upgrade / downgrade.
- The ``clean_schema`` fixture defensively drops everything the
  migrations could have created so the suite can be re-run against the
  same container without intermediate cleanup.
"""

from __future__ import annotations

import asyncio
import os
import pathlib
from collections.abc import AsyncIterator, Iterator

import pytest
import pytest_asyncio

REQUIRES_TIMESCALEDB_ENV_VAR = "TIMESCALEDB_AVAILABLE"
DATABASE_URL_ENV_VAR = "DATABASE_URL"
REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
ALEMBIC_INI_PATH = REPO_ROOT / "migrations" / "alembic.ini"


def _timescaledb_enabled() -> bool:
    return os.environ.get(REQUIRES_TIMESCALEDB_ENV_VAR) == "1"


def _to_asyncpg(url: str) -> str:
    if url.startswith("postgresql+asyncpg://"):
        return url
    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+asyncpg://", 1)
    return url


def _to_asyncpg_dsn(url: str) -> str:
    """Return a DSN that the bare ``asyncpg`` driver accepts (no SQLAlchemy prefix)."""
    if url.startswith("postgresql+asyncpg://"):
        return url.replace("postgresql+asyncpg://", "postgresql://", 1)
    return url


@pytest.fixture(scope="session")
def database_url() -> str:
    if not _timescaledb_enabled():
        pytest.skip(
            "TIMESCALEDB_AVAILABLE!=1; storage integration tests require a "
            "running PostgreSQL with TimescaleDB + pgvector "
            "(see docker/postgres-compose.yaml)",
        )
    url = os.environ.get(DATABASE_URL_ENV_VAR)
    if not url:
        pytest.skip(
            f"{DATABASE_URL_ENV_VAR} env var is not set; cannot connect to "
            "ephemeral PostgreSQL for storage integration tests",
        )
    return _to_asyncpg(url)


@pytest.fixture
def alembic_config(database_url: str) -> Iterator[object]:
    """Build a fresh ``alembic.config.Config`` bound to the live PG URL.

    The DATABASE_URL env is set so ``migrations/env.py`` resolves the
    asyncpg URL the same way it would in production.
    """
    from alembic.config import Config as AlembicConfig

    if not ALEMBIC_INI_PATH.exists():
        pytest.fail(f"alembic.ini not found at {ALEMBIC_INI_PATH}")

    previous = os.environ.get(DATABASE_URL_ENV_VAR)
    os.environ[DATABASE_URL_ENV_VAR] = database_url
    try:
        cfg = AlembicConfig(str(ALEMBIC_INI_PATH))
        cfg.set_main_option("script_location", str(ALEMBIC_INI_PATH.parent))
        yield cfg
    finally:
        if previous is None:
            os.environ.pop(DATABASE_URL_ENV_VAR, None)
        else:
            os.environ[DATABASE_URL_ENV_VAR] = previous


async def _wipe_async(dsn: str) -> None:
    import asyncpg  # type: ignore[import-untyped]

    conn = await asyncpg.connect(dsn=dsn)
    try:
        timescaledb_present = await conn.fetchval(
            "SELECT 1 FROM pg_extension WHERE extname='timescaledb'",
        )
        candles_present = await conn.fetchval(
            "SELECT 1 FROM pg_tables WHERE tablename='market_data_candles'",
        )
        if timescaledb_present is not None and candles_present is not None:
            await conn.execute(
                "SELECT remove_compression_policy("
                "  'market_data_candles', if_exists => TRUE);",
            )
            await conn.execute(
                "SELECT remove_retention_policy("
                "  'market_data_candles', if_exists => TRUE);",
            )
        for table in (
            "notification_dlq",
            "llm_call_log",
            "audit_log",
            "position_lifecycle",
            "trade_history",
            "market_data_candles",
            "alembic_version",
        ):
            await conn.execute(f"DROP TABLE IF EXISTS {table} CASCADE;")
        await conn.execute("DROP EXTENSION IF EXISTS vector;")
        await conn.execute("DROP EXTENSION IF EXISTS timescaledb CASCADE;")
    finally:
        await conn.close()


async def _wipe_and_prepare(dsn: str) -> None:
    """Wipe schema, then pre-create ``alembic_version`` for upgrade head."""

    await _wipe_async(dsn)
    await _pre_create_alembic_version(dsn)


@pytest.fixture
def clean_schema(database_url: str) -> Iterator[None]:
    dsn = _to_asyncpg_dsn(database_url)
    asyncio.run(_wipe_and_prepare(dsn))
    yield
    asyncio.run(_wipe_async(dsn))


async def _pre_create_alembic_version(dsn: str) -> None:
    """Pre-create ``alembic_version`` with a wider ``version_num`` column.

    Workaround for an A1 migration bug: revision identifiers like
    ``0002_create_hypertable_market_data_candles`` (42 chars) exceed
    alembic's default ``varchar(32)`` column, causing
    ``StringDataRightTruncationError`` on the second migration step. By
    creating the table up front with ``varchar(255)`` we let alembic use
    the existing table without altering its schema.

    TODO(A1-followup): rename migration revisions to short identifiers
    (e.g. ``0001`` / ``0002``) or extend ``env.py`` to widen the column,
    then drop this workaround. Tracked as a comment on the A2 issue.
    """

    import asyncpg

    conn = await asyncpg.connect(dsn=dsn)
    try:
        await conn.execute(
            "CREATE TABLE IF NOT EXISTS alembic_version ("
            "  version_num VARCHAR(255) NOT NULL,"
            "  CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)"
            ")",
        )
    finally:
        await conn.close()


@pytest.fixture
def migrated_pg(
    alembic_config: object,
    clean_schema: None,
) -> Iterator[None]:
    """Run ``alembic upgrade head`` over a freshly cleaned schema.

    Repo integration tests need the full schema (extensions + 6 tables +
    hypertable + policies) but do not need the upgrade ↔ downgrade
    round-trip; this fixture is the minimal "schema present, ready for
    repo CRUD" precondition. ``clean_schema`` already pre-creates
    ``alembic_version`` with a wide-enough column.
    """

    from alembic import command

    command.upgrade(alembic_config, "head")  # type: ignore[arg-type]
    yield


@pytest_asyncio.fixture
async def pg_session(
    database_url: str,
    migrated_pg: None,
) -> AsyncIterator[object]:
    """Yield a SQLAlchemy ``AsyncSession`` bound to the migrated PG.

    Per-test engine + session — repo tests don't need a long-lived pool
    and a fresh engine ensures connection-level state doesn't leak
    between tests.
    """

    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    engine = create_async_engine(database_url, future=True)
    factory = async_sessionmaker(bind=engine, expire_on_commit=False)
    try:
        async with factory() as session:
            yield session
    finally:
        await engine.dispose()
