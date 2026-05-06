"""Unit tests for ``scheduler.runner``.

The runner is the module-level callable APScheduler invokes for every
job (per spec §4.3 — string-only ``func_ref`` keeps the jobstore
pickle round-trippable). Tests verify:

- a missing active runtime raises ``RuntimeError`` (fail-loud, not silent).
- ``run_job_by_name`` looks up the registry handler and awaits it,
  passing a well-formed ``JobContext`` with UTC-aware times.
- the active runtime is process-singleton: setting twice raises.
"""

from __future__ import annotations

from datetime import UTC

import pytest

from ict_trader.scheduler.deps import SchedulerDeps
from ict_trader.scheduler.registry import JobRegistry
from ict_trader.scheduler.runner import (
    ActiveRuntime,
    clear_active_runtime,
    current_runtime,
    get_active_runtime,
    run_job_by_name,
    set_active_runtime,
)
from ict_trader.scheduler.types import JobContext, JobResult


class _CapturingHandler:
    """Test handler — records the JobContext it was called with + returns ok."""

    def __init__(self) -> None:
        self.calls: list[JobContext] = []

    async def run(self, context: JobContext) -> JobResult:
        self.calls.append(context)
        return JobResult(
            job_name=context.job_name,
            correlation_id=context.correlation_id,
            started_at=context.invoked_at,
            finished_at=context.invoked_at,
            status="ok",
            summary="captured",
        )


@pytest.fixture(autouse=True)
def _clear_runtime() -> None:
    clear_active_runtime()
    yield
    clear_active_runtime()


@pytest.mark.asyncio
async def test_get_active_runtime_raises_when_missing() -> None:
    with pytest.raises(RuntimeError, match="not active"):
        get_active_runtime()


@pytest.mark.asyncio
async def test_set_active_runtime_rejects_double_install(deps: SchedulerDeps) -> None:
    registry = JobRegistry()
    runtime_one = ActiveRuntime(deps=deps, registry=registry)
    runtime_two = ActiveRuntime(deps=deps, registry=JobRegistry())

    set_active_runtime(runtime_one)
    with pytest.raises(RuntimeError, match="already active"):
        set_active_runtime(runtime_two)


@pytest.mark.asyncio
async def test_set_active_runtime_idempotent_with_same_value(
    deps: SchedulerDeps,
) -> None:
    registry = JobRegistry()
    runtime = ActiveRuntime(deps=deps, registry=registry)
    set_active_runtime(runtime)
    set_active_runtime(runtime)  # noop, must not raise
    assert current_runtime() is runtime


@pytest.mark.asyncio
async def test_run_job_by_name_dispatches_through_registry(
    deps: SchedulerDeps,
) -> None:
    registry = JobRegistry()
    handler = _CapturingHandler()
    registry.register("daily_bias", handler)
    set_active_runtime(ActiveRuntime(deps=deps, registry=registry))

    result = await run_job_by_name("daily_bias")

    assert result.status == "ok"
    assert result.summary == "captured"
    assert len(handler.calls) == 1
    captured = handler.calls[0]
    assert captured.job_name == "daily_bias"
    assert captured.job_id == "daily_bias"
    assert captured.scheduled_run_time.tzinfo is not None
    assert captured.scheduled_run_time.utcoffset() == captured.invoked_at.utcoffset()
    assert captured.scheduled_run_time.tzinfo.utcoffset(captured.scheduled_run_time) == (
        captured.scheduled_run_time - captured.scheduled_run_time.astimezone(UTC)
    ) + captured.scheduled_run_time.astimezone(UTC).utcoffset()  # tz-aware sanity
    assert captured.deps is deps
    assert captured.is_misfire_recovery is False


@pytest.mark.asyncio
async def test_run_job_by_name_raises_keyerror_for_unknown_job(
    deps: SchedulerDeps,
) -> None:
    registry = JobRegistry()
    set_active_runtime(ActiveRuntime(deps=deps, registry=registry))

    with pytest.raises(KeyError):
        await run_job_by_name("ghost_job")


@pytest.mark.asyncio
async def test_run_job_by_name_raises_when_runtime_cleared(
    deps: SchedulerDeps,
) -> None:
    registry = JobRegistry()
    registry.register("daily_bias", _CapturingHandler())
    set_active_runtime(ActiveRuntime(deps=deps, registry=registry))
    clear_active_runtime()

    with pytest.raises(RuntimeError, match="not active"):
        await run_job_by_name("daily_bias")
