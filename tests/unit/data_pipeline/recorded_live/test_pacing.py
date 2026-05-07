"""Pacing engine unit tests — fake-clock equivalence + sleep budget (§4.2 / §4.6 / §1.3.8)."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from ict_trader.data_pipeline.models import Timeframe
from ict_trader.data_pipeline.recorded_live_source import (
    AcceleratedPacing,
    AsFastAsPossiblePacing,
    PacingClock,
    RealPacingClock,
    RealTimePacing,
    RecordedLiveCandleSource,
    RecordedLivePacing,
    RecordedLiveReplayConfig,
)

from .conftest import InMemoryCandleRepo, synth_series


class FakePacingClock:
    """Fake :class:`PacingClock` — records sleep calls, advances monotonic time."""

    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def monotonic(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        if seconds > 0:
            self.now += seconds


def _ts(year: int, month: int, day: int, hour: int = 13, minute: int = 30) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=UTC)


def _build_source(
    *,
    repo: InMemoryCandleRepo,
    pacing: RecordedLivePacing,
    clock: PacingClock,
    timeframe: Timeframe = Timeframe.M1,
    count: int = 5,
) -> RecordedLiveCandleSource:
    base = _ts(2026, 3, 20)
    candles = synth_series(base_ts=base, count=count, timeframe=timeframe)
    repo.add(candles, source_id="src-A")
    cfg = RecordedLiveReplayConfig(
        source_id="src-A",
        symbol=candles[0].symbol,
        timeframe=timeframe,
        start_ts=base,
        end_ts=candles[-1].ts_utc,
        pacing=pacing,
    )
    return RecordedLiveCandleSource(
        config=cfg, candles_repo=repo, pacing_clock=clock
    )


@pytest.mark.asyncio
async def test_real_pacing_clock_is_protocol() -> None:
    assert isinstance(RealPacingClock(), PacingClock)


@pytest.mark.asyncio
async def test_real_pacing_clock_sleep_zero_is_noop() -> None:
    clock = RealPacingClock()
    await clock.sleep(0.0)
    await clock.sleep(-1.0)


@pytest.mark.asyncio
async def test_as_fast_as_possible_emits_no_sleep(repo: InMemoryCandleRepo) -> None:
    clock = FakePacingClock()
    source = _build_source(repo=repo, pacing=AsFastAsPossiblePacing(), clock=clock)
    steps = [s async for s in source.iter_closed_bar_steps()]
    assert len(steps) == 5
    assert clock.sleeps == []


@pytest.mark.asyncio
async def test_real_time_pacing_sleeps_one_full_interval_per_step(
    repo: InMemoryCandleRepo,
) -> None:
    clock = FakePacingClock()
    source = _build_source(
        repo=repo, pacing=RealTimePacing(), clock=clock, timeframe=Timeframe.M1, count=4
    )
    steps = [s async for s in source.iter_closed_bar_steps()]
    assert len(steps) == 4
    # First bar has no sleep budget (anchor); subsequent 3 sleep ~60s each.
    positive_sleeps = [s for s in clock.sleeps if s > 0]
    assert len(positive_sleeps) == 3
    for s in positive_sleeps:
        assert abs(s - 60.0) < 0.5


@pytest.mark.asyncio
async def test_accelerated_pacing_60x_60s_step_collapses_to_1s(
    repo: InMemoryCandleRepo,
) -> None:
    clock = FakePacingClock()
    source = _build_source(
        repo=repo,
        pacing=AcceleratedPacing(accel_factor=Decimal("60")),
        clock=clock,
        count=4,
    )
    steps = [s async for s in source.iter_closed_bar_steps()]
    assert len(steps) == 4
    positive_sleeps = [s for s in clock.sleeps if s > 0]
    assert len(positive_sleeps) == 3
    for s in positive_sleeps:
        assert abs(s - 1.0) < 0.05


@pytest.mark.asyncio
async def test_accelerated_pacing_600x_60s_step_collapses_to_0_1s(
    repo: InMemoryCandleRepo,
) -> None:
    clock = FakePacingClock()
    source = _build_source(
        repo=repo,
        pacing=AcceleratedPacing(accel_factor=Decimal("600")),
        clock=clock,
    )
    steps = [s async for s in source.iter_closed_bar_steps()]
    assert len(steps) == 5
    positive_sleeps = [s for s in clock.sleeps if s > 0]
    assert all(abs(s - 0.1) < 0.01 for s in positive_sleeps)


@pytest.mark.asyncio
async def test_pacing_equivalence_three_modes_yield_identical_steps(
    repo: InMemoryCandleRepo,
) -> None:
    """§1.3.8: three pacing modes must yield byte-identical envelopes."""

    from ict_trader.data_pipeline.source.closed_bar import ClosedBarSourceStep

    base = _ts(2026, 3, 20)
    candles = synth_series(base_ts=base, count=10, timeframe=Timeframe.M1)
    repo.add(candles, source_id="src-eq")
    end_ts = candles[-1].ts_utc

    pacing_modes: tuple[RecordedLivePacing, ...] = (
        AsFastAsPossiblePacing(),
        AcceleratedPacing(accel_factor=Decimal("60")),
        AcceleratedPacing(accel_factor=Decimal("600")),
    )

    streams: list[list[ClosedBarSourceStep]] = []
    for pacing in pacing_modes:
        cfg = RecordedLiveReplayConfig(
            source_id="src-eq",
            symbol=candles[0].symbol,
            timeframe=Timeframe.M1,
            start_ts=base,
            end_ts=end_ts,
            pacing=pacing,
        )
        clock = FakePacingClock()
        src = RecordedLiveCandleSource(
            config=cfg, candles_repo=repo, pacing_clock=clock
        )
        streams.append([s async for s in src.iter_closed_bar_steps()])

    base_stream = streams[0]
    assert len(base_stream) == 10
    for other in streams[1:]:
        assert len(other) == len(base_stream)
        for a, b in zip(base_stream, other, strict=True):
            assert a.sequence == b.sequence
            assert a.candle == b.candle
            assert a.source_id == b.source_id
            assert a.dataset_id == b.dataset_id
            assert a.series_id == b.series_id
            assert a.series_source_id == b.series_source_id
            assert a.data_watermark == b.data_watermark
            assert a.as_of == b.as_of


@pytest.mark.asyncio
async def test_pacing_5m_timeframe_real_time_uses_300s_intervals(
    repo: InMemoryCandleRepo,
) -> None:
    clock = FakePacingClock()
    source = _build_source(
        repo=repo, pacing=RealTimePacing(), clock=clock, timeframe=Timeframe.M5, count=3
    )
    steps = [s async for s in source.iter_closed_bar_steps()]
    assert len(steps) == 3
    positive_sleeps = [s for s in clock.sleeps if s > 0]
    assert len(positive_sleeps) == 2
    for s in positive_sleeps:
        assert abs(s - 300.0) < 1.0


@pytest.mark.asyncio
async def test_pacing_15m_timeframe_real_time_uses_900s_intervals(
    repo: InMemoryCandleRepo,
) -> None:
    clock = FakePacingClock()
    source = _build_source(
        repo=repo,
        pacing=RealTimePacing(),
        clock=clock,
        timeframe=Timeframe.M15,
        count=2,
    )
    steps = [s async for s in source.iter_closed_bar_steps()]
    assert len(steps) == 2
    positive_sleeps = [s for s in clock.sleeps if s > 0]
    assert len(positive_sleeps) == 1
    assert abs(positive_sleeps[0] - 900.0) < 2.0


@pytest.mark.asyncio
async def test_real_pacing_clock_sleep_actually_yields(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Smoke test that RealPacingClock.sleep actually awaits ``asyncio.sleep``."""

    sleep_called: list[float] = []

    async def fake_async_sleep(seconds: float) -> None:
        sleep_called.append(seconds)

    monkeypatch.setattr(asyncio, "sleep", fake_async_sleep)
    clock = RealPacingClock()
    await clock.sleep(0.5)
    assert sleep_called == [0.5]
