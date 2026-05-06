"""Unit tests for ``daily_bias`` v0 handler (spec §3.5.1, v4 form).

v4 form means: NO Redis. Tests assert:

- Mock LLM via injected ``DailyBiasRunner`` produces ``status="ok"`` and
  merges ``metrics`` (including ``cache_hit=0``) into ``JobResult.metrics``.
- Idempotent skip via ``audit_log`` storage marker (NOT Redis cache key).
- ``daily_bias_runner=None`` → ``status="no_op"`` with diagnostic summary.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from freezegun import freeze_time

from ict_trader.scheduler.deps import SchedulerDeps
from ict_trader.scheduler.jobs import daily_bias
from ict_trader.scheduler.types import DailyBiasRunResult, JobContext


class _FakeRunner:
    def __init__(self, *, summary: str = "bullish; conf=0.72") -> None:
        self.summary = summary
        self.calls: list[UUID] = []

    async def run(self, *, correlation_id: UUID) -> DailyBiasRunResult:
        self.calls.append(correlation_id)
        return DailyBiasRunResult(
            summary=self.summary,
            metrics={
                "llm_latency_ms": 1234,
                "provider": "anthropic",
                "fallback_index": 0,
            },
        )


def _ctx(deps: SchedulerDeps, *, invoked_at: datetime, cid: UUID) -> JobContext:
    return JobContext(
        job_name="daily_bias",
        job_id="daily_bias",
        scheduled_run_time=invoked_at,
        invoked_at=invoked_at,
        correlation_id=cid,
        misfire_grace_time_seconds=1800.0,
        deps=deps,
    )


@pytest.mark.asyncio
async def test_handler_returns_no_op_when_runner_missing(deps: SchedulerDeps) -> None:
    handler = daily_bias.Handler()
    result = await handler.run(_ctx(deps, invoked_at=datetime(2026, 5, 6, 4, tzinfo=UTC), cid=uuid4()))

    assert result.status == "no_op"
    assert result.metrics["runner_present"] == 0
    assert result.summary is not None and "not wired" in result.summary


@pytest.mark.asyncio
async def test_handler_runs_llm_and_writes_marker(
    storage_engine: object,
    schedule_config: object,
    system_context: object,
) -> None:
    """First invocation: no marker → runner is called, marker is written."""

    runner = _FakeRunner()
    deps = SchedulerDeps(
        storage_engine=storage_engine,  # type: ignore[arg-type]
        schedule_config=schedule_config,  # type: ignore[arg-type]
        system_context=system_context,  # type: ignore[arg-type]
        daily_bias_runner=runner,
    )

    cid = uuid4()
    invoked_at = datetime(2026, 5, 6, 4, 0, 1, tzinfo=UTC)  # ~midnight ET
    handler = daily_bias.Handler()
    result = await handler.run(_ctx(deps, invoked_at=invoked_at, cid=cid))

    assert result.status == "ok"
    assert result.summary == "bullish; conf=0.72"
    assert result.metrics["cache_hit"] == 0
    assert result.metrics["llm_latency_ms"] == 1234
    assert runner.calls == [cid]


@pytest.mark.asyncio
async def test_handler_idempotent_skip_after_marker(
    storage_engine: object,
    schedule_config: object,
    system_context: object,
) -> None:
    """Second invocation same local day → status="skipped", runner not called."""

    runner = _FakeRunner()
    deps = SchedulerDeps(
        storage_engine=storage_engine,  # type: ignore[arg-type]
        schedule_config=schedule_config,  # type: ignore[arg-type]
        system_context=system_context,  # type: ignore[arg-type]
        daily_bias_runner=runner,
    )

    handler = daily_bias.Handler()
    invoked_at = datetime(2026, 5, 6, 4, 0, 1, tzinfo=UTC)
    first = await handler.run(_ctx(deps, invoked_at=invoked_at, cid=uuid4()))
    assert first.status == "ok"

    # Same local day, ~6 hours later → idempotent skip
    invoked_at_2 = datetime(2026, 5, 6, 10, 0, 0, tzinfo=UTC)
    second = await handler.run(_ctx(deps, invoked_at=invoked_at_2, cid=uuid4()))

    assert second.status == "skipped"
    assert second.summary == "bias already computed today"
    assert second.metrics["idempotent_skip"] == 1
    assert second.metrics["cache_hit"] == 0
    assert len(runner.calls) == 1  # runner only called once total


@pytest.mark.asyncio
async def test_handler_not_skipped_after_local_day_rolls_over(
    storage_engine: object,
    schedule_config: object,
    system_context: object,
) -> None:
    """Marker scoped to local trading day; next ET midnight runs LLM again."""

    runner = _FakeRunner()
    deps = SchedulerDeps(
        storage_engine=storage_engine,  # type: ignore[arg-type]
        schedule_config=schedule_config,  # type: ignore[arg-type]
        system_context=system_context,  # type: ignore[arg-type]
        daily_bias_runner=runner,
    )

    handler = daily_bias.Handler()
    # Day 1 trigger (just past ET midnight on 2026-05-06)
    day1 = datetime(2026, 5, 6, 4, 0, 1, tzinfo=UTC)
    first = await handler.run(_ctx(deps, invoked_at=day1, cid=uuid4()))
    assert first.status == "ok"

    # Day 2 trigger (just past ET midnight on 2026-05-07)
    day2 = datetime(2026, 5, 7, 4, 0, 1, tzinfo=UTC)
    second = await handler.run(_ctx(deps, invoked_at=day2, cid=uuid4()))
    assert second.status == "ok"
    assert len(runner.calls) == 2


@pytest.mark.asyncio
@freeze_time("2026-05-06T12:00:00+00:00")
async def test_handler_freezegun_smoke(
    storage_engine: object,
    schedule_config: object,
    system_context: object,
) -> None:
    """Freezegun matrix entry per spec §6.1: deterministic timestamps."""

    runner = _FakeRunner()
    deps = SchedulerDeps(
        storage_engine=storage_engine,  # type: ignore[arg-type]
        schedule_config=schedule_config,  # type: ignore[arg-type]
        system_context=system_context,  # type: ignore[arg-type]
        daily_bias_runner=runner,
    )
    handler = daily_bias.Handler()
    result = await handler.run(
        _ctx(deps, invoked_at=datetime(2026, 5, 6, 12, tzinfo=UTC), cid=uuid4()),
    )
    assert result.status == "ok"
    assert result.started_at == datetime(2026, 5, 6, 12, tzinfo=UTC)
