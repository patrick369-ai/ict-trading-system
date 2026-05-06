"""``AsyncIOSchedulerService`` — S2 lifecycle wrapper.

Per ``docs/m2/scheduler_layer_contract.md`` §9.1 / §10.2 this module
ships the long-lived service that the CLI / paper-run daemon talks to.
It owns:

- the APScheduler ``AsyncIOScheduler`` instance
- the ``SQLAlchemyJobStore`` (PG, sync ``psycopg2`` driver — spec §4.1)
- the ``AsyncIOExecutor`` for ``async def`` handlers
- the listener set + Prometheus metric registration (spec §7 / §8)
- the active runtime that :func:`run_job_by_name` looks up at trigger time

The class is a process-singleton (``_instance`` slot) so the daemon
cannot accidentally spin up two schedulers and double-fire jobs. Tests
that need a clean fixture call :meth:`_reset_for_test`.

Tests that want an in-memory ``MemoryJobStore`` go through
:meth:`_from_components`, which accepts a fully-built
``AsyncIOScheduler`` so the unit-test conftest can keep the spec §6.1
fast hermetic shape.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from apscheduler.executors.asyncio import AsyncIOExecutor
from apscheduler.jobstores.sqlalchemy import SQLAlchemyJobStore
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.base import BaseTrigger
from apscheduler.triggers.combining import OrTrigger
from apscheduler.triggers.cron import CronTrigger
from prometheus_client import CollectorRegistry

from ict_trader.scheduler.config import JobScheduleEntry, TriggerSpec
from ict_trader.scheduler.deps import SchedulerDeps
from ict_trader.scheduler.handlers import PendingHandler
from ict_trader.scheduler.jobs import build_registry
from ict_trader.scheduler.listeners import (
    DEFAULT_CONSECUTIVE_FAIL_ALERT_THRESHOLD,
    SchedulerListenerSet,
)
from ict_trader.scheduler.metrics import SchedulerMetrics, create_scheduler_metrics
from ict_trader.scheduler.registry import JobRegistry
from ict_trader.scheduler.runner import (
    ActiveRuntime,
    clear_active_runtime,
    set_active_runtime,
)
from ict_trader.scheduler.types import JobInfo

__all__ = [
    "RUN_JOB_FUNC_REF",
    "AsyncIOSchedulerService",
]


_logger = logging.getLogger("ict_trader.scheduler.service")

# Spec §4.3: APScheduler stores only the string reference; the live
# handler is looked up at dispatch time via ``JobRegistry``.
RUN_JOB_FUNC_REF = "ict_trader.scheduler.runner:run_job_by_name"


class AsyncIOSchedulerService:
    """Lifecycle wrapper around ``AsyncIOScheduler``."""

    _instance: AsyncIOSchedulerService | None = None

    def __init__(
        self,
        *,
        scheduler: AsyncIOScheduler,
        deps: SchedulerDeps,
        metrics: SchedulerMetrics,
        consecutive_fail_alert_threshold: int = DEFAULT_CONSECUTIVE_FAIL_ALERT_THRESHOLD,
    ) -> None:
        self._scheduler = scheduler
        self._deps = deps
        self._metrics = metrics
        self._registry: JobRegistry | None = None
        self._listeners = SchedulerListenerSet(
            scheduler=scheduler,
            deps=deps,
            metrics=metrics,
            consecutive_fail_alert_threshold=consecutive_fail_alert_threshold,
        )
        self._started = False

    # ----- factories ------------------------------------------------

    @classmethod
    def from_config(
        cls,
        *,
        deps: SchedulerDeps,
        jobstore_url: str,
        metrics_registry: CollectorRegistry | None = None,
        consecutive_fail_alert_threshold: int = DEFAULT_CONSECUTIVE_FAIL_ALERT_THRESHOLD,
    ) -> AsyncIOSchedulerService:
        """Production factory: PG-backed jobstore + AsyncIOExecutor.

        ``jobstore_url`` must be the **sync** ``postgresql+psycopg2://``
        URL (spec §4.1). Using an async driver here breaks
        APScheduler 3.x's ``SQLAlchemyJobStore`` which only supports
        sync engines.
        """

        if cls._instance is not None:
            raise RuntimeError(
                "AsyncIOSchedulerService already instantiated; call "
                "_reset_for_test() in tests or shutdown the existing service "
                "before re-creating",
            )
        scheduler = _build_async_scheduler(
            jobstores={"default": SQLAlchemyJobStore(url=jobstore_url)},
            timezone=deps.system_context.timezone,
        )
        instance = cls(
            scheduler=scheduler,
            deps=deps,
            metrics=create_scheduler_metrics(metrics_registry),
            consecutive_fail_alert_threshold=consecutive_fail_alert_threshold,
        )
        cls._instance = instance
        return instance

    @classmethod
    def _from_components(
        cls,
        *,
        scheduler: AsyncIOScheduler,
        deps: SchedulerDeps,
        metrics: SchedulerMetrics | None = None,
        metrics_registry: CollectorRegistry | None = None,
        consecutive_fail_alert_threshold: int = DEFAULT_CONSECUTIVE_FAIL_ALERT_THRESHOLD,
        register_singleton: bool = True,
    ) -> AsyncIOSchedulerService:
        """Test-friendly factory: caller pre-builds the ``AsyncIOScheduler``.

        Used by ``tests/unit/scheduler`` to swap the PG ``SQLAlchemyJobStore``
        for ``MemoryJobStore`` while keeping the full lifecycle surface.
        Pass ``register_singleton=False`` when several test modules need
        their own service in the same process without tripping the
        global ``_instance`` slot.
        """

        metrics_obj = metrics or create_scheduler_metrics(
            metrics_registry or CollectorRegistry(),
        )
        instance = cls(
            scheduler=scheduler,
            deps=deps,
            metrics=metrics_obj,
            consecutive_fail_alert_threshold=consecutive_fail_alert_threshold,
        )
        if register_singleton:
            cls._instance = instance
        return instance

    @classmethod
    def _reset_for_test(cls) -> None:
        """Drop the singleton + clear the active runtime. Tests only."""

        cls._instance = None
        clear_active_runtime()

    # ----- lifecycle ------------------------------------------------

    async def start(self) -> None:
        """Wire jobs from yaml + registry, register listeners, start scheduler."""

        if self._started:
            return
        registry = build_registry(self._deps)
        self._validate_registry_against_config(registry)
        self._registry = registry
        set_active_runtime(ActiveRuntime(deps=self._deps, registry=registry))
        self._listeners.register()
        self._wire_jobs(registry)
        self._scheduler.start()
        self._started = True

    async def shutdown(self, *, wait: bool = True) -> None:
        """Stop the scheduler then drain any in-flight listener tasks.

        ``AsyncIOScheduler.shutdown`` is wrapped with
        ``call_soon_threadsafe`` (apscheduler/schedulers/asyncio.py), so the
        actual state transition + ``EVENT_SCHEDULER_SHUTDOWN`` dispatch
        runs on the next event-loop iteration. We yield in a short budget
        loop so callers observing ``service.running`` see the final state.
        """

        if not self._started:
            clear_active_runtime()
            return
        try:
            if self._scheduler.running:
                self._scheduler.shutdown(wait=wait)
                for _ in range(40):
                    await asyncio.sleep(0.05)
                    if not self._scheduler.running:
                        break
        except Exception:
            _logger.exception("scheduler_shutdown_error")
        await self._listeners.drain_pending()
        self._started = False
        clear_active_runtime()

    async def pause(self) -> None:
        self._scheduler.pause()

    async def resume(self) -> None:
        self._scheduler.resume()

    async def pause_job(self, job_id: str) -> None:
        self._scheduler.pause_job(job_id)

    async def resume_job(self, job_id: str) -> None:
        self._scheduler.resume_job(job_id)

    async def reschedule_job(
        self,
        job_id: str,
        *,
        trigger_spec: dict[str, Any],
    ) -> None:
        """Replace a job's trigger from a yaml-shaped ``trigger_spec`` dict.

        The dict is the same shape ``ScheduleConfig`` accepts: a string
        cron expression, or a list of cron strings. Timezone defaults to
        the service's configured timezone.
        """

        spec = TriggerSpec.model_validate(trigger_spec)
        trigger = _build_trigger(spec)
        self._scheduler.reschedule_job(job_id, trigger=trigger)

    def list_jobs(self) -> list[JobInfo]:
        """Snapshot APScheduler's jobs into ``JobInfo`` records."""

        registry = self._registry
        infos: list[JobInfo] = []
        for job in self._scheduler.get_jobs():
            handler_class = "Unknown"
            is_pending = False
            if registry is not None:
                try:
                    handler = registry.get(job.id)
                except KeyError:
                    handler = None
                if handler is not None:
                    handler_class = type(handler).__name__
                    is_pending = isinstance(handler, PendingHandler)
            infos.append(
                JobInfo(
                    job_id=job.id,
                    job_name=job.name or job.id,
                    handler_class=handler_class,
                    next_run_time=job.next_run_time,
                    is_pending_handler=is_pending,
                ),
            )
        return infos

    def get_next_run_time(self, job_id: str) -> datetime | None:
        job = self._scheduler.get_job(job_id)
        if job is None:
            return None
        next_run: datetime | None = job.next_run_time
        return next_run

    @property
    def running(self) -> bool:
        return bool(self._started and self._scheduler.running)

    @property
    def metrics(self) -> SchedulerMetrics:
        return self._metrics

    @property
    def listeners(self) -> SchedulerListenerSet:
        return self._listeners

    @property
    def registry(self) -> JobRegistry | None:
        return self._registry

    async def drain_pending_listener_tasks(self) -> None:
        """Public hook tests use to flush in-flight listener tasks."""

        await self._listeners.drain_pending()

    # ----- internals ------------------------------------------------

    def _validate_registry_against_config(self, registry: JobRegistry) -> None:
        names = self._deps.schedule_config.job_names()
        for name in names:
            try:
                registry.get(name)
            except KeyError as exc:
                raise RuntimeError(
                    f"job {name!r} is in schedule config but not in registry; "
                    "either add a handler module or update PENDING_JOB_OWNERS",
                ) from exc

    def _wire_jobs(self, registry: JobRegistry) -> None:
        for entry in self._deps.schedule_config.jobs:
            handler = registry.get(entry.job_name)
            del handler  # registry membership already validated; APScheduler
            #              receives only the string runner reference.
            trigger = _build_trigger(entry.trigger)
            self._scheduler.add_job(
                func=RUN_JOB_FUNC_REF,
                trigger=trigger,
                args=[entry.job_name],
                id=entry.job_name,
                name=entry.job_name,
                misfire_grace_time=entry.misfire_grace_time_seconds,
                coalesce=entry.coalesce,
                max_instances=entry.max_instances,
                replace_existing=True,
            )


def _build_async_scheduler(
    *,
    jobstores: dict[str, Any],
    timezone: str,
) -> AsyncIOScheduler:
    """Construct an ``AsyncIOScheduler`` with the locked v0 wiring."""

    return AsyncIOScheduler(
        jobstores=jobstores,
        executors={"default": AsyncIOExecutor()},
        timezone=ZoneInfo(timezone),
    )


def _build_trigger(spec: TriggerSpec) -> BaseTrigger:
    """Translate a parsed ``TriggerSpec`` into an APScheduler trigger."""

    triggers = [
        CronTrigger.from_crontab(expr, timezone=spec.timezone)
        for expr in spec.cron_expressions
    ]
    if spec.kind == "or_cron" or len(triggers) > 1:
        return OrTrigger(triggers)
    return triggers[0]


# Re-exported for symmetry with other lifecycle-friendly modules.
async def _noop() -> None:  # pragma: no cover — placeholder for future hooks
    await asyncio.sleep(0)


_ = JobScheduleEntry  # silence unused-import warning while keeping public surface
