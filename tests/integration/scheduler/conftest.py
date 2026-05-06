"""Shared fixtures for scheduler integration tests.

Tests in this package require a live PostgreSQL 16 instance — the
APScheduler 3.x ``SQLAlchemyJobStore`` only supports the **sync**
``psycopg2`` driver (per ``docs/m2/scheduler_layer_contract.md`` §4.1),
so even though the rest of the project talks asyncpg this test
co-tenants with the existing storage PG container.

Activation:

- Set ``TIMESCALEDB_AVAILABLE=1`` and ``DATABASE_URL`` to the asyncpg
  URL that the storage tests already consume. The conftest derives the
  matching ``postgresql+psycopg2://`` URL for the jobstore.
- The ``clean_apscheduler_jobs`` fixture drops the ``apscheduler_jobs``
  table between tests so restart-recovery scenarios start from a known
  empty state.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
import yaml

REQUIRES_TIMESCALEDB_ENV_VAR = "TIMESCALEDB_AVAILABLE"
DATABASE_URL_ENV_VAR = "DATABASE_URL"


def _enabled() -> bool:
    return os.environ.get(REQUIRES_TIMESCALEDB_ENV_VAR) == "1"


def _to_psycopg2(url: str) -> str:
    if url.startswith("postgresql+psycopg2://"):
        return url
    if url.startswith("postgresql+asyncpg://"):
        return url.replace("postgresql+asyncpg://", "postgresql+psycopg2://", 1)
    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+psycopg2://", 1)
    return url


@pytest.fixture(scope="session")
def jobstore_url() -> str:
    if not _enabled():
        pytest.skip(
            f"{REQUIRES_TIMESCALEDB_ENV_VAR}!=1; scheduler PG integration tests "
            "require a running PostgreSQL instance (see docker/postgres-compose.yaml)",
        )
    raw = os.environ.get(DATABASE_URL_ENV_VAR)
    if not raw:
        pytest.skip(
            f"{DATABASE_URL_ENV_VAR} env var is not set; cannot connect to "
            "PostgreSQL for scheduler integration tests",
        )
    return _to_psycopg2(raw)


@pytest.fixture
def deps_factory_pg(
    tmp_path_factory: pytest.TempPathFactory,
) -> Callable[[], object]:
    """Build a ``SchedulerDeps`` for PG integration tests.

    The integration suite verifies the **jobstore** path; the storage
    engine never receives queries during ``service.start()`` (the
    handlers that DO talk to storage only fire at trigger time, which
    these tests don't reach). A minimal storage stub is enough.
    """

    from ict_trader.scheduler.config import ScheduleConfig, SystemContext
    from ict_trader.scheduler.deps import SchedulerDeps

    class _StubStorageEngine:
        async def healthcheck(self) -> bool:
            return True

        async def aclose(self) -> None:
            return None

    def factory() -> object:
        tmp = tmp_path_factory.mktemp("scheduler-int")
        schedule_yaml = tmp / "schedule.yaml"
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
        schedule_config = ScheduleConfig.from_yaml(Path(schedule_yaml))
        return SchedulerDeps(
            storage_engine=_StubStorageEngine(),  # type: ignore[arg-type]
            schedule_config=schedule_config,
            system_context=SystemContext(timezone="America/New_York"),
        )

    return factory


@pytest.fixture
def clean_apscheduler_jobs(jobstore_url: str) -> Iterator[None]:
    """Drop ``apscheduler_jobs`` before + after each test.

    APScheduler creates the table on first ``SQLAlchemyJobStore.start()``,
    so a fresh table is fine; the drop ensures restart-recovery tests do
    not see stale rows from a prior run.
    """

    import sqlalchemy as sa

    engine = sa.create_engine(jobstore_url)
    with engine.begin() as conn:
        conn.execute(sa.text("DROP TABLE IF EXISTS apscheduler_jobs"))
    engine.dispose()
    yield
    engine = sa.create_engine(jobstore_url)
    with engine.begin() as conn:
        conn.execute(sa.text("DROP TABLE IF EXISTS apscheduler_jobs"))
    engine.dispose()
