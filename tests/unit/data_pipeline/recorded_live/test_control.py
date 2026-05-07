"""ReplayControl unit tests — pause / cancel / fast-forward (§4.5)."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

import pytest

from ict_trader.data_pipeline.models import Candle, Timeframe
from ict_trader.data_pipeline.recorded_live_source import (
    AsFastAsPossiblePacing,
    RecordedLiveCandleSource,
    RecordedLiveDataError,
    RecordedLiveReplayConfig,
    ReplayControl,
)

from .conftest import InMemoryCandleRepo, synth_series


def _ts(year: int, month: int, day: int) -> datetime:
    return datetime(year, month, day, 13, 30, tzinfo=UTC)


def _build(
    repo: InMemoryCandleRepo, count: int, control: ReplayControl
) -> tuple[RecordedLiveCandleSource, list[Candle]]:
    base = _ts(2026, 3, 20)
    candles = synth_series(base_ts=base, count=count)
    repo.add(candles, source_id="src")
    cfg = RecordedLiveReplayConfig(
        source_id="src",
        symbol=candles[0].symbol,
        timeframe=Timeframe.M1,
        start_ts=base,
        end_ts=candles[-1].ts_utc,
        pacing=AsFastAsPossiblePacing(),
    )
    src = RecordedLiveCandleSource(
        config=cfg, candles_repo=repo, control=control
    )
    return src, candles


def test_replay_control_defaults() -> None:
    ctrl = ReplayControl()
    assert isinstance(ctrl.pause_event, asyncio.Event)
    assert isinstance(ctrl.cancel_event, asyncio.Event)
    assert ctrl.fast_forward_to is None
    assert not ctrl.pause_event.is_set()
    assert not ctrl.cancel_event.is_set()


def test_set_fast_forward_rejects_naive_ts() -> None:
    ctrl = ReplayControl()
    with pytest.raises(RecordedLiveDataError, match="UTC"):
        ctrl.set_fast_forward(datetime(2026, 3, 20))


def test_set_fast_forward_monotonic_ratchet() -> None:
    ctrl = ReplayControl()
    ctrl.set_fast_forward(datetime(2026, 3, 20, 14, 0, tzinfo=UTC))
    with pytest.raises(RecordedLiveDataError, match="cannot move backwards"):
        ctrl.set_fast_forward(datetime(2026, 3, 20, 13, 0, tzinfo=UTC))


def test_set_fast_forward_allows_monotonic_increase() -> None:
    ctrl = ReplayControl()
    ctrl.set_fast_forward(datetime(2026, 3, 20, 14, 0, tzinfo=UTC))
    ctrl.set_fast_forward(datetime(2026, 3, 20, 14, 30, tzinfo=UTC))
    assert ctrl.fast_forward_to == datetime(2026, 3, 20, 14, 30, tzinfo=UTC)


@pytest.mark.asyncio
async def test_cancel_event_stops_iteration_immediately(
    repo: InMemoryCandleRepo,
) -> None:
    ctrl = ReplayControl()
    ctrl.cancel_event.set()
    src, _ = _build(repo, count=5, control=ctrl)
    steps = [s async for s in src.iter_closed_bar_steps()]
    assert steps == []


@pytest.mark.asyncio
async def test_cancel_event_mid_replay_stops_iteration(
    repo: InMemoryCandleRepo,
) -> None:
    ctrl = ReplayControl()
    src, _candles = _build(repo, count=10, control=ctrl)
    collected = []
    async for step in src.iter_closed_bar_steps():
        collected.append(step)
        if len(collected) >= 3:
            ctrl.cancel_event.set()
    assert len(collected) == 3


@pytest.mark.asyncio
async def test_pause_event_blocks_then_resumes(repo: InMemoryCandleRepo) -> None:
    from ict_trader.data_pipeline.source.closed_bar import ClosedBarSourceStep

    ctrl = ReplayControl()
    src, _ = _build(repo, count=3, control=ctrl)

    async def producer() -> list[ClosedBarSourceStep]:
        return [s async for s in src.iter_closed_bar_steps()]

    ctrl.pause_event.set()
    task = asyncio.create_task(producer())
    await asyncio.sleep(0.05)
    assert not task.done()
    ctrl.pause_event.clear()
    steps = await asyncio.wait_for(task, timeout=2.0)
    assert len(steps) == 3


@pytest.mark.asyncio
async def test_pause_then_cancel_releases_iteration(
    repo: InMemoryCandleRepo,
) -> None:
    from ict_trader.data_pipeline.source.closed_bar import ClosedBarSourceStep

    ctrl = ReplayControl()
    src, _ = _build(repo, count=5, control=ctrl)

    async def producer() -> list[ClosedBarSourceStep]:
        return [s async for s in src.iter_closed_bar_steps()]

    ctrl.pause_event.set()
    task = asyncio.create_task(producer())
    await asyncio.sleep(0.05)
    ctrl.cancel_event.set()
    steps = await asyncio.wait_for(task, timeout=2.0)
    assert steps == []


@pytest.mark.asyncio
async def test_fast_forward_skips_bars_before_threshold(
    repo: InMemoryCandleRepo,
) -> None:
    base = _ts(2026, 3, 20)
    candles = synth_series(base_ts=base, count=10)
    repo.add(candles, source_id="src")
    cfg = RecordedLiveReplayConfig(
        source_id="src",
        symbol=candles[0].symbol,
        timeframe=Timeframe.M1,
        start_ts=base,
        end_ts=candles[-1].ts_utc,
        pacing=AsFastAsPossiblePacing(),
    )
    ctrl = ReplayControl()
    ctrl.set_fast_forward(base + timedelta(minutes=5))
    src = RecordedLiveCandleSource(config=cfg, candles_repo=repo, control=ctrl)
    steps = [s async for s in src.iter_closed_bar_steps()]
    assert len(steps) == 5
    assert steps[0].candle.ts_utc == base + timedelta(minutes=5)


@pytest.mark.asyncio
async def test_fast_forward_past_end_yields_zero(
    repo: InMemoryCandleRepo,
) -> None:
    base = _ts(2026, 3, 20)
    candles = synth_series(base_ts=base, count=4)
    repo.add(candles, source_id="src")
    cfg = RecordedLiveReplayConfig(
        source_id="src",
        symbol=candles[0].symbol,
        timeframe=Timeframe.M1,
        start_ts=base,
        end_ts=candles[-1].ts_utc,
        pacing=AsFastAsPossiblePacing(),
    )
    ctrl = ReplayControl()
    ctrl.set_fast_forward(candles[-1].ts_utc + timedelta(minutes=5))
    src = RecordedLiveCandleSource(config=cfg, candles_repo=repo, control=ctrl)
    steps = [s async for s in src.iter_closed_bar_steps()]
    assert steps == []
