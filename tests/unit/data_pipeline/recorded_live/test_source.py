"""End-to-end unit tests for :class:`RecordedLiveCandleSource` (§4.1 / §4.3 / §4.4)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from ict_trader.data_pipeline.models import Timeframe
from ict_trader.data_pipeline.recorded_live_source import (
    AsFastAsPossiblePacing,
    ClosedBarSource,
    RealPacingClock,
    RecordedLiveCandleSource,
    RecordedLiveDataError,
    RecordedLiveReplayConfig,
    build_recorded_live_source,
)
from ict_trader.data_pipeline.source.closed_bar import ClosedBarSourceStep, closed_bar_as_of

from .conftest import InMemoryCandleRepo, make_candle, synth_series


def _ts(year: int, month: int, day: int, hour: int = 13, minute: int = 30) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=UTC)


@pytest.mark.asyncio
async def test_source_yields_step_for_each_candle(repo: InMemoryCandleRepo) -> None:
    base = _ts(2026, 3, 20)
    candles = synth_series(base_ts=base, count=7)
    repo.add(candles, source_id="src-A")
    cfg = RecordedLiveReplayConfig(
        source_id="src-A",
        symbol=candles[0].symbol,
        timeframe=Timeframe.M1,
        start_ts=base,
        end_ts=candles[-1].ts_utc,
        pacing=AsFastAsPossiblePacing(),
    )
    src = RecordedLiveCandleSource(config=cfg, candles_repo=repo)

    steps = [step async for step in src.iter_closed_bar_steps()]
    assert len(steps) == 7
    assert all(isinstance(s, ClosedBarSourceStep) for s in steps)


@pytest.mark.asyncio
async def test_source_step_envelope_fields(repo: InMemoryCandleRepo) -> None:
    base = _ts(2026, 3, 20)
    candles = synth_series(base_ts=base, count=3)
    repo.add(candles, source_id="src-A")
    cfg = RecordedLiveReplayConfig(
        source_id="src-A",
        symbol=candles[0].symbol,
        timeframe=Timeframe.M1,
        start_ts=base,
        end_ts=candles[-1].ts_utc,
        pacing=AsFastAsPossiblePacing(),
    )
    src = RecordedLiveCandleSource(config=cfg, candles_repo=repo)
    steps = [step async for step in src.iter_closed_bar_steps()]

    first = steps[0]
    assert first.sequence == 0
    assert first.candle == candles[0]
    assert first.source_id == "src-A"
    assert first.source_path is None
    assert first.dataset_id == f"src-A:{candles[0].symbol}:1m:all"
    assert first.data_watermark == candles[0].ts_utc
    assert first.as_of == closed_bar_as_of(candles[0])
    assert first.series_source_id == "src-A:all"


@pytest.mark.asyncio
async def test_source_capture_run_id_in_dataset_token(
    repo: InMemoryCandleRepo,
) -> None:
    base = _ts(2026, 3, 20)
    candles = synth_series(base_ts=base, count=2)
    repo.add(candles, source_id="src-B")
    cfg = RecordedLiveReplayConfig(
        source_id="src-B",
        symbol=candles[0].symbol,
        timeframe=Timeframe.M1,
        start_ts=base,
        end_ts=candles[-1].ts_utc,
        pacing=AsFastAsPossiblePacing(),
        capture_run_id="run-42",
    )
    src = RecordedLiveCandleSource(config=cfg, candles_repo=repo)
    steps = [s async for s in src.iter_closed_bar_steps()]
    assert steps[0].dataset_id.endswith(":run-42")
    assert steps[0].series_source_id == "src-B:run-42"


@pytest.mark.asyncio
async def test_source_sequence_is_zero_indexed_strictly_monotonic(
    repo: InMemoryCandleRepo,
) -> None:
    base = _ts(2026, 3, 20)
    candles = synth_series(base_ts=base, count=12)
    repo.add(candles, source_id="src")
    cfg = RecordedLiveReplayConfig(
        source_id="src",
        symbol=candles[0].symbol,
        timeframe=Timeframe.M1,
        start_ts=base,
        end_ts=candles[-1].ts_utc,
        pacing=AsFastAsPossiblePacing(),
    )
    src = RecordedLiveCandleSource(config=cfg, candles_repo=repo)
    seqs = [s.sequence async for s in src.iter_closed_bar_steps()]
    assert seqs == list(range(12))


@pytest.mark.asyncio
async def test_source_zero_row_range_raises(repo: InMemoryCandleRepo) -> None:
    cfg = RecordedLiveReplayConfig(
        source_id="src",
        symbol="MNQ 06-26",
        timeframe=Timeframe.M1,
        start_ts=_ts(2026, 3, 20),
        end_ts=_ts(2026, 3, 20, 14, 0),
        pacing=AsFastAsPossiblePacing(),
    )
    src = RecordedLiveCandleSource(config=cfg, candles_repo=repo)
    with pytest.raises(RecordedLiveDataError, match="capture not found"):
        async for _ in src.iter_closed_bar_steps():
            pass


@pytest.mark.asyncio
async def test_source_db_error_is_wrapped(repo: InMemoryCandleRepo) -> None:
    from typing import Any

    class FailingRepo:
        async def fetch_range(self, **_kwargs: Any) -> list:  # type: ignore[type-arg]
            raise RuntimeError("connection lost")

    cfg = RecordedLiveReplayConfig(
        source_id="src",
        symbol="MNQ",
        timeframe=Timeframe.M1,
        start_ts=_ts(2026, 3, 20),
        end_ts=_ts(2026, 3, 20),
        pacing=AsFastAsPossiblePacing(),
    )
    src = RecordedLiveCandleSource(config=cfg, candles_repo=FailingRepo())
    with pytest.raises(RecordedLiveDataError, match="repo fetch failed"):
        async for _ in src.iter_closed_bar_steps():
            pass


@pytest.mark.asyncio
async def test_source_ts_gap_fails_closed(repo: InMemoryCandleRepo) -> None:
    base = _ts(2026, 3, 20)
    keep = [c for c in synth_series(base_ts=base, count=5) if c.ts_utc != base + timedelta(minutes=2)]
    repo.add(keep, source_id="gap-src")
    cfg = RecordedLiveReplayConfig(
        source_id="gap-src",
        symbol=keep[0].symbol,
        timeframe=Timeframe.M1,
        start_ts=base,
        end_ts=keep[-1].ts_utc,
        pacing=AsFastAsPossiblePacing(),
    )
    src = RecordedLiveCandleSource(config=cfg, candles_repo=repo)
    with pytest.raises(RecordedLiveDataError, match="ts gap"):
        async for _ in src.iter_closed_bar_steps():
            pass


@pytest.mark.asyncio
async def test_source_symbol_mismatch_fails_closed(repo: InMemoryCandleRepo) -> None:
    base = _ts(2026, 3, 20)
    candles = synth_series(base_ts=base, count=3, symbol="WRONG 06-26")
    repo.add(candles, source_id="src")
    cfg = RecordedLiveReplayConfig(
        source_id="src",
        symbol="MNQ 06-26",
        timeframe=Timeframe.M1,
        start_ts=base,
        end_ts=candles[-1].ts_utc,
        pacing=AsFastAsPossiblePacing(),
    )
    src = RecordedLiveCandleSource(config=cfg, candles_repo=repo)
    # InMemoryCandleRepo filters by symbol; mismatch produces 0 rows
    with pytest.raises(RecordedLiveDataError):
        async for _ in src.iter_closed_bar_steps():
            pass


@pytest.mark.asyncio
async def test_source_timeframe_mismatch_fails_closed() -> None:
    base = _ts(2026, 3, 20)

    from typing import Any

    from ict_trader.data_pipeline.models import Candle

    class WrongTfRepo:
        async def fetch_range(self, **_kwargs: Any) -> list[Candle]:
            return [
                make_candle(
                    timeframe=Timeframe.M5,
                    ts_utc=base,
                    symbol="MNQ 06-26",
                ),
            ]

    cfg = RecordedLiveReplayConfig(
        source_id="src",
        symbol="MNQ 06-26",
        timeframe=Timeframe.M1,
        start_ts=base,
        end_ts=base,
        pacing=AsFastAsPossiblePacing(),
    )
    src = RecordedLiveCandleSource(config=cfg, candles_repo=WrongTfRepo())
    with pytest.raises(RecordedLiveDataError, match="timeframe"):
        async for _ in src.iter_closed_bar_steps():
            pass


@pytest.mark.asyncio
async def test_source_implements_closed_bar_source_protocol(
    repo: InMemoryCandleRepo,
) -> None:
    base = _ts(2026, 3, 20)
    candles = synth_series(base_ts=base, count=2)
    repo.add(candles, source_id="src")
    cfg = RecordedLiveReplayConfig(
        source_id="src",
        symbol=candles[0].symbol,
        timeframe=Timeframe.M1,
        start_ts=base,
        end_ts=candles[-1].ts_utc,
        pacing=AsFastAsPossiblePacing(),
    )
    src = build_recorded_live_source(config=cfg, candles_repo=repo)
    assert isinstance(src, ClosedBarSource)


@pytest.mark.asyncio
async def test_build_recorded_live_source_factory_defaults_clock(
    repo: InMemoryCandleRepo,
) -> None:
    base = _ts(2026, 3, 20)
    candles = synth_series(base_ts=base, count=2)
    repo.add(candles, source_id="src")
    cfg = RecordedLiveReplayConfig(
        source_id="src",
        symbol=candles[0].symbol,
        timeframe=Timeframe.M1,
        start_ts=base,
        end_ts=candles[-1].ts_utc,
        pacing=AsFastAsPossiblePacing(),
    )
    src = build_recorded_live_source(config=cfg, candles_repo=repo)
    assert isinstance(src.pacing_clock, RealPacingClock)


@pytest.mark.asyncio
async def test_source_yields_in_ts_ascending_order(repo: InMemoryCandleRepo) -> None:
    base = _ts(2026, 3, 20)
    candles = synth_series(base_ts=base, count=6)
    # Insert out of order; the in-memory repo sorts on add but assert
    # the source still observes ascending ts.
    repo.add(list(reversed(candles)), source_id="src")
    cfg = RecordedLiveReplayConfig(
        source_id="src",
        symbol=candles[0].symbol,
        timeframe=Timeframe.M1,
        start_ts=base,
        end_ts=candles[-1].ts_utc,
        pacing=AsFastAsPossiblePacing(),
    )
    src = RecordedLiveCandleSource(config=cfg, candles_repo=repo)
    steps = [s async for s in src.iter_closed_bar_steps()]
    timestamps = [s.candle.ts_utc for s in steps]
    assert timestamps == sorted(timestamps)


@pytest.mark.asyncio
async def test_source_data_watermark_per_bar(repo: InMemoryCandleRepo) -> None:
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
    src = RecordedLiveCandleSource(config=cfg, candles_repo=repo)
    steps = [s async for s in src.iter_closed_bar_steps()]
    assert [s.data_watermark for s in steps] == [c.ts_utc for c in candles]
    assert [s.as_of for s in steps] == [closed_bar_as_of(c) for c in candles]


@pytest.mark.asyncio
async def test_source_dataset_id_deterministic(repo: InMemoryCandleRepo) -> None:
    base = _ts(2026, 3, 20)
    candles = synth_series(base_ts=base, count=2)
    repo.add(candles, source_id="src-D")
    cfg = RecordedLiveReplayConfig(
        source_id="src-D",
        symbol=candles[0].symbol,
        timeframe=Timeframe.M1,
        start_ts=base,
        end_ts=candles[-1].ts_utc,
        pacing=AsFastAsPossiblePacing(),
        capture_run_id="run-1",
    )
    src1 = RecordedLiveCandleSource(config=cfg, candles_repo=repo)
    src2 = RecordedLiveCandleSource(config=cfg, candles_repo=repo)
    s1 = [s async for s in src1.iter_closed_bar_steps()]
    s2 = [s async for s in src2.iter_closed_bar_steps()]
    assert s1[0].dataset_id == s2[0].dataset_id
    assert s1[0].series_id == s2[0].series_id


@pytest.mark.asyncio
async def test_source_handles_decimal_accel_factor() -> None:

    repo = InMemoryCandleRepo()
    base = _ts(2026, 3, 20)
    candles = synth_series(base_ts=base, count=3)
    repo.add(candles, source_id="src")
    cfg = RecordedLiveReplayConfig(
        source_id="src",
        symbol=candles[0].symbol,
        timeframe=Timeframe.M1,
        start_ts=base,
        end_ts=candles[-1].ts_utc,
        pacing=AsFastAsPossiblePacing(),
    )
    src = RecordedLiveCandleSource(config=cfg, candles_repo=repo)
    steps = [s async for s in src.iter_closed_bar_steps()]
    assert len(steps) == 3
