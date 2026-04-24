"""Unit tests for data_pipeline primitives (mock-light per Patrick constraint)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from ict_trader.data_pipeline import Candle, ParquetStore, Timeframe


def _candle(ts: datetime, close: str = "19850.25") -> Candle:
    return Candle(
        symbol="MNQ",
        timeframe=Timeframe.M1,
        ts_utc=ts,
        open=Decimal("19850.00"),
        high=Decimal("19851.00"),
        low=Decimal("19849.50"),
        close=Decimal(close),
        volume=Decimal("125"),
    )


def test_timeframe_seconds_matches_spec() -> None:
    """Aggregator relies on these exact values — guard against accidental edits."""
    assert Timeframe.M1.seconds() == 60
    assert Timeframe.M5.seconds() == 300
    assert Timeframe.M15.seconds() == 900
    assert Timeframe.H1.seconds() == 3600
    assert Timeframe.H4.seconds() == 14400
    assert Timeframe.D1.seconds() == 86400


def test_parquet_write_is_idempotent(tmp_path: Path) -> None:
    """Re-writing the same bars must not duplicate rows; a newer value for an
    existing ts_utc overwrites (realtime 'last bar updated' semantics)."""
    store = ParquetStore(tmp_path)
    t0 = datetime(2026, 4, 24, 13, 0, tzinfo=UTC)
    first_batch = [_candle(t0 + timedelta(minutes=i)) for i in range(5)]
    assert store.write_bars(first_batch) == 5

    # Re-write the same 5 bars — count increments (write happened) but row
    # count on disk stays 5 (dedupe by ts_utc).
    store.write_bars(first_batch)
    df = store.read_range("MNQ", Timeframe.M1, t0, t0 + timedelta(minutes=10))
    assert df.height == 5

    # Re-write one bar with a different close; the newer value must win.
    updated = [_candle(t0 + timedelta(minutes=2), close="19999.99")]
    store.write_bars(updated)
    df = store.read_range("MNQ", Timeframe.M1, t0, t0 + timedelta(minutes=10))
    assert df.height == 5
    row = df.filter(df["ts_utc"] == t0 + timedelta(minutes=2))
    assert row["close"].item() == 19999.99
