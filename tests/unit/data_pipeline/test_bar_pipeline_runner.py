"""Unit tests for :class:`ict_trader.data_pipeline.BarPipelineRunner`."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest

from ict_trader.data_pipeline import BarPipelineRunner
from ict_trader.data_pipeline.models import Candle, Timeframe
from ict_trader.data_pipeline.source.closed_bar import ClosedBarSourceStep


def _build_step(seq: int, ts: datetime) -> ClosedBarSourceStep:
    candle = Candle(
        symbol="NQ",
        timeframe=Timeframe.M1,
        ts_utc=ts,
        open=Decimal("18000"),
        high=Decimal("18001"),
        low=Decimal("17999"),
        close=Decimal("18000.5"),
        volume=Decimal("100"),
        is_closed=True,
    )
    return ClosedBarSourceStep(
        sequence=seq,
        candle=candle,
        source_id="recorded:nq",
        source_path=Path("/tmp/fake.parquet"),
        dataset_id="nq_test",
        series_id=uuid4(),
        series_source_id="recorded:nq:m1",
        data_watermark=ts,
        as_of=ts,
    )


class _FakeSource:
    def __init__(self, steps: list[ClosedBarSourceStep]) -> None:
        self._steps = steps

    async def iter_closed_bar_steps(self) -> AsyncIterator[ClosedBarSourceStep]:
        for step in self._steps:
            await asyncio.sleep(0)  # let the runner observe progress
            yield step


@pytest.mark.asyncio
async def test_unwired_runner_starts_and_reports_no_watermark() -> None:
    runner = BarPipelineRunner(source=None)
    await runner.start()
    try:
        assert runner.wired is False
        assert runner.last_watermark is None
        assert runner.stale_seconds is None
        assert runner.is_running is False
    finally:
        await runner.shutdown()


@pytest.mark.asyncio
async def test_runner_advances_watermark_per_step() -> None:
    ts1 = datetime(2026, 5, 7, 13, 0, tzinfo=UTC)
    ts2 = datetime(2026, 5, 7, 13, 1, tzinfo=UTC)
    source = _FakeSource([_build_step(0, ts1), _build_step(1, ts2)])
    runner = BarPipelineRunner(source=source)

    await runner.start()
    try:
        # Wait for the background task to drain both steps.
        for _ in range(40):
            if runner.last_watermark == ts2:
                break
            await asyncio.sleep(0.01)
    finally:
        await runner.shutdown()

    assert runner.wired is True
    assert runner.last_watermark == ts2
    assert runner.stale_seconds is not None
    assert runner.stale_seconds >= 0.0


@pytest.mark.asyncio
async def test_runner_invokes_step_handler() -> None:
    ts = datetime(2026, 5, 7, 13, 0, tzinfo=UTC)
    source = _FakeSource([_build_step(0, ts)])
    seen: list[ClosedBarSourceStep] = []

    async def handler(step: ClosedBarSourceStep) -> None:
        seen.append(step)

    runner = BarPipelineRunner(source=source, step_handler=handler)
    await runner.start()
    try:
        for _ in range(40):
            if seen:
                break
            await asyncio.sleep(0.01)
    finally:
        await runner.shutdown()

    assert len(seen) == 1
    assert seen[0].candle.ts_utc == ts


@pytest.mark.asyncio
async def test_inn197_runner_emits_consuming_info_log(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """INN-197: ``_run_loop`` must emit ``bar_pipeline_runner_consuming`` and
    ``bar_pipeline_runner_first_step`` info logs so the daemon log proves the
    source iteration started (the original bug had no info log between
    ``bar_pipeline_runner_starting`` and the first audit row, leaving PM
    unable to tell whether the consumer was alive)."""

    import logging as _logging

    ts = datetime(2026, 5, 7, 13, 0, tzinfo=UTC)
    source = _FakeSource([_build_step(0, ts), _build_step(1, ts.replace(minute=1))])
    runner = BarPipelineRunner(source=source)

    with caplog.at_level(
        _logging.INFO, logger="ict_trader.data_pipeline.bar_pipeline_runner"
    ):
        await runner.start()
        try:
            for _ in range(50):
                if runner.last_watermark is not None:
                    break
                await asyncio.sleep(0.01)
        finally:
            await runner.shutdown()

    messages = [r.getMessage() for r in caplog.records]
    assert any(
        "bar_pipeline_runner_starting" in m for m in messages
    ), messages
    assert any(
        "bar_pipeline_runner_consuming" in m for m in messages
    ), messages
    assert any(
        "bar_pipeline_runner_first_step" in m for m in messages
    ), messages


@pytest.mark.asyncio
async def test_shutdown_cancels_pending_iteration() -> None:
    """Slow source must not block ``shutdown()`` indefinitely."""

    class _SlowSource:
        async def iter_closed_bar_steps(
            self,
        ) -> AsyncIterator[ClosedBarSourceStep]:
            ts = datetime(2026, 5, 7, 13, 0, tzinfo=UTC)
            yield _build_step(0, ts)
            await asyncio.sleep(60)

    runner = BarPipelineRunner(source=_SlowSource())
    await runner.start()
    # Allow the first step to be processed before shutdown.
    for _ in range(40):
        if runner.last_watermark is not None:
            break
        await asyncio.sleep(0.01)
    await asyncio.wait_for(runner.shutdown(), timeout=2.0)
    assert runner.is_running is False
