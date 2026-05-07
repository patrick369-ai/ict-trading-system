"""Unit tests for the five INN-189-promoted scheduler handlers.

Each handler shares the same exit shape:
- audit_log marker on first run + idempotent skip on a second invocation
  inside the same business window;
- ``status="no_op"`` summary when the optional ``deps.<runner>`` is not
  yet wired (per spec §3.3 ``no_op`` semantics);
- ``status="ok"`` when the runner / callback is wired, with metrics
  merged into the JobResult.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest

from ict_trader.scheduler.deps import SchedulerDeps
from ict_trader.scheduler.jobs import (
    cost_report,
    daily_review,
    orderflow,
    session_bias,
    weekly_review,
)
from ict_trader.scheduler.types import JobContext


def _ctx(
    deps: SchedulerDeps,
    *,
    job_name: str,
    invoked_at: datetime,
    cid: UUID,
    misfire_grace_time_seconds: float = 600.0,
) -> JobContext:
    return JobContext(
        job_name=job_name,
        job_id=job_name,
        scheduled_run_time=invoked_at,
        invoked_at=invoked_at,
        correlation_id=cid,
        misfire_grace_time_seconds=misfire_grace_time_seconds,
        deps=deps,
    )


# ---------------------------------------------------------------------------
# session_bias
# ---------------------------------------------------------------------------


class _FakeSessionRunner:
    def __init__(self) -> None:
        self.calls: list[tuple[str, UUID]] = []

    async def run(self, *, session: str, correlation_id: UUID) -> object:
        self.calls.append((session, correlation_id))

        class _Result:
            summary = f"session_bias {session} done"
            metrics: dict[str, int | float | str] = {"llm_latency_ms": 800}

        return _Result()


@pytest.mark.asyncio
async def test_session_bias_no_op_when_runner_missing(deps: SchedulerDeps) -> None:
    invoked_at = datetime(2026, 5, 7, 11, 0, tzinfo=UTC)  # 07:00 NY (NY AM)
    result = await session_bias.Handler().run(
        _ctx(deps, job_name="session_bias", invoked_at=invoked_at, cid=uuid4()),
    )
    assert result.status == "no_op"
    assert result.metrics["runner_present"] == 0
    assert result.metrics["session"] == "ny_am"


@pytest.mark.asyncio
async def test_session_bias_runs_runner_and_idempotently_skips(
    storage_engine: object,
    schedule_config: object,
    system_context: object,
) -> None:
    runner = _FakeSessionRunner()
    deps = SchedulerDeps(
        storage_engine=storage_engine,  # type: ignore[arg-type]
        schedule_config=schedule_config,  # type: ignore[arg-type]
        system_context=system_context,  # type: ignore[arg-type]
        session_bias_runner=runner,
    )

    invoked_at = datetime(2026, 5, 7, 11, 0, tzinfo=UTC)
    handler = session_bias.Handler()
    first = await handler.run(
        _ctx(deps, job_name="session_bias", invoked_at=invoked_at, cid=uuid4()),
    )
    assert first.status == "ok"
    assert first.metrics["runner_present"] == 1
    assert runner.calls and runner.calls[0][0] == "ny_am"

    # Same business window → idempotent skip.
    second = await handler.run(
        _ctx(deps, job_name="session_bias", invoked_at=invoked_at, cid=uuid4()),
    )
    assert second.status == "skipped"
    assert second.metrics["idempotent_skip"] == 1


# ---------------------------------------------------------------------------
# orderflow
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_orderflow_records_audit_with_callback(
    storage_engine: object,
    schedule_config: object,
    system_context: object,
) -> None:
    seen: list[dict[str, object]] = []

    async def callback(payload: dict[str, object]) -> None:
        seen.append(payload)

    deps = SchedulerDeps(
        storage_engine=storage_engine,  # type: ignore[arg-type]
        schedule_config=schedule_config,  # type: ignore[arg-type]
        system_context=system_context,  # type: ignore[arg-type]
        engine_event_callback=callback,
    )
    invoked_at = datetime(2026, 5, 7, 14, 0, tzinfo=UTC)
    result = await orderflow.Handler().run(
        _ctx(
            deps,
            job_name="orderflow",
            invoked_at=invoked_at,
            cid=uuid4(),
            misfire_grace_time_seconds=120.0,
        ),
    )
    assert result.status == "ok"
    assert result.metrics["callback_present"] == 1
    assert result.metrics["tick_emitted"] == 1
    assert seen and seen[0]["event"] == "orderflow_refresh_requested"


@pytest.mark.asyncio
async def test_orderflow_records_audit_without_callback(
    storage_engine: object,
    schedule_config: object,
    system_context: object,
) -> None:
    deps = SchedulerDeps(
        storage_engine=storage_engine,  # type: ignore[arg-type]
        schedule_config=schedule_config,  # type: ignore[arg-type]
        system_context=system_context,  # type: ignore[arg-type]
    )
    invoked_at = datetime(2026, 5, 7, 14, 0, tzinfo=UTC)
    result = await orderflow.Handler().run(
        _ctx(
            deps,
            job_name="orderflow",
            invoked_at=invoked_at,
            cid=uuid4(),
            misfire_grace_time_seconds=120.0,
        ),
    )
    assert result.status == "ok"
    assert result.metrics["callback_present"] == 0
    assert result.metrics["tick_emitted"] == 0


# ---------------------------------------------------------------------------
# daily_review
# ---------------------------------------------------------------------------


class _FakeReviewRunner:
    def __init__(self) -> None:
        self.daily_calls: list[UUID] = []
        self.weekly_calls: list[UUID] = []

    async def run_daily_review(
        self, *, trading_day: object, correlation_id: UUID
    ) -> object:
        del trading_day
        self.daily_calls.append(correlation_id)

        class _Result:
            summary = "review summarized 5 closed positions"
            metrics: dict[str, int | float | str] = {"closed": 5, "win_rate": 0.6}

        return _Result()

    async def run_weekly_review(
        self, *, week_label: str, correlation_id: UUID
    ) -> object:
        del week_label
        self.weekly_calls.append(correlation_id)

        class _Result:
            summary = "weekly review of 18 closed positions"
            metrics: dict[str, int | float | str] = {"closed": 18}

        return _Result()


@pytest.mark.asyncio
async def test_daily_review_no_op_when_runner_missing(deps: SchedulerDeps) -> None:
    invoked_at = datetime(2026, 5, 7, 20, 0, tzinfo=UTC)  # 16:00 NY
    result = await daily_review.Handler().run(
        _ctx(deps, job_name="daily_review", invoked_at=invoked_at, cid=uuid4()),
    )
    assert result.status == "no_op"
    assert result.metrics["runner_present"] == 0


@pytest.mark.asyncio
async def test_daily_review_runs_and_skips_second_call(
    storage_engine: object,
    schedule_config: object,
    system_context: object,
) -> None:
    runner = _FakeReviewRunner()
    deps = SchedulerDeps(
        storage_engine=storage_engine,  # type: ignore[arg-type]
        schedule_config=schedule_config,  # type: ignore[arg-type]
        system_context=system_context,  # type: ignore[arg-type]
        review_runner=runner,
    )
    invoked_at = datetime(2026, 5, 7, 20, 0, tzinfo=UTC)

    first = await daily_review.Handler().run(
        _ctx(deps, job_name="daily_review", invoked_at=invoked_at, cid=uuid4()),
    )
    assert first.status == "ok"
    assert runner.daily_calls

    second = await daily_review.Handler().run(
        _ctx(deps, job_name="daily_review", invoked_at=invoked_at, cid=uuid4()),
    )
    assert second.status == "skipped"


# ---------------------------------------------------------------------------
# weekly_review
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_weekly_review_runs_and_skips_second_call(
    storage_engine: object,
    schedule_config: object,
    system_context: object,
) -> None:
    runner = _FakeReviewRunner()
    deps = SchedulerDeps(
        storage_engine=storage_engine,  # type: ignore[arg-type]
        schedule_config=schedule_config,  # type: ignore[arg-type]
        system_context=system_context,  # type: ignore[arg-type]
        review_runner=runner,
    )
    invoked_at = datetime(2026, 5, 8, 21, 0, tzinfo=UTC)  # Friday 17:00 NY

    first = await weekly_review.Handler().run(
        _ctx(
            deps,
            job_name="weekly_review",
            invoked_at=invoked_at,
            cid=uuid4(),
            misfire_grace_time_seconds=3600.0,
        ),
    )
    assert first.status == "ok"
    assert runner.weekly_calls

    second = await weekly_review.Handler().run(
        _ctx(
            deps,
            job_name="weekly_review",
            invoked_at=invoked_at,
            cid=uuid4(),
            misfire_grace_time_seconds=3600.0,
        ),
    )
    assert second.status == "skipped"


# ---------------------------------------------------------------------------
# cost_report
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_cost_report_inline_aggregation(
    storage_engine: object,
    schedule_config: object,
    system_context: object,
) -> None:
    deps = SchedulerDeps(
        storage_engine=storage_engine,  # type: ignore[arg-type]
        schedule_config=schedule_config,  # type: ignore[arg-type]
        system_context=system_context,  # type: ignore[arg-type]
    )
    invoked_at = datetime(2026, 5, 1, 4, 0, tzinfo=UTC)  # 1st 00:00 NY DST
    result = await cost_report.Handler().run(
        _ctx(
            deps,
            job_name="cost_report",
            invoked_at=invoked_at,
            cid=uuid4(),
            misfire_grace_time_seconds=7200.0,
        ),
    )
    assert result.status == "ok"
    assert result.metrics["runner_present"] == 0
    # No llm_call_log rows in the in-memory DB → counts are zero.
    assert result.metrics["calls"] == 0
    assert result.metrics["input_tokens"] == 0
    assert result.metrics["output_tokens"] == 0
