"""Tests for ``ict_trader.numerical.arrays`` — candles_to_arrays boundary."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal

import numpy as np
import pytest

from ict_trader.data_pipeline.models import Candle, Timeframe
from ict_trader.numerical import (
    IS_CLOSED_DTYPE,
    PRICE_DTYPE,
    TS_NS_DTYPE,
    VOLUME_DTYPE,
    NumericalInputError,
    candles_to_arrays,
)

from ._fixtures import make_bar, make_flat_series

# ---------------------------------------------------------------------------
# Happy path / dtype lock
# ---------------------------------------------------------------------------


def test_candles_to_arrays_dtype_lock() -> None:
    bars = make_flat_series(5)
    out = candles_to_arrays(bars)
    assert out["open"].dtype == PRICE_DTYPE
    assert out["high"].dtype == PRICE_DTYPE
    assert out["low"].dtype == PRICE_DTYPE
    assert out["close"].dtype == PRICE_DTYPE
    assert out["volume"].dtype == VOLUME_DTYPE
    assert out["ts_utc_ns"].dtype == TS_NS_DTYPE
    assert out["is_closed"].dtype == IS_CLOSED_DTYPE
    for key in ("open", "high", "low", "close", "volume", "ts_utc_ns", "is_closed"):
        assert out[key].shape == (5,)
    assert out["symbol"] == "MNQ"
    assert out["timeframe"] == Timeframe.M1.value


def test_candles_to_arrays_round_trip_no_precision_loss() -> None:
    """Decimal → float64 → Decimal round-trips at NQ tick precision."""
    bars = [
        make_bar(0, "15014.25", "15015.00", "15013.75", "15014.50"),
        make_bar(1, "15014.50", "15015.50", "15014.25", "15015.25"),
        make_bar(2, "15015.25", "15016.00", "15014.75", "15015.75"),
    ]
    out = candles_to_arrays(bars)
    for i, bar in enumerate(bars):
        # Reconstruct via Decimal(str(...)) — NQ tick_size = 0.25 so this is
        # safely below the 8 dp lock.
        assert Decimal(str(out["open"][i])) == bar.open
        assert Decimal(str(out["high"][i])) == bar.high
        assert Decimal(str(out["low"][i])) == bar.low
        assert Decimal(str(out["close"][i])) == bar.close


def test_candles_to_arrays_ts_to_int64_ns() -> None:
    bars = make_flat_series(3)
    out = candles_to_arrays(bars)
    for i, bar in enumerate(bars):
        expected = int(bar.ts_utc.timestamp() * 1_000_000_000)
        assert out["ts_utc_ns"][i] == expected


def test_candles_to_arrays_is_closed_all_true() -> None:
    bars = make_flat_series(4)
    out = candles_to_arrays(bars)
    assert bool(np.all(out["is_closed"]))


# ---------------------------------------------------------------------------
# Boundary errors
# ---------------------------------------------------------------------------


def test_candles_to_arrays_empty_raises() -> None:
    with pytest.raises(NumericalInputError, match="at least 1 bar"):
        candles_to_arrays([])


def test_candles_to_arrays_mixed_symbol_raises() -> None:
    bars = [
        make_bar(0, "100", "101", "99", "100", symbol="A"),
        make_bar(1, "100", "101", "99", "100", symbol="B"),
    ]
    with pytest.raises(NumericalInputError, match="symbol"):
        candles_to_arrays(bars)


def test_candles_to_arrays_mixed_timeframe_raises() -> None:
    bars = [
        make_bar(0, "100", "101", "99", "100", tf=Timeframe.M1),
        make_bar(5, "100", "101", "99", "100", tf=Timeframe.M5),
    ]
    with pytest.raises(NumericalInputError, match="timeframe"):
        candles_to_arrays(bars)


def test_candles_to_arrays_tz_naive_raises() -> None:
    bars = [
        Candle(
            symbol="MNQ",
            timeframe=Timeframe.M1,
            ts_utc=datetime(2026, 4, 25, 13, 0),  # naive
            open=Decimal("100"),
            high=Decimal("101"),
            low=Decimal("99"),
            close=Decimal("100"),
            volume=Decimal("10"),
        ),
    ]
    with pytest.raises(NumericalInputError, match="tz-aware UTC"):
        candles_to_arrays(bars)


def test_candles_to_arrays_non_utc_tz_raises() -> None:
    eastern = timezone(timedelta(hours=-5))
    bars = [
        Candle(
            symbol="MNQ",
            timeframe=Timeframe.M1,
            ts_utc=datetime(2026, 4, 25, 13, 0, tzinfo=eastern),
            open=Decimal("100"),
            high=Decimal("101"),
            low=Decimal("99"),
            close=Decimal("100"),
            volume=Decimal("10"),
        ),
    ]
    with pytest.raises(NumericalInputError, match="tz-aware UTC"):
        candles_to_arrays(bars)


def test_candles_to_arrays_duplicate_ts_raises() -> None:
    bar = make_bar(0, "100", "101", "99", "100")
    with pytest.raises(NumericalInputError, match="duplicate"):
        candles_to_arrays([bar, bar])


def test_candles_to_arrays_non_mono_ts_raises() -> None:
    a = make_bar(5, "100", "101", "99", "100")
    b = make_bar(0, "100", "101", "99", "100")
    with pytest.raises(NumericalInputError, match="< previous bar"):
        candles_to_arrays([a, b])


def test_candles_to_arrays_unclosed_raises() -> None:
    bar = Candle(
        symbol="MNQ",
        timeframe=Timeframe.M1,
        ts_utc=datetime(2026, 4, 25, 13, 0, tzinfo=UTC),
        open=Decimal("100"),
        high=Decimal("101"),
        low=Decimal("99"),
        close=Decimal("100"),
        volume=Decimal("10"),
        is_closed=False,
    )
    with pytest.raises(NumericalInputError, match="is_closed=False"):
        candles_to_arrays([bar])


# ---------------------------------------------------------------------------
# tick_size key reservation (per spec §3.1)
# ---------------------------------------------------------------------------


def test_candles_to_arrays_reserves_tick_size_keys() -> None:
    """``Candle`` has no tick_size; helper reserves the keys with None."""
    out = candles_to_arrays(make_flat_series(2))
    assert "tick_size" in out
    assert "tick_size_dec" in out
    assert out["tick_size"] is None
    assert out["tick_size_dec"] is None
