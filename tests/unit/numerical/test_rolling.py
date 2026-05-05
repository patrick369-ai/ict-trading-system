"""Tests for ``ict_trader.numerical.rolling`` — rolling primitives."""

from __future__ import annotations

from decimal import Decimal

import numpy as np
import pytest

from ict_trader.numerical import compute_atr, rolling_max, rolling_min

from ._fixtures import make_bar

# ---------------------------------------------------------------------------
# rolling_max / rolling_min
# ---------------------------------------------------------------------------


def _python_rolling_max(arr: list[float], period: int) -> list[float]:
    out = [float("nan")] * len(arr)
    for i in range(period - 1, len(arr)):
        out[i] = max(arr[i - period + 1 : i + 1])
    return out


def _python_rolling_min(arr: list[float], period: int) -> list[float]:
    out = [float("nan")] * len(arr)
    for i in range(period - 1, len(arr)):
        out[i] = min(arr[i - period + 1 : i + 1])
    return out


def test_rolling_max_matches_python_loop() -> None:
    rng = np.random.default_rng(0)
    arr = rng.uniform(100, 200, size=50)
    period = 7
    np_out = rolling_max(arr, period)
    py_out = _python_rolling_max(list(arr), period)
    np.testing.assert_array_equal(
        np_out[period - 1 :], np.asarray(py_out[period - 1 :])
    )
    assert np.all(np.isnan(np_out[: period - 1]))


def test_rolling_max_dtype_and_shape() -> None:
    arr = np.arange(10, dtype=np.float64)
    out = rolling_max(arr, 3)
    assert out.dtype == np.float64
    assert out.shape == arr.shape


def test_rolling_max_period_one_is_identity() -> None:
    arr = np.array([1.0, 3.0, 2.0, 5.0])
    np.testing.assert_array_equal(rolling_max(arr, 1), arr)


def test_rolling_max_warmup_is_nan() -> None:
    out = rolling_max(np.array([1.0, 2.0, 3.0, 4.0, 5.0]), 3)
    assert np.isnan(out[0]) and np.isnan(out[1])
    assert out[2] == 3.0
    assert out[3] == 4.0
    assert out[4] == 5.0


def test_rolling_max_input_shorter_than_period_returns_all_nan() -> None:
    out = rolling_max(np.array([1.0, 2.0]), 5)
    assert np.all(np.isnan(out))


def test_rolling_min_matches_python_loop() -> None:
    rng = np.random.default_rng(1)
    arr = rng.uniform(100, 200, size=30)
    period = 4
    np_out = rolling_min(arr, period)
    py_out = _python_rolling_min(list(arr), period)
    np.testing.assert_array_equal(
        np_out[period - 1 :], np.asarray(py_out[period - 1 :])
    )


def test_rolling_min_warmup_is_nan() -> None:
    out = rolling_min(np.array([5.0, 4.0, 3.0, 2.0, 1.0]), 2)
    assert np.isnan(out[0])
    assert out[1] == 4.0
    assert out[4] == 1.0


def test_rolling_max_invalid_period() -> None:
    with pytest.raises(ValueError, match=">= 1"):
        rolling_max(np.array([1.0]), 0)


def test_rolling_max_rejects_2d() -> None:
    with pytest.raises(ValueError, match="1-d"):
        rolling_max(np.zeros((2, 3)), 2)


# ---------------------------------------------------------------------------
# compute_atr — equivalence to streaming ``pda_engine.fvg._compute_atr``
# ---------------------------------------------------------------------------


def _streaming_atr(
    highs: list[Decimal], lows: list[Decimal], closes: list[Decimal], period: int
) -> list[float]:
    """Re-implementation of streaming ``_compute_atr`` for parity check."""
    n = len(highs)
    if n < period + 1:
        return [float("nan")] * n
    trs: list[Decimal] = []
    prev_close: Decimal | None = None
    for i in range(n):
        if prev_close is None:
            tr = highs[i] - lows[i]
        else:
            tr = max(
                highs[i] - lows[i],
                abs(highs[i] - prev_close),
                abs(lows[i] - prev_close),
            )
        trs.append(tr)
        prev_close = closes[i]
    out = [float("nan")] * n
    for i in range(period - 1, n):
        s = sum(trs[i - period + 1 : i + 1], Decimal(0))
        out[i] = float(s / Decimal(period))
    return out


def test_compute_atr_matches_streaming_decimal_loop() -> None:
    """ATR equivalence on a hand-built drift series — strict ==.

    The fixture is integer-valued so Decimal vs float64 paths give bit-for-bit
    equal results (no fractional accumulation drift).
    """
    highs_dec = [Decimal(p) for p in ["10", "11", "13", "12", "15", "14", "16"]]
    lows_dec = [Decimal(p) for p in ["9", "10", "11", "10", "12", "12", "14"]]
    closes_dec = [Decimal(p) for p in ["9.5", "10.5", "12.5", "11.0", "14.0", "13.5", "15.0"]]
    period = 3
    expected = _streaming_atr(highs_dec, lows_dec, closes_dec, period)

    highs = np.asarray([float(x) for x in highs_dec], dtype=np.float64)
    lows = np.asarray([float(x) for x in lows_dec], dtype=np.float64)
    closes = np.asarray([float(x) for x in closes_dec], dtype=np.float64)
    out = compute_atr(highs, lows, closes, period)

    # Warm-up positions must be NaN on both sides.
    for i in range(period - 1):
        assert np.isnan(out[i])
        assert expected[i] != expected[i]  # NaN
    for i in range(period - 1, len(highs)):
        assert out[i] == expected[i], (i, out[i], expected[i])


def test_compute_atr_warmup_all_nan_when_short() -> None:
    period = 14
    n = period  # one short of the streaming threshold (period + 1)
    arr = np.ones(n, dtype=np.float64)
    out = compute_atr(arr, arr - 0.5, arr, period)
    assert np.all(np.isnan(out))


def test_compute_atr_dtype_and_shape() -> None:
    highs = np.array([1.0, 2.0, 3.0, 4.0, 5.0], dtype=np.float64)
    out = compute_atr(highs, highs - 0.5, highs, 2)
    assert out.dtype == np.float64
    assert out.shape == highs.shape


def test_compute_atr_shape_mismatch_raises() -> None:
    a = np.array([1.0, 2.0])
    b = np.array([1.0, 2.0, 3.0])
    with pytest.raises(ValueError, match="shape mismatch"):
        compute_atr(a, b, a, 2)


def test_compute_atr_invalid_period() -> None:
    with pytest.raises(ValueError, match=">= 1"):
        compute_atr(np.ones(5), np.ones(5), np.ones(5), 0)


# ---------------------------------------------------------------------------
# Smoke: ``rolling_max`` aligned with a real Candle slice
# ---------------------------------------------------------------------------


def test_rolling_helpers_align_with_candle_arrays() -> None:
    bars = [make_bar(i, "100", str(100 + i), "99", "100") for i in range(5)]
    highs = np.asarray([float(b.high) for b in bars], dtype=np.float64)
    out = rolling_max(highs, 3)
    np.testing.assert_array_equal(
        out, np.asarray([np.nan, np.nan, 102.0, 103.0, 104.0])
    )
