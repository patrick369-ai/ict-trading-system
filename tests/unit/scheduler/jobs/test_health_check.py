"""Unit tests for ``health_check`` v0 handler (spec §3.5.2, v4 form).

v4 form means: NO Redis ``PING`` probe. Tests assert:

- All-green path: storage healthcheck returns ``True`` → ``status="ok"``,
  ``metrics["pg_ok"] == 1``.
- Degrade path: storage healthcheck returns ``False`` → ``status="skipped"``
  (handler does not raise — the monitor must not pull the alert ladder).
- ``JobResult.metrics`` carries all probe booleans as 0/1.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from ict_trader.scheduler.deps import SchedulerDeps
from ict_trader.scheduler.jobs import health_check
from ict_trader.scheduler.types import JobContext


def _ctx(deps: SchedulerDeps) -> JobContext:
    return JobContext(
        job_name="health_check",
        job_id="health_check",
        scheduled_run_time=datetime(2026, 5, 6, 12, 0, tzinfo=UTC),
        invoked_at=datetime(2026, 5, 6, 12, 0, 1, tzinfo=UTC),
        correlation_id=uuid4(),
        misfire_grace_time_seconds=30.0,
        deps=deps,
    )


@pytest.mark.asyncio
async def test_all_green(deps: SchedulerDeps, storage_engine: object) -> None:
    handler = health_check.Handler()
    result = await handler.run(_ctx(deps))

    assert result.status == "ok"
    assert result.summary == "all probes green"
    assert result.metrics["pg_ok"] == 1
    assert result.metrics["bar_fresh"] == 1
    assert result.metrics["scheduler_jobs_ok"] == 1


@pytest.mark.asyncio
async def test_degrade_when_storage_unhealthy(
    deps: SchedulerDeps,
    storage_engine: object,
) -> None:
    storage_engine.set_healthy(False)  # type: ignore[attr-defined]
    handler = health_check.Handler()
    result = await handler.run(_ctx(deps))

    assert result.status == "skipped"
    assert result.metrics["pg_ok"] == 0
    assert "degraded" in (result.summary or "")


@pytest.mark.asyncio
async def test_handler_never_raises_on_storage_error(deps: SchedulerDeps) -> None:
    """Even if ``healthcheck()`` raises, handler degrades to skipped."""

    class _Boom:
        async def healthcheck(self) -> bool:
            raise RuntimeError("PG instance gone")

    boom_deps = SchedulerDeps(
        storage_engine=_Boom(),  # type: ignore[arg-type]
        schedule_config=deps.schedule_config,
        system_context=deps.system_context,
    )
    handler = health_check.Handler()
    result = await handler.run(_ctx(boom_deps))

    assert result.status == "skipped"
    assert result.metrics["pg_ok"] == 0
