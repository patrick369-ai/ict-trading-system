"""Tests for ``ict_trader.numerical.bridge`` — Decimal/float emit-time bridge."""

from __future__ import annotations

from decimal import Decimal

import pytest

from ict_trader.numerical import (
    candles_to_arrays,
    decimal_to_float,
    float_to_decimal,
)
from ict_trader.numerical.arrays import _decimal_to_float64

from ._fixtures import make_bar


def test_float_to_decimal_basic_quarter_tick() -> None:
    assert float_to_decimal(15014.249, Decimal("0.25")) == Decimal("15014.25")
    assert float_to_decimal(15014.376, Decimal("0.25")) == Decimal("15014.50")
    assert float_to_decimal(15014.499, Decimal("0.25")) == Decimal("15014.50")


def test_float_to_decimal_round_half_even_at_midpoint() -> None:
    """Midpoint rounding follows ROUND_HALF_EVEN (banker's rounding).

    15014.125 / 0.25 = 60056.5 → rounds to 60056 (even) → 15014.00
    15014.375 / 0.25 = 60057.5 → rounds to 60058 (even) → 15014.50
    """
    assert float_to_decimal(15014.125, Decimal("0.25")) == Decimal("15014.00")
    assert float_to_decimal(15014.375, Decimal("0.25")) == Decimal("15014.50")


def test_float_to_decimal_invalid_tick_size() -> None:
    with pytest.raises(ValueError, match="> 0"):
        float_to_decimal(1.0, Decimal("0"))
    with pytest.raises(ValueError, match="> 0"):
        float_to_decimal(1.0, Decimal("-0.25"))


def test_float_to_decimal_rejects_nan_inf() -> None:
    with pytest.raises(ValueError, match="finite"):
        float_to_decimal(float("nan"), Decimal("0.25"))
    with pytest.raises(ValueError, match="finite"):
        float_to_decimal(float("inf"), Decimal("0.25"))
    with pytest.raises(ValueError, match="finite"):
        float_to_decimal(float("-inf"), Decimal("0.25"))


def test_decimal_to_float_8dp_quantize() -> None:
    assert decimal_to_float(Decimal("15014.25")) == 15014.25
    assert decimal_to_float(Decimal("0.00005")) == 0.00005


# ---------------------------------------------------------------------------
# Round-trip property: candles_to_arrays → float_to_decimal == original price
# ---------------------------------------------------------------------------


def test_round_trip_decimal_via_float64_lossless_at_nq_tick() -> None:
    """Decimal → float64 (8 dp quantize) → Decimal (tick quantize) is lossless
    for NQ tick precision (0.25)."""
    prices = ["15014.25", "15014.50", "15014.75", "15015.00", "15013.75"]
    tick = Decimal("0.25")
    for p in prices:
        f = _decimal_to_float64(Decimal(p))
        back = float_to_decimal(f, tick)
        assert back == Decimal(p), (p, f, back)


def test_round_trip_via_candles_to_arrays_lossless() -> None:
    """``candles_to_arrays`` → ``float_to_decimal`` round-trips Candle prices."""
    bars = [
        make_bar(0, "15014.25", "15015.00", "15013.75", "15014.50"),
        make_bar(1, "15014.50", "15015.50", "15014.25", "15015.25"),
        make_bar(2, "15015.25", "15016.00", "15014.75", "15015.75"),
    ]
    out = candles_to_arrays(bars)
    tick = Decimal("0.25")
    for i, bar in enumerate(bars):
        assert float_to_decimal(float(out["open"][i]), tick) == bar.open
        assert float_to_decimal(float(out["high"][i]), tick) == bar.high
        assert float_to_decimal(float(out["low"][i]), tick) == bar.low
        assert float_to_decimal(float(out["close"][i]), tick) == bar.close


def test_round_trip_at_six_e_tick_lossless() -> None:
    """6E (Euro futures) has the smallest CME tick (0.00005) — verify 8 dp lock
    holds even at this granularity."""
    prices = ["1.07500", "1.07505", "1.07510", "1.08000"]
    tick = Decimal("0.00005")
    for p in prices:
        f = _decimal_to_float64(Decimal(p))
        back = float_to_decimal(f, tick)
        assert back == Decimal(p), (p, f, back)
