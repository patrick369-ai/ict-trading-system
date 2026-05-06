"""Unit tests for ``scheduler.listeners``.

Spec: ``docs/m2/scheduler_layer_contract.md`` §7.1 / §7.2 (alert
urgency table) + §8.1 (metric label values) + §8.2 (audit_log shape)
with the v4 drop-Redis drift cleanup folded in — alerts are sent to a
mocked ``NotificationClient.enqueue`` (via ``AsyncMock``), **not** to a
``RedisQueue.push``.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
import pytest_asyncio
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
from prometheus_client import CollectorRegistry

from ict_trader.scheduler.deps import SchedulerDeps
from ict_trader.scheduler.listeners import (
    DEFAULT_CONSECUTIVE_FAIL_ALERT_THRESHOLD,
    NY_FLATTEN_JOB_NAME,
    SchedulerAlertRequest,
    SchedulerListenerSet,
)
from ict_trader.scheduler.metrics import SchedulerMetrics, create_scheduler_metrics
from ict_trader.scheduler.types import JobNotReadyError, JobResult
from ict_trader.storage.repositories import AuditLogRepo


@pytest.fixture
def metrics_registry() -> CollectorRegistry:
    return CollectorRegistry()


@pytest.fixture
def metrics(metrics_registry: CollectorRegistry) -> SchedulerMetrics:
    return create_scheduler_metrics(metrics_registry)


@pytest.fixture
def notification_client() -> AsyncMock:
    return AsyncMock()


@pytest_asyncio.fixture
async def listener_deps(
    deps: SchedulerDeps,
    notification_client: AsyncMock,
) -> SchedulerDeps:
    return replace(deps, notification_client=notification_client)


@pytest.fixture
def fake_scheduler() -> MagicMock:
    scheduler = MagicMock()
    scheduler.get_job.return_value = None
    return scheduler


@pytest_asyncio.fixture
async def listener_set(
    fake_scheduler: MagicMock,
    listener_deps: SchedulerDeps,
    metrics: SchedulerMetrics,
) -> AsyncIterator[SchedulerListenerSet]:
    listeners = SchedulerListenerSet(
        scheduler=fake_scheduler,
        deps=listener_deps,
        metrics=metrics,
        consecutive_fail_alert_threshold=DEFAULT_CONSECUTIVE_FAIL_ALERT_THRESHOLD,
    )
    yield listeners
    await listeners.drain_pending()


def _make_executed_event(retval: JobResult) -> JobExecutionEvent:
    return JobExecutionEvent(
        code=EVENT_JOB_EXECUTED,
        job_id=retval.job_name,
        jobstore="default",
        scheduled_run_time=datetime.now(UTC),
        retval=retval,
    )


def _make_error_event(
    *,
    job_id: str,
    exception: Exception,
) -> JobExecutionEvent:
    return JobExecutionEvent(
        code=EVENT_JOB_ERROR,
        job_id=job_id,
        jobstore="default",
        scheduled_run_time=datetime.now(UTC),
        exception=exception,
        traceback="",
    )


def _make_missed_event(*, job_id: str) -> JobExecutionEvent:
    return JobExecutionEvent(
        code=EVENT_JOB_MISSED,
        job_id=job_id,
        jobstore="default",
        scheduled_run_time=datetime.now(UTC),
    )


def _make_max_instances_event(*, job_id: str) -> JobExecutionEvent:
    return JobExecutionEvent(
        code=EVENT_JOB_MAX_INSTANCES,
        job_id=job_id,
        jobstore="default",
        scheduled_run_time=datetime.now(UTC),
    )


def _make_scheduler_event(code: int) -> SchedulerEvent:
    return SchedulerEvent(code=code, alias="default")


def _make_jobresult(
    *,
    job_name: str,
    status: str = "ok",
    duration_seconds: float = 0.5,
    summary: str | None = "ok",
) -> JobResult:
    started = datetime.now(UTC)
    return JobResult(
        job_name=job_name,
        correlation_id=uuid4(),
        started_at=started,
        finished_at=started + timedelta(seconds=duration_seconds),
        status=status,  # type: ignore[arg-type]
        summary=summary,
    )


# ----- EVENT_JOB_EXECUTED ------------------------------------------------


@pytest.mark.asyncio
async def test_on_executed_increments_status_counter_and_audit_log(
    listener_set: SchedulerListenerSet,
    listener_deps: SchedulerDeps,
    metrics_registry: CollectorRegistry,
) -> None:
    retval = _make_jobresult(job_name="daily_bias", status="ok", duration_seconds=0.7)
    listener_set._on_executed(_make_executed_event(retval))
    await listener_set.drain_pending()

    sample = metrics_registry.get_sample_value(
        "scheduler_jobs_total",
        {"name": "daily_bias", "status": "ok"},
    )
    assert sample == 1.0

    histogram_count = metrics_registry.get_sample_value(
        "scheduler_job_duration_seconds_count",
        {"name": "daily_bias"},
    )
    assert histogram_count == 1.0

    async with _audit_session(listener_deps) as session:
        repo = AuditLogRepo(session)
        entries = await repo.fetch_by_stage(
            "scheduler",
            since=datetime(2020, 1, 1, tzinfo=UTC),
        )
    matching = [e for e in entries if e.subject_kind == "scheduler_job_executed"]
    assert len(matching) == 1
    assert matching[0].outcome == "ok"
    assert matching[0].context["job_name"] == "daily_bias"
    assert matching[0].context["duration_seconds"] == pytest.approx(0.7, rel=0.01)


@pytest.mark.asyncio
async def test_on_executed_skipped_status_does_not_increment_error_streak(
    listener_set: SchedulerListenerSet,
    metrics_registry: CollectorRegistry,
) -> None:
    retval = _make_jobresult(job_name="daily_bias", status="skipped")
    listener_set._on_executed(_make_executed_event(retval))
    await listener_set.drain_pending()

    streak_value = metrics_registry.get_sample_value(
        "scheduler_consecutive_failures",
        {"name": "daily_bias"},
    )
    assert streak_value == 0.0
    assert listener_set.failure_streak("daily_bias") == 0


@pytest.mark.asyncio
async def test_on_executed_with_non_jobresult_retval_logs_and_returns(
    listener_set: SchedulerListenerSet,
    metrics_registry: CollectorRegistry,
) -> None:
    event = JobExecutionEvent(
        code=EVENT_JOB_EXECUTED,
        job_id="daily_bias",
        jobstore="default",
        scheduled_run_time=datetime.now(UTC),
        retval={"unexpected": "shape"},
    )
    listener_set._on_executed(event)
    await listener_set.drain_pending()

    # No metric increments (listener early-returned)
    samples = metrics_registry.get_sample_value(
        "scheduler_jobs_total",
        {"name": "daily_bias", "status": "ok"},
    )
    assert samples is None


# ----- EVENT_JOB_ERROR ---------------------------------------------------


@pytest.mark.asyncio
async def test_on_error_with_job_not_ready_treated_as_pending_skip(
    listener_set: SchedulerListenerSet,
    notification_client: AsyncMock,
    metrics_registry: CollectorRegistry,
) -> None:
    event = _make_error_event(
        job_id="session_bias",
        exception=JobNotReadyError("handler pending"),
    )
    listener_set._on_error(event)
    await listener_set.drain_pending()

    sample = metrics_registry.get_sample_value(
        "scheduler_jobs_total",
        {"name": "session_bias", "status": "pending_skip"},
    )
    assert sample == 1.0

    notification_client.enqueue.assert_not_called()
    # No streak increment for pending skip
    assert listener_set.failure_streak("session_bias") == 0


@pytest.mark.asyncio
async def test_on_error_below_threshold_does_not_alert(
    listener_set: SchedulerListenerSet,
    notification_client: AsyncMock,
    metrics_registry: CollectorRegistry,
) -> None:
    listener_set._on_error(
        _make_error_event(job_id="orderflow", exception=RuntimeError("boom")),
    )
    listener_set._on_error(
        _make_error_event(job_id="orderflow", exception=RuntimeError("boom")),
    )
    await listener_set.drain_pending()

    notification_client.enqueue.assert_not_called()

    sample = metrics_registry.get_sample_value(
        "scheduler_jobs_total",
        {"name": "orderflow", "status": "error"},
    )
    assert sample == 2.0
    assert listener_set.failure_streak("orderflow") == 2


@pytest.mark.asyncio
async def test_on_error_consecutive_failures_alert_high_at_threshold(
    listener_set: SchedulerListenerSet,
    notification_client: AsyncMock,
    metrics_registry: CollectorRegistry,
) -> None:
    for _ in range(DEFAULT_CONSECUTIVE_FAIL_ALERT_THRESHOLD):
        listener_set._on_error(
            _make_error_event(job_id="orderflow", exception=RuntimeError("boom")),
        )
    await listener_set.drain_pending()

    assert notification_client.enqueue.await_count == 1
    alert = notification_client.enqueue.await_args.args[0]
    assert isinstance(alert, SchedulerAlertRequest)
    assert alert.urgency == "high"
    assert alert.event_kind == "scheduler_alert"
    assert alert.payload["job_name"] == "orderflow"
    assert alert.payload["consecutive_failures"] == 3
    assert alert.payload["last_error_class"] == "RuntimeError"

    sample = metrics_registry.get_sample_value(
        "scheduler_jobs_total",
        {"name": "orderflow", "status": "error"},
    )
    assert sample == 3.0


@pytest.mark.asyncio
async def test_on_error_success_resets_streak(
    listener_set: SchedulerListenerSet,
    notification_client: AsyncMock,
    metrics_registry: CollectorRegistry,
) -> None:
    listener_set._on_error(
        _make_error_event(job_id="orderflow", exception=RuntimeError("boom")),
    )
    listener_set._on_error(
        _make_error_event(job_id="orderflow", exception=RuntimeError("boom")),
    )
    await listener_set.drain_pending()
    assert listener_set.failure_streak("orderflow") == 2

    listener_set._on_executed(
        _make_executed_event(_make_jobresult(job_name="orderflow", status="ok")),
    )
    await listener_set.drain_pending()
    assert listener_set.failure_streak("orderflow") == 0
    sample = metrics_registry.get_sample_value(
        "scheduler_consecutive_failures",
        {"name": "orderflow"},
    )
    assert sample == 0.0


@pytest.mark.asyncio
async def test_on_error_ny_flatten_critical_immediate_alert(
    listener_set: SchedulerListenerSet,
    notification_client: AsyncMock,
) -> None:
    listener_set._on_error(
        _make_error_event(
            job_id=NY_FLATTEN_JOB_NAME,
            exception=RuntimeError("trade_manager unreachable"),
        ),
    )
    await listener_set.drain_pending()

    assert notification_client.enqueue.await_count == 1
    alert = notification_client.enqueue.await_args.args[0]
    assert alert.urgency == "critical"
    assert alert.payload["job_name"] == NY_FLATTEN_JOB_NAME


@pytest.mark.asyncio
async def test_on_error_audit_log_records_error(
    listener_set: SchedulerListenerSet,
    listener_deps: SchedulerDeps,
) -> None:
    listener_set._on_error(
        _make_error_event(job_id="orderflow", exception=ValueError("bad input")),
    )
    await listener_set.drain_pending()

    async with _audit_session(listener_deps) as session:
        repo = AuditLogRepo(session)
        entries = await repo.fetch_by_stage(
            "scheduler",
            since=datetime(2020, 1, 1, tzinfo=UTC),
        )
    matching = [e for e in entries if e.subject_kind == "scheduler_job_error"]
    assert len(matching) == 1
    ctx = matching[0].context
    assert ctx["job_name"] == "orderflow"
    assert ctx["error_class"] == "ValueError"
    assert "bad input" in ctx["error_message"]


# ----- EVENT_JOB_MAX_INSTANCES ------------------------------------------


@pytest.mark.asyncio
async def test_on_max_instances_immediate_high_alert(
    listener_set: SchedulerListenerSet,
    notification_client: AsyncMock,
    metrics_registry: CollectorRegistry,
) -> None:
    listener_set._on_max_instances(_make_max_instances_event(job_id="orderflow"))
    await listener_set.drain_pending()

    assert notification_client.enqueue.await_count == 1
    alert = notification_client.enqueue.await_args.args[0]
    assert alert.urgency == "high"
    assert alert.payload["trigger"] == "max_instances_reached"

    sample = metrics_registry.get_sample_value(
        "scheduler_jobs_total",
        {"name": "orderflow", "status": "max_instances_reached"},
    )
    assert sample == 1.0


# ----- EVENT_JOB_MISSED -------------------------------------------------


@pytest.mark.asyncio
async def test_on_missed_no_alert_only_metric(
    listener_set: SchedulerListenerSet,
    notification_client: AsyncMock,
    metrics_registry: CollectorRegistry,
) -> None:
    listener_set._on_missed(_make_missed_event(job_id="health_check"))
    await listener_set.drain_pending()

    notification_client.enqueue.assert_not_called()

    missed_sample = metrics_registry.get_sample_value(
        "scheduler_jobs_total",
        {"name": "health_check", "status": "missed"},
    )
    assert missed_sample == 1.0

    misfire_sample = metrics_registry.get_sample_value(
        "scheduler_job_misfire_total",
        {"name": "health_check"},
    )
    assert misfire_sample == 1.0


# ----- scheduler-state events -------------------------------------------


@pytest.mark.asyncio
async def test_on_scheduler_started_sets_state_gauge_one(
    listener_set: SchedulerListenerSet,
    metrics_registry: CollectorRegistry,
) -> None:
    listener_set._on_scheduler_started(_make_scheduler_event(EVENT_SCHEDULER_STARTED))
    sample = metrics_registry.get_sample_value("scheduler_state")
    assert sample == 1.0


@pytest.mark.asyncio
async def test_on_scheduler_shutdown_sets_state_gauge_zero(
    listener_set: SchedulerListenerSet,
    metrics_registry: CollectorRegistry,
) -> None:
    listener_set._on_scheduler_started(_make_scheduler_event(EVENT_SCHEDULER_STARTED))
    listener_set._on_scheduler_shutdown(
        _make_scheduler_event(EVENT_SCHEDULER_SHUTDOWN),
    )
    sample = metrics_registry.get_sample_value("scheduler_state")
    assert sample == 0.0


# ----- registration -----------------------------------------------------


def test_register_idempotent_attaches_six_listeners(
    fake_scheduler: MagicMock,
    listener_deps: SchedulerDeps,
    metrics: SchedulerMetrics,
) -> None:
    listeners = SchedulerListenerSet(
        scheduler=fake_scheduler,
        deps=listener_deps,
        metrics=metrics,
    )
    listeners.register()
    listeners.register()  # idempotent, no double-attach

    assert fake_scheduler.add_listener.call_count == 6
    masks = {call.args[1] for call in fake_scheduler.add_listener.call_args_list}
    assert masks == {
        EVENT_JOB_EXECUTED,
        EVENT_JOB_ERROR,
        EVENT_JOB_MISSED,
        EVENT_JOB_MAX_INSTANCES,
        EVENT_SCHEDULER_STARTED,
        EVENT_SCHEDULER_SHUTDOWN,
    }


@pytest.mark.asyncio
async def test_alert_skipped_when_notification_client_missing(
    deps: SchedulerDeps,
    fake_scheduler: MagicMock,
    metrics: SchedulerMetrics,
) -> None:
    """Listener must not raise when ``deps.notification_client`` is ``None``."""

    listeners = SchedulerListenerSet(
        scheduler=fake_scheduler,
        deps=deps,
        metrics=metrics,
    )
    listeners._on_max_instances(_make_max_instances_event(job_id="orderflow"))
    await listeners.drain_pending()
    # No exception means pass — alert path silently logs and continues.


# ----- helpers ----------------------------------------------------------


@asynccontextmanager
async def _audit_session(deps: SchedulerDeps):  # type: ignore[no-untyped-def]
    """Open a session against the fake storage engine for read-back assertions."""

    factory = deps.storage_engine.session_factory  # type: ignore[union-attr]
    async with factory() as session:
        yield session
