"""INN-185 — Scheduler S3 acceptance scenarios (real PG jobstore).

Five mandatory scenarios from INN-185 issue body covering the v0
``AsyncIOSchedulerService`` end-to-end, per
``docs/m2/scheduler_layer_contract.md`` §10.3 acceptance:

1. ``test_smoke_lists_eight_jobs_with_pending_metadata`` — bring the
   service up against the real ``SQLAlchemyJobStore``, confirm
   ``list_jobs()`` returns 8 ``JobInfo`` rows with the 5 pending
   handlers tagged ``is_pending_handler=True``, and ``get_next_run_time``
   matches the cron expression parsed from yaml. Spec §10.3 smoke.
2. ``test_cron_next_run_matches_yaml_for_all_jobs`` — for every yaml
   job, the next-run timestamp the service reports equals the next
   firing of the ``CronTrigger`` derived from that yaml entry; this
   asserts the scheduler honours the same timezone-aware cron parsing
   the production daemon uses (``TriggerSpec`` + ``CronTrigger.from_crontab``).
3. ``test_health_check_handler_dispatches_via_runner`` — manual
   ``DateTrigger`` schedules ``health_check`` ~2s in the future; the
   listener observes ``EVENT_JOB_EXECUTED`` and the
   ``scheduler_jobs_total{name="health_check", status="ok"}`` Counter
   increments to 1. Verifies the dispatcher path
   (``runner.run_job_by_name`` → ``Handler.run`` → listener → metric).
4. ``test_pending_handler_yields_pending_skip_metric`` — manual
   ``DateTrigger`` schedules a yaml-pending job (``session_bias``)
   ~2s in the future; the ``PendingHandler`` raises
   ``JobNotReadyError`` which the listener translates to
   ``status="pending_skip"`` (per spec §3.3 + §7.1). Confirms the
   pending placeholder does NOT pull the alert ladder.
5. ``test_restart_recovery_coalesces_missed_run_to_one`` — schedule a
   one-shot ``DateTrigger`` 5s in the future, shut the service down
   before fire time, sleep past the trigger, restart, and verify that
   APScheduler coalesces the missed run into exactly one execution
   (spec §6.2 + §10.3 restart-recovery acceptance).

All five scenarios run against the in-house ``multica-postgres-1``
container; restart-recovery and dispatcher paths use the same
``SQLAlchemyJobStore`` (sync ``psycopg2`` driver) the production
daemon configures via ``AsyncIOSchedulerService.from_config``.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import cast
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

import pytest
import pytest_asyncio
from apscheduler.executors.asyncio import AsyncIOExecutor
from apscheduler.jobstores.sqlalchemy import SQLAlchemyJobStore
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger
from prometheus_client import CollectorRegistry

from ict_trader.scheduler.config import TriggerSpec
from ict_trader.scheduler.deps import SchedulerDeps
from ict_trader.scheduler.metrics import SchedulerMetrics
from ict_trader.scheduler.service import (
    RUN_JOB_FUNC_REF,
    AsyncIOSchedulerService,
)

pytestmark = pytest.mark.asyncio


def _counter_value(metrics: SchedulerMetrics, *, name: str, status: str) -> float:
    """Read a ``scheduler_jobs_total{name,status}`` sample from prometheus_client.

    ``Counter.labels(...)._value.get()`` is the documented private path
    for grabbing a label-bound counter's current sample without scraping
    the registry; we use it here because the acceptance suite does not
    care about the exposition format.
    """

    counter = metrics.scheduler_jobs_total.labels(name=name, status=status)
    return float(counter._value.get())


@pytest_asyncio.fixture
async def acceptance_service(
    jobstore_url: str,
    clean_apscheduler_jobs: None,
    acceptance_deps: SchedulerDeps,
) -> AsyncIterator[AsyncIOSchedulerService]:
    """Stand up an ``AsyncIOSchedulerService`` against the real PG jobstore.

    Each test owns a dedicated ``CollectorRegistry`` so concurrent runs
    do not collide on Prometheus's global registry. The
    ``notification_client`` slot is filled with an ``AsyncMock`` so the
    listener's alert path can be exercised without coupling the suite
    to N1 wiring.
    """

    AsyncIOSchedulerService._reset_for_test()
    notification_client = AsyncMock()
    deps = replace(acceptance_deps, notification_client=notification_client)
    scheduler = AsyncIOScheduler(
        jobstores={"default": SQLAlchemyJobStore(url=jobstore_url)},
        executors={"default": AsyncIOExecutor()},
        timezone=deps.system_context.timezone,
    )
    service = AsyncIOSchedulerService._from_components(
        scheduler=scheduler,
        deps=deps,
        metrics_registry=CollectorRegistry(),
    )
    try:
        yield service
    finally:
        await service.shutdown(wait=False)
        AsyncIOSchedulerService._reset_for_test()


# ---------------------------------------------------------------------------
# Scenario 1 — smoke + 8 jobs + 5 pending tagged
# ---------------------------------------------------------------------------


async def test_smoke_lists_eight_jobs_with_pending_metadata(
    acceptance_service: AsyncIOSchedulerService,
) -> None:
    """Spec §10.3 smoke — ``list_jobs`` returns 8 ``JobInfo`` rows."""

    await acceptance_service.start()

    jobs = acceptance_service.list_jobs()
    assert len(jobs) == 8
    assert {info.job_id for info in jobs} == {
        "daily_bias",
        "session_bias",
        "orderflow",
        "ny_flatten",
        "daily_review",
        "weekly_review",
        "health_check",
        "cost_report",
    }
    pending = {info.job_id for info in jobs if info.is_pending_handler}
    assert pending == {
        "session_bias",
        "orderflow",
        "daily_review",
        "weekly_review",
        "cost_report",
    }
    ready = {info.job_id for info in jobs if not info.is_pending_handler}
    assert ready == {"daily_bias", "ny_flatten", "health_check"}

    # All jobs should dispatch through the module-level runner string ref.
    for job in acceptance_service._scheduler.get_jobs():
        assert job.func_ref == RUN_JOB_FUNC_REF
        assert tuple(job.args) == (job.id,)

    # health_check fires every minute — its next run must be inside one
    # minute of "now" in any timezone.
    next_run = acceptance_service.get_next_run_time("health_check")
    assert next_run is not None
    assert next_run.tzinfo is not None
    assert (next_run - datetime.now(UTC)).total_seconds() <= 70


# ---------------------------------------------------------------------------
# Scenario 2 — cron parsing matches yaml for all 8 jobs
# ---------------------------------------------------------------------------


async def test_cron_next_run_matches_yaml_for_all_jobs(
    acceptance_service: AsyncIOSchedulerService,
) -> None:
    """For every yaml job the service's next_run_time matches a fresh ``CronTrigger``.

    Spec §10.3 cron-timing acceptance: the cron expression yaml ships
    with must be the same one APScheduler dispatches against. Build a
    ``CronTrigger`` (or ``OrTrigger``) from the same ``TriggerSpec`` the
    service consumes and compare ``get_next_fire_time`` to the value
    ``service.get_next_run_time`` reports.
    """

    await acceptance_service.start()
    deps = acceptance_service._deps
    tz = ZoneInfo(deps.system_context.timezone)
    now = datetime.now(tz=tz)

    for entry in deps.schedule_config.jobs:
        spec: TriggerSpec = entry.trigger
        triggers = [
            CronTrigger.from_crontab(expr, timezone=spec.timezone)
            for expr in spec.cron_expressions
        ]
        if len(triggers) > 1:
            from apscheduler.triggers.combining import OrTrigger

            ref_trigger = OrTrigger(triggers)
        else:
            ref_trigger = triggers[0]

        expected_next = ref_trigger.get_next_fire_time(None, now)
        actual_next = acceptance_service.get_next_run_time(entry.job_name)
        assert expected_next is not None
        assert actual_next is not None
        # Cron is minute-precision; allow a sub-second drift between the
        # service's stored next_run_time and the freshly re-derived one.
        delta = abs((expected_next - actual_next).total_seconds())
        assert delta < 1.0, (
            f"job {entry.job_name}: expected {expected_next}, "
            f"got {actual_next} (delta={delta:.3f}s)"
        )


# ---------------------------------------------------------------------------
# Scenario 3 — health_check handler dispatch hits ok metric
# ---------------------------------------------------------------------------


async def test_health_check_handler_dispatches_via_runner(
    acceptance_service: AsyncIOSchedulerService,
) -> None:
    """Manual one-shot ``health_check`` invocation lands ``status="ok"``.

    Spec §10.3 + §3.5.2: a ``DateTrigger`` 2s in the future fires the
    same ``run_job_by_name`` path production would, the listener
    converts the ``JobResult`` into a Prometheus counter increment, and
    the audit_log helper coroutine drains cleanly during shutdown.
    """

    await acceptance_service.start()
    metrics = acceptance_service.metrics

    before = _counter_value(metrics, name="health_check", status="ok")
    # Replace the cron-scheduled job with a near-future DateTrigger so the
    # listener sees ``event.job_id == "health_check"`` (the listener labels
    # metrics by ``event.job_id`` per spec §7.1; using a different id would
    # split the counter into a parallel time series).
    fire_at = datetime.now(UTC) + timedelta(seconds=2)
    acceptance_service._scheduler.add_job(
        func=RUN_JOB_FUNC_REF,
        trigger=DateTrigger(run_date=fire_at),
        args=["health_check"],
        id="health_check",
        coalesce=False,
        misfire_grace_time=10,
        max_instances=1,
        replace_existing=True,
    )

    deadline = datetime.now(UTC) + timedelta(seconds=12)
    while datetime.now(UTC) < deadline:
        await asyncio.sleep(0.2)
        if _counter_value(metrics, name="health_check", status="ok") - before >= 1.0:
            break

    after = _counter_value(metrics, name="health_check", status="ok")
    assert after - before >= 1.0, (
        f"health_check ok counter did not advance (before={before}, after={after})"
    )

    # No alert was fired — health_check stays out of the alert ladder
    # by design (§3.5.2: degrades to status="skipped" rather than raise).
    notification_client = cast(AsyncMock, acceptance_service._deps.notification_client)
    notification_client.enqueue.assert_not_called()


# ---------------------------------------------------------------------------
# Scenario 4 — pending handler maps to pending_skip
# ---------------------------------------------------------------------------


async def test_pending_handler_yields_pending_skip_metric(
    acceptance_service: AsyncIOSchedulerService,
) -> None:
    """Yaml-pending job dispatches to ``PendingHandler`` → ``pending_skip``.

    Spec §3.3 + §7.1: ``JobNotReadyError`` short-circuits the listener
    error path; the handler tagged ``is_pending_handler=True`` does NOT
    bump the consecutive-failure streak and does NOT trigger the alert
    pipe.
    """

    await acceptance_service.start()
    metrics = acceptance_service.metrics

    before = _counter_value(metrics, name="session_bias", status="pending_skip")
    fire_at = datetime.now(UTC) + timedelta(seconds=2)
    # Replace the cron job with a near-future DateTrigger keeping the
    # same id so the listener metric labels stay on ``name="session_bias"``.
    acceptance_service._scheduler.add_job(
        func=RUN_JOB_FUNC_REF,
        trigger=DateTrigger(run_date=fire_at),
        args=["session_bias"],
        id="session_bias",
        coalesce=False,
        misfire_grace_time=10,
        max_instances=1,
        replace_existing=True,
    )

    deadline = datetime.now(UTC) + timedelta(seconds=12)
    while datetime.now(UTC) < deadline:
        await asyncio.sleep(0.2)
        if (
            _counter_value(metrics, name="session_bias", status="pending_skip") - before
            >= 1.0
        ):
            break

    after = _counter_value(metrics, name="session_bias", status="pending_skip")
    assert after - before >= 1.0, (
        "session_bias pending_skip counter did not advance "
        f"(before={before}, after={after})"
    )

    error_count = _counter_value(metrics, name="session_bias", status="error")
    assert error_count == 0.0, (
        f"PendingHandler must not produce status=error (got {error_count})"
    )
    streak = acceptance_service.listeners.failure_streak("session_bias")
    assert streak == 0
    notification_client = cast(AsyncMock, acceptance_service._deps.notification_client)
    notification_client.enqueue.assert_not_called()


# ---------------------------------------------------------------------------
# Scenario 5 — restart recovery coalesces missed run to one
# ---------------------------------------------------------------------------


async def test_restart_recovery_coalesces_missed_run_to_one(
    jobstore_url: str,
    clean_apscheduler_jobs: None,
    acceptance_deps: SchedulerDeps,
) -> None:
    """Spec §6.2 + §10.3 restart recovery — coalesce=True collapses to one run.

    Schedule a one-shot trigger 5s out, shut the first service down
    before it fires, sleep past the trigger, then bring up a second
    service against the same PG ``apscheduler_jobs`` table. APScheduler
    must recover the missed job and coalesce the run into exactly one
    invocation, observable via the ``health_check`` ``ok`` counter.
    """

    notification_client = AsyncMock()
    deps_first = replace(acceptance_deps, notification_client=notification_client)

    AsyncIOSchedulerService._reset_for_test()
    first_scheduler = AsyncIOScheduler(
        jobstores={"default": SQLAlchemyJobStore(url=jobstore_url)},
        executors={"default": AsyncIOExecutor()},
        timezone=deps_first.system_context.timezone,
    )
    first_service = AsyncIOSchedulerService._from_components(
        scheduler=first_scheduler,
        deps=deps_first,
        metrics_registry=CollectorRegistry(),
        register_singleton=False,
    )
    await first_service.start()
    try:
        run_at = datetime.now(UTC) + timedelta(seconds=5)
        first_service._scheduler.add_job(
            func=RUN_JOB_FUNC_REF,
            trigger=DateTrigger(run_date=run_at),
            args=["health_check"],
            id="recover_once",
            coalesce=True,
            misfire_grace_time=120,
            max_instances=1,
            replace_existing=True,
        )
    finally:
        # Shut down before the trigger fires so the missed run becomes
        # a coalesce-eligible candidate when the next service picks it up.
        await first_service.shutdown(wait=False)
        AsyncIOSchedulerService._reset_for_test()

    # Sleep past the trigger time.
    await asyncio.sleep(7.0)

    deps_second = replace(acceptance_deps, notification_client=AsyncMock())
    second_scheduler = AsyncIOScheduler(
        jobstores={"default": SQLAlchemyJobStore(url=jobstore_url)},
        executors={"default": AsyncIOExecutor()},
        timezone=deps_second.system_context.timezone,
    )
    second_service = AsyncIOSchedulerService._from_components(
        scheduler=second_scheduler,
        deps=deps_second,
        metrics_registry=CollectorRegistry(),
    )
    await second_service.start()
    try:
        metrics = second_service.metrics
        deadline = datetime.now(UTC) + timedelta(seconds=20)
        while datetime.now(UTC) < deadline:
            await asyncio.sleep(0.5)
            if _counter_value(metrics, name="health_check", status="ok") >= 1.0:
                break

        ok_count = _counter_value(metrics, name="health_check", status="ok")
        assert ok_count == 1.0, (
            f"coalesce=True must collapse the missed run into exactly one "
            f"execution; got {ok_count}"
        )
        # The recovered job should leave the jobstore once it has fired.
        assert second_service._scheduler.get_job("recover_once") is None
    finally:
        await second_service.shutdown(wait=False)
        AsyncIOSchedulerService._reset_for_test()
