"""Unit tests for deterministic local historical bar-stream replay."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest

from ict_trader.data_pipeline import (
    Candle,
    CandleSeries,
    LocalHistoricalBarStream,
    LocalHistoricalCandleSource,
    LocalHistoricalDataError,
    Timeframe,
    closed_bar_as_of,
)
from tests.fixtures.m1_replay_data import (
    M1_LOCAL_HISTORICAL_MANIFEST_PATH,
    M1_USER_NQ_06_26_REALDATA_SLICE_DATASET_ID,
)


def test_local_historical_bar_stream_emits_user_nq_slice_in_order() -> None:
    stream = LocalHistoricalCandleSource(M1_LOCAL_HISTORICAL_MANIFEST_PATH).load_bar_stream(
        M1_USER_NQ_06_26_REALDATA_SLICE_DATASET_ID
    )

    bars = list(stream.iter_bars())
    candles = [bar.candle for bar in bars]

    assert stream.source_id == "m1-local-historical-candles-v1"
    assert stream.dataset_id == M1_USER_NQ_06_26_REALDATA_SLICE_DATASET_ID
    assert stream.series.symbol == "NQ 06-26"
    assert stream.series.timeframe == Timeframe.M1
    assert stream.final_data_watermark == datetime(2026, 3, 20, 13, 49, tzinfo=UTC)
    assert len(bars) == 20
    assert [bar.sequence for bar in bars] == list(range(20))
    assert candles[0].ts_utc == datetime(2026, 3, 20, 13, 30, tzinfo=UTC)
    assert candles[-1].ts_utc == datetime(2026, 3, 20, 13, 49, tzinfo=UTC)
    assert [bar.data_watermark for bar in bars] == [candle.ts_utc for candle in candles]
    assert [bar.as_of for bar in bars] == [closed_bar_as_of(candle) for candle in candles]
    assert [candle.ts_utc for candle in stream.iter_candles()] == [
        candle.ts_utc for candle in candles
    ]
    assert all(candle.is_closed for candle in candles)
    assert all(bar.source_id == stream.source_id for bar in bars)
    assert all(bar.dataset_id == stream.dataset_id for bar in bars)
    assert all(bar.series_id == stream.series.id for bar in bars)
    assert all(bar.series_source_id == stream.series.source_id for bar in bars)


def test_local_historical_closed_bar_source_steps_map_clean_stream_envelope() -> None:
    stream = LocalHistoricalCandleSource(M1_LOCAL_HISTORICAL_MANIFEST_PATH).load_bar_stream(
        M1_USER_NQ_06_26_REALDATA_SLICE_DATASET_ID
    )

    steps = list(stream.iter_closed_bar_steps())

    assert [step.sequence for step in steps] == list(range(20))
    assert [step.candle.ts_utc for step in steps] == [
        candle.ts_utc for candle in stream.series.candles
    ]
    assert [step.data_watermark for step in steps] == [
        candle.ts_utc for candle in stream.series.candles
    ]
    assert [step.as_of for step in steps] == [
        closed_bar_as_of(candle) for candle in stream.series.candles
    ]
    assert all(step.source_id == stream.source_id for step in steps)
    assert all(step.dataset_id == stream.dataset_id for step in steps)
    assert all(step.series_id == stream.series.id for step in steps)
    assert all(step.series_source_id == stream.series.source_id for step in steps)
    assert all(step.candle.is_closed for step in steps)


def test_local_historical_bar_stream_fails_closed_on_open_bar_by_default() -> None:
    series = _series(
        (
            _candle(30),
            _candle(31, is_closed=False),
        )
    )
    stream = LocalHistoricalBarStream.from_series(series)

    with pytest.raises(LocalHistoricalDataError) as exc:
        list(stream.iter_candles())

    assert str(exc.value).startswith("[data]")
    assert "open candle" in str(exc.value)


def test_local_historical_closed_bar_steps_fail_closed_on_open_bar_by_default() -> None:
    stream = LocalHistoricalBarStream.from_series(
        _series((_candle(30), _candle(31, is_closed=False)))
    )

    with pytest.raises(LocalHistoricalDataError) as exc:
        list(stream.iter_closed_bar_steps())

    assert str(exc.value).startswith("[data]")
    assert "open candle" in str(exc.value)


def test_local_historical_bar_stream_can_skip_open_bars_when_explicit() -> None:
    series = _series(
        (
            _candle(30),
            _candle(31, is_closed=False),
            _candle(32),
        )
    )
    stream = LocalHistoricalBarStream.from_series(series, closed_bar_policy="skip")

    assert [candle.ts_utc.minute for candle in stream.iter_candles()] == [30, 32]


def test_local_historical_closed_bar_steps_reject_duplicate_timestamps_by_default() -> None:
    duplicate = _candle(30)
    series = CandleSeries.model_construct(
        id=uuid4(),
        source_id="unit-local:duplicate",
        symbol="MNQ",
        timeframe=Timeframe.M1,
        candles=(duplicate, duplicate),
    )
    stream = LocalHistoricalBarStream.from_series(series)

    with pytest.raises(LocalHistoricalDataError) as exc:
        list(stream.iter_closed_bar_steps())

    assert str(exc.value).startswith("[data]")
    assert "duplicate" in str(exc.value)


def test_local_historical_closed_bar_steps_can_skip_exact_duplicate_when_explicit() -> None:
    duplicate = _candle(30)
    second = _candle(31)
    series = CandleSeries.model_construct(
        id=uuid4(),
        source_id="unit-local:duplicate-skip",
        symbol="MNQ",
        timeframe=Timeframe.M1,
        candles=(duplicate, duplicate, second),
    )
    stream = LocalHistoricalBarStream.from_series(series)

    steps = list(stream.iter_closed_bar_steps(duplicate_policy="skip"))

    assert [step.sequence for step in steps] == [0, 1]
    assert [step.candle.ts_utc.minute for step in steps] == [30, 31]


def test_local_historical_closed_bar_steps_reject_conflicting_duplicate_when_skipping() -> None:
    first = _candle(30)
    conflicting = first.model_copy(update={"close": Decimal("100.75")})
    series = CandleSeries.model_construct(
        id=uuid4(),
        source_id="unit-local:conflicting-duplicate",
        symbol="MNQ",
        timeframe=Timeframe.M1,
        candles=(first, conflicting),
    )
    stream = LocalHistoricalBarStream.from_series(series)

    with pytest.raises(LocalHistoricalDataError) as exc:
        list(stream.iter_closed_bar_steps(duplicate_policy="skip"))

    assert str(exc.value).startswith("[data]")
    assert "conflicting duplicate" in str(exc.value)


def test_local_historical_closed_bar_steps_reject_unknown_session_gap() -> None:
    stream = LocalHistoricalBarStream.from_series(_series((_candle(30), _candle(32))))

    with pytest.raises(LocalHistoricalDataError) as exc:
        list(stream.iter_closed_bar_steps())

    assert str(exc.value).startswith("[data]")
    assert "continuity gap" in str(exc.value)
    assert "session calendar" in str(exc.value)


def test_local_historical_closed_bar_steps_reject_as_of_before_bar_close() -> None:
    candle = _candle(30)
    stream = LocalHistoricalBarStream.from_series(
        _series((candle,)),
        as_of=candle.ts_utc,
    )

    with pytest.raises(LocalHistoricalDataError) as exc:
        list(stream.iter_closed_bar_steps())

    assert str(exc.value).startswith("[data]")
    assert "as_of" in str(exc.value)


def test_local_historical_bar_stream_rejects_duplicate_timestamps() -> None:
    duplicate = _candle(30)
    series = CandleSeries.model_construct(
        id=uuid4(),
        source_id="unit-local:duplicate",
        symbol="MNQ",
        timeframe=Timeframe.M1,
        candles=(duplicate, duplicate),
    )
    stream = LocalHistoricalBarStream.from_series(series)

    with pytest.raises(LocalHistoricalDataError) as exc:
        list(stream.iter_bars())

    assert str(exc.value).startswith("[data]")
    assert "duplicate" in str(exc.value)


def test_local_historical_bar_stream_rejects_watermark_before_latest_candle() -> None:
    series = _series((_candle(30), _candle(31)))

    with pytest.raises(LocalHistoricalDataError) as exc:
        LocalHistoricalBarStream.from_series(
            series,
            final_data_watermark=datetime(2026, 5, 1, 13, 30, tzinfo=UTC),
        )

    assert str(exc.value).startswith("[data]")
    assert "final_data_watermark" in str(exc.value)


def _series(candles: tuple[Candle, ...]) -> CandleSeries:
    return CandleSeries(
        source_id="unit-local:series",
        symbol="MNQ",
        timeframe=Timeframe.M1,
        candles=candles,
    )


def _candle(minute: int, *, is_closed: bool = True) -> Candle:
    ts = datetime(2026, 5, 1, 13, 30, tzinfo=UTC) + timedelta(minutes=minute - 30)
    return Candle(
        symbol="MNQ",
        timeframe=Timeframe.M1,
        ts_utc=ts,
        open=Decimal("100"),
        high=Decimal("101"),
        low=Decimal("99"),
        close=Decimal("100.5"),
        source="local_historical:unit-local:series",
        is_closed=is_closed,
    )
