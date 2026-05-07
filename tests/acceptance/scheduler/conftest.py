"""Real-PG fixtures for the INN-185 Scheduler S3 acceptance suite.

The acceptance scope (per ``docs/m2/scheduler_layer_contract.md`` §10.3)
exercises the full lifecycle service end-to-end against the real
APScheduler ``SQLAlchemyJobStore`` (sync ``psycopg2`` driver — spec
§4.1) plus a SQLite-backed ``StorageEngine`` standin so handler
``audit_log`` writes still hit a transactional repo.

Activation
----------

The suite reuses the in-house ``multica-postgres-1`` container
(``pgvector/pgvector:pg17``) for the jobstore. The job rows live in the
APScheduler-managed ``apscheduler_jobs`` table — TimescaleDB is **not**
required (per spec §4.5 the table sits outside Alembic migrations).

- ``ICT_SCHEDULER_PG_DSN`` — psycopg2-style URL (default
  ``postgresql+psycopg2://multica:multica@localhost:5432/ict_qa_replay``).
  Skip the suite when the DSN is unreachable.
- The ``clean_apscheduler_jobs`` fixture drops the
  ``apscheduler_jobs`` table before + after each test so restart-recovery
  scenarios start from a known empty state.

The handler stack (``daily_bias`` / ``health_check`` / ``ny_flatten``)
writes audit entries via ``transactional_session(storage_engine)``;
because the scheduler scope here is the full lifecycle, these tests
hand the handlers a SQLite in-memory ``StorageEngine`` standin so the
audit_log path round-trips without coupling the scheduler suite to the
storage A4 conftest.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest
import pytest_asyncio
import sqlalchemy as sa
import yaml
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from ict_trader.scheduler.config import ScheduleConfig, SystemContext
from ict_trader.scheduler.deps import SchedulerDeps
from ict_trader.storage.models import Base

DEFAULT_SCHEDULER_DSN = (
    "postgresql+psycopg2://multica:multica@localhost:5432/ict_qa_replay"
)
DSN_ENV_VAR = "ICT_SCHEDULER_PG_DSN"
SKIP_REASON = (
    f"{DSN_ENV_VAR} unreachable; scheduler S3 acceptance needs the "
    "multica-postgres docker container running on the configured DSN. "
    "See tests/acceptance/scheduler/conftest.py."
)


def _resolved_dsn() -> str:
    return os.environ.get(DSN_ENV_VAR, DEFAULT_SCHEDULER_DSN).strip() or DEFAULT_SCHEDULER_DSN


def _ping(dsn: str) -> bool:
    try:
        engine = sa.create_engine(dsn)
        try:
            with engine.connect() as conn:
                conn.execute(sa.text("SELECT 1"))
        finally:
            engine.dispose()
    except Exception:
        return False
    return True


@pytest.fixture(scope="session")
def jobstore_url() -> str:
    dsn = _resolved_dsn()
    if not _ping(dsn):
        pytest.skip(SKIP_REASON)
    return dsn


@pytest.fixture
def clean_apscheduler_jobs(jobstore_url: str) -> Iterator[None]:
    """Drop ``apscheduler_jobs`` before + after each test."""

    engine = sa.create_engine(jobstore_url)
    with engine.begin() as conn:
        conn.execute(sa.text("DROP TABLE IF EXISTS apscheduler_jobs"))
    engine.dispose()
    yield
    engine = sa.create_engine(jobstore_url)
    with engine.begin() as conn:
        conn.execute(sa.text("DROP TABLE IF EXISTS apscheduler_jobs"))
    engine.dispose()


class _AcceptanceStorageEngine:
    """SQLite-backed standin for ``StorageEngine`` used by handler audit writes.

    ``transactional_session`` only consumes ``session_factory`` and the
    ``health_check`` handler additionally calls ``healthcheck()``.
    Both attributes are mirrored here so handler code is not aware it
    is talking to a fake.
    """

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self.session_factory = session_factory
        self._healthy = True

    async def healthcheck(self) -> bool:
        return self._healthy

    def set_healthy(self, value: bool) -> None:
        self._healthy = value


@pytest_asyncio.fixture
async def storage_standin() -> AsyncIterator[_AcceptanceStorageEngine]:
    """Yield an in-memory SQLite engine wrapped to look like ``StorageEngine``."""

    engine = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory: async_sessionmaker[AsyncSession] = async_sessionmaker(
        bind=engine, expire_on_commit=False
    )
    fake = _AcceptanceStorageEngine(factory)
    try:
        yield fake
    finally:
        await engine.dispose()


@pytest_asyncio.fixture
async def schedule_config(tmp_path: Path) -> ScheduleConfig:
    """Minimal in-process schedule config covering the 8 v0 jobs.

    Mirrors ``config/schedule.yaml`` so the acceptance suite exercises
    the same cron expressions production reads.
    """

    schedule_yaml = tmp_path / "schedule.yaml"
    schedule_yaml.write_text(
        yaml.safe_dump(
            {
                "schedule": {
                    "daily_bias": "0 0 * * *",
                    "session_bias": ["0 2 * * *", "0 7 * * *", "0 13 * * *"],
                    "orderflow": "*/15 * * * *",
                    "ny_flatten": "55 15 * * 1-5",
                    "daily_review": "0 16 * * *",
                    "weekly_review": "0 17 * * 5",
                    "health_check": "* * * * *",
                    "cost_report": "0 0 1 * *",
                },
            },
        ),
    )
    return ScheduleConfig.from_yaml(schedule_yaml)


@pytest_asyncio.fixture
async def system_context() -> SystemContext:
    return SystemContext(
        timezone="America/New_York",
        bar_freshness_threshold_seconds=180,
    )


@pytest_asyncio.fixture
async def acceptance_deps(
    storage_standin: _AcceptanceStorageEngine,
    schedule_config: ScheduleConfig,
    system_context: SystemContext,
) -> SchedulerDeps:
    return SchedulerDeps(
        storage_engine=storage_standin,  # type: ignore[arg-type]
        schedule_config=schedule_config,
        system_context=system_context,
    )


