"""Unit tests for ``scheduler.service``.

Spec: ``docs/m2/scheduler_layer_contract.md`` §9 lifecycle interface
+ §10.2 acceptance:

> ``AsyncIOSchedulerService.list_jobs()`` 在启动后返回 8 个 ``JobInfo``
> (含 ``is_pending_handler`` 标记 5 个为 True).

Tests run against an ``AsyncIOScheduler`` backed by ``MemoryJobStore``
per spec §6.1 — same code path as production, no docker dependency.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import replace
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from apscheduler.executors.asyncio import AsyncIOExecutor
from apscheduler.jobstores.memory import MemoryJobStore
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from prometheus_client import CollectorRegistry

from ict_trader.scheduler.deps import SchedulerDeps
from ict_trader.scheduler.runner import current_runtime
from ict_trader.scheduler.service import (
    RUN_JOB_FUNC_REF,
    AsyncIOSchedulerService,
)


@pytest_asyncio.fixture
async def service(
    deps: SchedulerDeps,
) -> AsyncIterator[AsyncIOSchedulerService]:
    AsyncIOSchedulerService._reset_for_test()
    notification_client = AsyncMock()
    deps_with_notif = replace(deps, notification_client=notification_client)
    scheduler = AsyncIOScheduler(
        jobstores={"default": MemoryJobStore()},
        executors={"default": AsyncIOExecutor()},
        timezone=deps_with_notif.system_context.timezone,
    )
    instance = AsyncIOSchedulerService._from_components(
        scheduler=scheduler,
        deps=deps_with_notif,
        metrics_registry=CollectorRegistry(),
    )
    try:
        yield instance
    finally:
        await instance.shutdown(wait=False)
        AsyncIOSchedulerService._reset_for_test()


@pytest.mark.asyncio
async def test_start_registers_eight_jobs(
    service: AsyncIOSchedulerService,
) -> None:
    await service.start()
    jobs = service.list_jobs()
    assert len(jobs) == 8
    job_ids = {info.job_id for info in jobs}
    assert job_ids == {
        "daily_bias",
        "session_bias",
        "orderflow",
        "ny_flatten",
        "daily_review",
        "weekly_review",
        "health_check",
        "cost_report",
    }


@pytest.mark.asyncio
async def test_list_jobs_no_pending_handlers_after_inn189(
    service: AsyncIOSchedulerService,
) -> None:
    """INN-189 promoted every yaml-listed job to a real handler — no pending left."""

    await service.start()
    jobs = service.list_jobs()
    pending = {info.job_id for info in jobs if info.is_pending_handler}
    assert pending == set()
    ready = {info.job_id for info in jobs if not info.is_pending_handler}
    assert ready == {
        "daily_bias",
        "ny_flatten",
        "health_check",
        "session_bias",
        "orderflow",
        "daily_review",
        "weekly_review",
        "cost_report",
    }


@pytest.mark.asyncio
async def test_jobs_use_string_runner_func_ref(
    service: AsyncIOSchedulerService,
) -> None:
    await service.start()
    for job in service._scheduler.get_jobs():
        assert job.func_ref == RUN_JOB_FUNC_REF
        assert job.args == (job.id,) or list(job.args) == [job.id]


@pytest.mark.asyncio
async def test_get_next_run_time_returns_future(
    service: AsyncIOSchedulerService,
) -> None:
    await service.start()
    next_run = service.get_next_run_time("health_check")
    assert next_run is not None
    assert next_run.tzinfo is not None


@pytest.mark.asyncio
async def test_get_next_run_time_unknown_job_returns_none(
    service: AsyncIOSchedulerService,
) -> None:
    await service.start()
    assert service.get_next_run_time("ghost") is None


@pytest.mark.asyncio
async def test_pause_and_resume(service: AsyncIOSchedulerService) -> None:
    await service.start()
    await service.pause()
    assert service._scheduler.state == 2  # STATE_PAUSED
    await service.resume()
    assert service._scheduler.state == 1  # STATE_RUNNING


@pytest.mark.asyncio
async def test_pause_job_resume_job(service: AsyncIOSchedulerService) -> None:
    await service.start()
    await service.pause_job("daily_bias")
    job = service._scheduler.get_job("daily_bias")
    assert job is not None
    assert job.next_run_time is None  # paused
    await service.resume_job("daily_bias")
    job = service._scheduler.get_job("daily_bias")
    assert job is not None
    assert job.next_run_time is not None


@pytest.mark.asyncio
async def test_reschedule_job_with_string_cron(
    service: AsyncIOSchedulerService,
) -> None:
    await service.start()
    await service.reschedule_job(
        "daily_bias",
        trigger_spec={
            "kind": "cron",
            "cron_expressions": ["30 0 * * *"],
            "timezone": "America/New_York",
        },
    )
    job = service._scheduler.get_job("daily_bias")
    assert job is not None
    assert isinstance(job.trigger, CronTrigger)


@pytest.mark.asyncio
async def test_shutdown_clears_active_runtime(
    service: AsyncIOSchedulerService,
) -> None:
    await service.start()
    assert current_runtime() is not None
    await service.shutdown(wait=False)
    assert current_runtime() is None
    assert not service.running


@pytest.mark.asyncio
async def test_shutdown_when_not_started_is_noop(
    service: AsyncIOSchedulerService,
) -> None:
    await service.shutdown(wait=False)  # before start, no-op


@pytest.mark.asyncio
async def test_start_is_idempotent(service: AsyncIOSchedulerService) -> None:
    await service.start()
    await service.start()  # second call must not double-add jobs
    assert len(service.list_jobs()) == 8


@pytest.mark.asyncio
async def test_from_config_singleton_enforced(deps: SchedulerDeps) -> None:
    AsyncIOSchedulerService._reset_for_test()
    try:
        # Construct one via _from_components which also installs the singleton.
        scheduler = AsyncIOScheduler(
            jobstores={"default": MemoryJobStore()},
            executors={"default": AsyncIOExecutor()},
            timezone=deps.system_context.timezone,
        )
        AsyncIOSchedulerService._from_components(
            scheduler=scheduler,
            deps=deps,
            metrics_registry=CollectorRegistry(),
        )
        with pytest.raises(RuntimeError, match="already instantiated"):
            AsyncIOSchedulerService.from_config(
                deps=deps,
                jobstore_url="postgresql+psycopg2://localhost/unused",
            )
    finally:
        AsyncIOSchedulerService._reset_for_test()


@pytest.mark.asyncio
async def test_state_gauge_flips_to_one_on_start(
    service: AsyncIOSchedulerService,
) -> None:
    await service.start()
    # The EVENT_SCHEDULER_STARTED listener fires synchronously inside start().
    metrics = service.metrics
    # The gauge should now be 1 (the scheduler is running).
    sample = service._listeners._metrics.scheduler_state._value.get()  # type: ignore[attr-defined]
    assert sample == 1.0
    assert metrics.scheduler_state is service._listeners._metrics.scheduler_state


@pytest.mark.asyncio
async def test_state_gauge_flips_to_zero_on_shutdown(
    service: AsyncIOSchedulerService,
) -> None:
    await service.start()
    await service.shutdown(wait=False)
    sample = service._listeners._metrics.scheduler_state._value.get()  # type: ignore[attr-defined]
    assert sample == 0.0
