"""Shared fixtures for ``tests/unit/scheduler``.

Spec: ``docs/m2/scheduler_layer_contract.md`` §6.1 unit-test strategy.

The scheduler S1 unit tests use an in-memory SQLite engine for repo
round-trips so handler idempotency assertions hit the same code path
as production (audit_log queries via ``transactional_session`` /
``AuditLogRepo.fetch_by_stage``). Tests stay fast and hermetic — no
docker, no real PG.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest_asyncio
import yaml
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from ict_trader.scheduler.config import ScheduleConfig, SystemContext
from ict_trader.scheduler.deps import SchedulerDeps
from ict_trader.storage.models import Base


class _FakeStorageEngine:
    """Minimal ``StorageEngine``-shaped wrapper around a SQLite async engine.

    ``transactional_session(engine)`` only requires ``engine.session_factory``;
    ``health_check`` handler tests additionally exercise ``healthcheck()``.
    Attribute names match production ``StorageEngine`` so handler code is
    not aware it is talking to a fake.
    """

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self.session_factory = session_factory
        self._healthy = True

    async def healthcheck(self) -> bool:
        return self._healthy

    def set_healthy(self, value: bool) -> None:
        self._healthy = value


@pytest_asyncio.fixture
async def storage_engine() -> AsyncIterator[_FakeStorageEngine]:
    """Yield an in-memory SQLite async engine wrapped to look like ``StorageEngine``."""

    engine = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory: async_sessionmaker[AsyncSession] = async_sessionmaker(
        bind=engine, expire_on_commit=False
    )
    fake = _FakeStorageEngine(factory)
    try:
        yield fake
    finally:
        await engine.dispose()


@pytest_asyncio.fixture
async def schedule_config(tmp_path: Path) -> ScheduleConfig:
    """Minimal in-process schedule config covering the 8 v0 jobs."""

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
    return SystemContext(timezone="America/New_York", bar_freshness_threshold_seconds=180)


@pytest_asyncio.fixture
async def deps(
    storage_engine: _FakeStorageEngine,
    schedule_config: ScheduleConfig,
    system_context: SystemContext,
) -> SchedulerDeps:
    return SchedulerDeps(
        storage_engine=storage_engine,  # type: ignore[arg-type]
        schedule_config=schedule_config,
        system_context=system_context,
    )
