"""APScheduler event listeners (S2, v4 drop-Redis form).

Per ``docs/m2/scheduler_layer_contract.md`` §7.1 the lifecycle service
attaches one callback per APScheduler event class:

| Event                       | listener responsibility                                  |
| --------------------------- | -------------------------------------------------------- |
| ``EVENT_JOB_EXECUTED``      | inc ``scheduler_jobs_total{status=ok/skipped/no_op}``    |
|                             | observe duration histogram, reset failure streak         |
| ``EVENT_JOB_ERROR``         | distinguish ``JobNotReadyError`` → ``pending_skip``;     |
|                             | otherwise inc ``error``, bump streak, escalate via       |
|                             | ``NotificationClient`` per §7.2 urgency table            |
| ``EVENT_JOB_MISSED``        | inc ``missed`` + ``scheduler_job_misfire_total``         |
| ``EVENT_JOB_MAX_INSTANCES`` | inc ``max_instances_reached``, alert ``urgency=high``    |
| ``EVENT_SCHEDULER_STARTED`` | flip ``scheduler_state`` Gauge → 1                       |
| ``EVENT_SCHEDULER_SHUTDOWN``| flip ``scheduler_state`` Gauge → 0                       |

**v4 drop-Redis drift cleanup**: alerts are pushed to
``deps.notification_client.enqueue`` (the durable PG-backed queue
contract per ``notification_layer_contract.md`` §3.4) instead of the
v3 ``RedisQueue.push("queue:notif", ...)`` path. v0 deps stub the
client; production wiring lands in INN-EXEC-N1.

Listener callbacks are sync (APScheduler dispatches synchronously).
The async work (audit_log writes + notification enqueue) is scheduled
on the running asyncio event loop via ``loop.create_task`` and
tracked so :meth:`SchedulerListenerSet.drain_pending` can flush them
during service shutdown / test teardown.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Coroutine
from datetime import UTC, datetime
from typing import Any, Literal

from apscheduler.events import (
    EVENT_JOB_ERROR,
    EVENT_JOB_EXECUTED,
    EVENT_JOB_MAX_INSTANCES,
    EVENT_JOB_MISSED,
    EVENT_SCHEDULER_SHUTDOWN,
    EVENT_SCHEDULER_STARTED,
    JobExecutionEvent,
    SchedulerEvent,
)
from apscheduler.schedulers.base import BaseScheduler
from pydantic import BaseModel, ConfigDict, Field

from ict_trader.scheduler.audit import record_scheduler_event
from ict_trader.scheduler.deps import SchedulerDeps
from ict_trader.scheduler.metrics import SchedulerMetrics
from ict_trader.scheduler.types import JobNotReadyError, JobResult

__all__ = [
    "DEFAULT_CONSECUTIVE_FAIL_ALERT_THRESHOLD",
    "NY_FLATTEN_JOB_NAME",
    "SchedulerAlertRequest",
    "SchedulerListenerSet",
]


_logger = logging.getLogger("ict_trader.scheduler.listeners")

DEFAULT_CONSECUTIVE_FAIL_ALERT_THRESHOLD = 3
NY_FLATTEN_JOB_NAME = "ny_flatten"

SchedulerAlertUrgency = Literal["info", "warning", "urgent", "high", "critical"]


class SchedulerAlertRequest(BaseModel):
    """Request body the scheduler hands to ``NotificationClient.enqueue``.

    Mirrors the spec §7.2 alert payload shape. Defining it here (rather
    than importing from ``ict_trader.notification``) keeps the scheduler
    de-coupled from the notification module's still-pending v0
    implementation; once INN-EXEC-N1 lands the real
    ``NotificationEnqueueRequest``, this class can be retired in favour
    of importing it.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    channel: Literal["feishu"] = "feishu"
    urgency: SchedulerAlertUrgency
    event_kind: str = "scheduler_alert"
    payload: dict[str, Any] = Field(default_factory=dict)


class SchedulerListenerSet:
    """Bundle of APScheduler listeners + the in-memory failure streak counter.

    One instance per scheduler. Idempotent ``register()`` so the same
    listener set cannot be attached twice (which would double-count
    metrics + double-fire alerts).
    """

    def __init__(
        self,
        *,
        scheduler: BaseScheduler,
        deps: SchedulerDeps,
        metrics: SchedulerMetrics,
        consecutive_fail_alert_threshold: int = DEFAULT_CONSECUTIVE_FAIL_ALERT_THRESHOLD,
    ) -> None:
        self._scheduler = scheduler
        self._deps = deps
        self._metrics = metrics
        self._threshold = consecutive_fail_alert_threshold
        self._failure_streaks: dict[str, int] = {}
        self._pending_tasks: set[asyncio.Task[None]] = set()
        self._registered = False

    def register(self) -> None:
        """Attach the six listener callbacks. Idempotent."""

        if self._registered:
            return
        self._scheduler.add_listener(self._on_executed, EVENT_JOB_EXECUTED)
        self._scheduler.add_listener(self._on_error, EVENT_JOB_ERROR)
        self._scheduler.add_listener(self._on_missed, EVENT_JOB_MISSED)
        self._scheduler.add_listener(
            self._on_max_instances, EVENT_JOB_MAX_INSTANCES
        )
        self._scheduler.add_listener(
            self._on_scheduler_started, EVENT_SCHEDULER_STARTED
        )
        self._scheduler.add_listener(
            self._on_scheduler_shutdown, EVENT_SCHEDULER_SHUTDOWN
        )
        self._registered = True

    @property
    def consecutive_fail_alert_threshold(self) -> int:
        return self._threshold

    def failure_streak(self, job_name: str) -> int:
        """Inspect the current streak; tests + diagnostics only."""

        return self._failure_streaks.get(job_name, 0)

    async def drain_pending(self) -> None:
        """Await all in-flight async listener tasks. Service-shutdown helper."""

        while self._pending_tasks:
            tasks = tuple(self._pending_tasks)
            await asyncio.gather(*tasks, return_exceptions=True)

    # ----- listener callbacks (sync) --------------------------------

    def _on_executed(self, event: JobExecutionEvent) -> None:
        retval = getattr(event, "retval", None)
        if not isinstance(retval, JobResult):
            _logger.warning(
                "scheduler_executed_without_jobresult",
                extra={"job_id": event.job_id, "retval_type": type(retval).__name__},
            )
            return
        name = retval.job_name
        status = retval.status
        self._metrics.scheduler_jobs_total.labels(name=name, status=status).inc()
        duration = max(
            0.0,
            (retval.finished_at - retval.started_at).total_seconds(),
        )
        self._metrics.scheduler_job_duration_seconds.labels(name=name).observe(duration)
        if status in {"ok", "skipped", "no_op"}:
            self._reset_streak(name)
        self._update_next_run_gauge(event.job_id, name)
        self._track(
            record_scheduler_event(
                storage_engine=self._deps.storage_engine,
                event_kind="scheduler_job_executed",
                job_name=name,
                outcome=status,
                correlation_id=retval.correlation_id,
                recorded_at=retval.finished_at,
                context={
                    "duration_seconds": duration,
                    "summary": (retval.summary or "")[:512],
                    "scheduled_run_time": _isoformat(event.scheduled_run_time),
                },
            ),
        )

    def _on_error(self, event: JobExecutionEvent) -> None:
        name = event.job_id
        exception = getattr(event, "exception", None)
        if isinstance(exception, JobNotReadyError):
            self._metrics.scheduler_jobs_total.labels(
                name=name, status="pending_skip"
            ).inc()
            self._track(
                record_scheduler_event(
                    storage_engine=self._deps.storage_engine,
                    event_kind="scheduler_job_pending_skip",
                    job_name=name,
                    outcome="pending_skip",
                    recorded_at=_event_time(event),
                    context={
                        "scheduled_run_time": _isoformat(event.scheduled_run_time),
                    },
                    error_class=type(exception).__name__,
                    error_message=repr(exception),
                ),
            )
            return

        self._metrics.scheduler_jobs_total.labels(name=name, status="error").inc()
        streak = self._failure_streaks.get(name, 0) + 1
        self._failure_streaks[name] = streak
        self._metrics.scheduler_consecutive_failures.labels(name=name).set(streak)

        error_class = type(exception).__name__ if exception else "UnknownError"
        error_message = repr(exception) if exception else "no exception attached"
        self._track(
            record_scheduler_event(
                storage_engine=self._deps.storage_engine,
                event_kind="scheduler_job_error",
                job_name=name,
                outcome="error",
                recorded_at=_event_time(event),
                context={
                    "consecutive_failures": streak,
                    "scheduled_run_time": _isoformat(event.scheduled_run_time),
                },
                error_class=error_class,
                error_message=error_message,
            ),
        )

        urgency = self._error_urgency(name=name, streak=streak)
        if urgency is None:
            return
        alert = SchedulerAlertRequest(
            urgency=urgency,
            payload={
                "job_name": name,
                "consecutive_failures": streak,
                "last_error_class": error_class,
                "last_error_summary": error_message[:512],
                "trigger": "consecutive_failures"
                if streak >= self._threshold and name != NY_FLATTEN_JOB_NAME
                else "ny_flatten_failure",
            },
        )
        self._track(self._send_alert(alert))

    def _on_missed(self, event: JobExecutionEvent) -> None:
        name = event.job_id
        self._metrics.scheduler_jobs_total.labels(name=name, status="missed").inc()
        self._metrics.scheduler_job_misfire_total.labels(name=name).inc()
        self._track(
            record_scheduler_event(
                storage_engine=self._deps.storage_engine,
                event_kind="scheduler_job_missed",
                job_name=name,
                outcome="missed",
                recorded_at=_event_time(event),
                context={
                    "scheduled_run_time": _isoformat(event.scheduled_run_time),
                },
            ),
        )

    def _on_max_instances(self, event: JobExecutionEvent) -> None:
        name = event.job_id
        self._metrics.scheduler_jobs_total.labels(
            name=name, status="max_instances_reached"
        ).inc()
        self._track(
            record_scheduler_event(
                storage_engine=self._deps.storage_engine,
                event_kind="scheduler_job_max_instances",
                job_name=name,
                outcome="max_instances_reached",
                recorded_at=_event_time(event),
                context={
                    "scheduled_run_time": _isoformat(event.scheduled_run_time),
                },
            ),
        )
        alert = SchedulerAlertRequest(
            urgency="high",
            payload={
                "job_name": name,
                "trigger": "max_instances_reached",
            },
        )
        self._track(self._send_alert(alert))

    def _on_scheduler_started(self, event: SchedulerEvent) -> None:
        del event
        self._metrics.scheduler_state.set(1)

    def _on_scheduler_shutdown(self, event: SchedulerEvent) -> None:
        del event
        self._metrics.scheduler_state.set(0)

    # ----- helpers --------------------------------------------------

    def _reset_streak(self, name: str) -> None:
        if name in self._failure_streaks:
            self._failure_streaks[name] = 0
        self._metrics.scheduler_consecutive_failures.labels(name=name).set(0)

    def _error_urgency(
        self,
        *,
        name: str,
        streak: int,
    ) -> SchedulerAlertUrgency | None:
        if name == NY_FLATTEN_JOB_NAME:
            return "critical"
        if streak >= self._threshold:
            return "high"
        return None

    def _update_next_run_gauge(self, job_id: str, name: str) -> None:
        try:
            job = self._scheduler.get_job(job_id)
        except Exception:
            return
        if job is None:
            return
        next_run_time = getattr(job, "next_run_time", None)
        if next_run_time is None:
            return
        self._metrics.scheduler_next_run_timestamp.labels(name=name).set(
            next_run_time.timestamp(),
        )

    async def _send_alert(self, alert: SchedulerAlertRequest) -> None:
        client = self._deps.notification_client
        if client is None:
            _logger.warning(
                "scheduler_alert_skipped_no_client",
                extra={"alert": alert.model_dump()},
            )
            return
        try:
            await client.enqueue(alert)
        except Exception as exc:
            _logger.warning(
                "scheduler_alert_enqueue_failed",
                extra={
                    "alert": alert.model_dump(),
                    "error_class": type(exc).__name__,
                    "error": str(exc),
                },
            )

    def _track(self, coro: Coroutine[Any, Any, None]) -> None:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            coro.close()
            return
        task = loop.create_task(coro)
        self._pending_tasks.add(task)
        task.add_done_callback(self._pending_tasks.discard)


def _isoformat(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.isoformat()


def _event_time(event: JobExecutionEvent) -> datetime:
    scheduled: datetime | None = event.scheduled_run_time
    if scheduled is None:
        return datetime.now(UTC)
    if scheduled.tzinfo is None:
        return scheduled.replace(tzinfo=UTC)
    aware: datetime = scheduled.astimezone(UTC)
    return aware
