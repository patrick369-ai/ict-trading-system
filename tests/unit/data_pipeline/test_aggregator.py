"""Unit tests for the multi-timeframe aggregator."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from ict_trader.data_pipeline import (
    AggregationError,
    Candle,
    Timeframe,
    aggregate_batch,
    bucket_start,
    update_realtime,
)


def _m1(ts: datetime, o: str, h: str, low: str, c: str, v: str = "10") -> Candle:
    return Candle(
        symbol="MNQ",
        timeframe=Timeframe.M1,
        ts_utc=ts,
        open=Decimal(o),
        high=Decimal(h),
        low=Decimal(low),
        close=Decimal(c),
        volume=Decimal(v),
    )


def test_bucket_start_5m_floors_correctly() -> None:
    assert bucket_start(datetime(2026, 4, 24, 13, 7, 30, tzinfo=UTC), Timeframe.M5) == datetime(
        2026, 4, 24, 13, 5, 0, tzinfo=UTC
    )
    assert bucket_start(datetime(2026, 4, 24, 13, 0, 0, tzinfo=UTC), Timeframe.M5) == datetime(
        2026, 4, 24, 13, 0, 0, tzinfo=UTC
    )
    assert bucket_start(datetime(2026, 4, 24, 13, 59, 59, tzinfo=UTC), Timeframe.H1) == datetime(
        2026, 4, 24, 13, 0, 0, tzinfo=UTC
    )


def test_aggregate_batch_m1_to_m5_golden() -> None:
    """Standard 5 bars → one closed 5m bar with OHLC compression."""
    t0 = datetime(2026, 4, 24, 13, 0, tzinfo=UTC)
    bars = [
        _m1(t0 + timedelta(minutes=0), "100", "101", "99", "100.5", "10"),
        _m1(t0 + timedelta(minutes=1), "100.5", "102", "100", "101", "12"),
        _m1(t0 + timedelta(minutes=2), "101", "103", "100.5", "102.5", "8"),
        _m1(t0 + timedelta(minutes=3), "102.5", "102.5", "100", "100.5", "15"),
        _m1(t0 + timedelta(minutes=4), "100.5", "101", "99.5", "100", "5"),
    ]
    # Evaluate "now" as well past the bucket close to force is_closed=True.
    result = aggregate_batch(bars, Timeframe.M5, now_utc=t0 + timedelta(hours=1))
    assert len(result) == 1
    agg = result[0]
    assert agg.ts_utc == t0
    assert agg.open == Decimal("100")
    assert agg.high == Decimal("103")  # max
    assert agg.low == Decimal("99")  # min
    assert agg.close == Decimal("100")  # last close
    assert agg.volume == Decimal("50")  # sum
    assert agg.timeframe == Timeframe.M5
    assert agg.is_closed is True


def test_aggregate_batch_partial_bucket_is_unclosed() -> None:
    """Only 2 of 5 bars in the last bucket → bar is_closed=False if now is still inside."""
    t0 = datetime(2026, 4, 24, 13, 5, tzinfo=UTC)
    bars = [
        _m1(t0 + timedelta(minutes=0), "100", "101", "99", "100.5"),
        _m1(t0 + timedelta(minutes=1), "100.5", "102", "100", "101"),
    ]
    now = t0 + timedelta(minutes=2, seconds=30)  # inside the 5m window
    result = aggregate_batch(bars, Timeframe.M5, now_utc=now)
    assert len(result) == 1
    assert result[0].is_closed is False


def test_aggregate_batch_rejects_mixed_symbols() -> None:
    t0 = datetime(2026, 4, 24, 13, 0, tzinfo=UTC)
    bars = [_m1(t0, "1", "1", "1", "1")]
    other = Candle(
        symbol="ES",
        timeframe=Timeframe.M1,
        ts_utc=t0 + timedelta(minutes=1),
        open=Decimal("1"),
        high=Decimal("1"),
        low=Decimal("1"),
        close=Decimal("1"),
    )
    with pytest.raises(AggregationError, match="mixed symbols"):
        aggregate_batch([*bars, other], Timeframe.M5)


def test_update_realtime_new_bucket_opens_fresh_htf_bar() -> None:
    """An M1 bar whose bucket is later than the current HTF bar opens a new HTF."""
    t0 = datetime(2026, 4, 24, 13, 0, tzinfo=UTC)
    # Existing HTF bar at bucket [13:00, 13:05)
    existing = Candle(
        symbol="MNQ",
        timeframe=Timeframe.M5,
        ts_utc=t0,
        open=Decimal("100"),
        high=Decimal("101"),
        low=Decimal("99"),
        close=Decimal("100.5"),
        volume=Decimal("50"),
    )
    # New M1 at 13:05 belongs to the NEXT 5m bucket
    new = _m1(t0 + timedelta(minutes=5), "100.5", "101.5", "100", "101", "10")
    updated = update_realtime(
        existing, new, Timeframe.M5, now_utc=t0 + timedelta(minutes=5, seconds=30)
    )
    assert updated.ts_utc == t0 + timedelta(minutes=5)  # new bucket
    assert updated.open == Decimal("100.5")
    assert updated.high == Decimal("101.5")
    assert updated.low == Decimal("100")
    assert updated.close == Decimal("101")
    assert updated.volume == Decimal("10")
    assert updated.is_closed is False  # bucket still open


def test_update_realtime_same_bucket_merges_ohlcv() -> None:
    """An M1 bar inside the current HTF bucket updates high/low/close/volume."""
    t0 = datetime(2026, 4, 24, 13, 0, tzinfo=UTC)
    existing = Candle(
        symbol="MNQ",
        timeframe=Timeframe.M5,
        ts_utc=t0,
        open=Decimal("100"),
        high=Decimal("101"),
        low=Decimal("99"),
        close=Decimal("100.5"),
        volume=Decimal("20"),
    )
    # New M1 at 13:02 — still in [13:00, 13:05) bucket. Pushes new high 103 and
    # ends at 102.
    new = _m1(t0 + timedelta(minutes=2), "100.5", "103", "100", "102", "15")
    updated = update_realtime(
        existing, new, Timeframe.M5, now_utc=t0 + timedelta(minutes=2, seconds=30)
    )
    assert updated.ts_utc == t0
    assert updated.open == Decimal("100")  # unchanged
    assert updated.high == Decimal("103")  # raised
    assert updated.low == Decimal("99")  # unchanged (99 < 100)
    assert updated.close == Decimal("102")  # last close
    assert updated.volume == Decimal("35")  # 20 + 15
