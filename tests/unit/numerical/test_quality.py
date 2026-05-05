"""Tests for ``ict_trader.numerical.quality`` — displacement_flag + quantize_to_ticks."""

from __future__ import annotations

import numpy as np
import pytest

from ict_trader.numerical import displacement_flag, quantize_to_ticks

# ---------------------------------------------------------------------------
# displacement_flag
# ---------------------------------------------------------------------------


def test_displacement_flag_basic_threshold() -> None:
    highs = np.array([12.0, 11.0, 14.0])
    lows = np.array([10.0, 10.5, 10.0])
    atr = np.array([1.0, 1.0, 2.0])
    out = displacement_flag(highs, lows, atr, multiplier=1.5)
    # spans: 2.0, 0.5, 4.0 ; thresholds: 1.5, 1.5, 3.0
    np.testing.assert_array_equal(out, np.array([True, False, True]))


def test_displacement_flag_nan_atr_returns_false() -> None:
    highs = np.array([12.0, 11.0, 14.0])
    lows = np.array([10.0, 10.5, 10.0])
    atr = np.array([np.nan, 1.0, np.nan])
    out = displacement_flag(highs, lows, atr, multiplier=1.5)
    assert out.dtype == np.bool_
    np.testing.assert_array_equal(out, np.array([False, False, False]))


def test_displacement_flag_boundary_equality_counts() -> None:
    """Streaming uses ``>=`` so equality counts as displacement."""
    highs = np.array([12.0])
    lows = np.array([10.0])
    atr = np.array([1.0])
    np.testing.assert_array_equal(
        displacement_flag(highs, lows, atr, multiplier=2.0),
        np.array([True]),
    )


def test_displacement_flag_zero_multiplier() -> None:
    highs = np.array([1.0])
    lows = np.array([1.0])  # span = 0
    atr = np.array([5.0])
    np.testing.assert_array_equal(
        displacement_flag(highs, lows, atr, multiplier=0.0),
        np.array([True]),  # 0 >= 0
    )


def test_displacement_flag_shape_mismatch() -> None:
    with pytest.raises(ValueError, match="shape mismatch"):
        displacement_flag(
            np.zeros(3), np.zeros(2), np.zeros(3), multiplier=1.0
        )


def test_displacement_flag_negative_multiplier() -> None:
    with pytest.raises(ValueError, match=">= 0"):
        displacement_flag(np.ones(2), np.ones(2), np.ones(2), multiplier=-0.5)


# ---------------------------------------------------------------------------
# quantize_to_ticks
# ---------------------------------------------------------------------------


def test_quantize_to_ticks_round_half_even() -> None:
    """Numpy ``np.round`` is banker's rounding — same as ROUND_HALF_EVEN."""
    out = quantize_to_ticks(
        np.array([15014.249, 15014.376, 15014.625]), tick_size=0.25
    )
    np.testing.assert_array_almost_equal(
        out,
        np.array([15014.25, 15014.50, 15014.50]),  # 15014.625/0.25=60058.5 → 60058 (even)
    )


def test_quantize_to_ticks_already_aligned_is_identity() -> None:
    arr = np.array([15014.25, 15014.50, 15014.75])
    out = quantize_to_ticks(arr, tick_size=0.25)
    np.testing.assert_array_almost_equal(out, arr)


def test_quantize_to_ticks_dtype_lock() -> None:
    out = quantize_to_ticks(np.array([1.234]), tick_size=0.25)
    assert out.dtype == np.float64


def test_quantize_to_ticks_invalid_tick_size() -> None:
    arr = np.array([1.0])
    with pytest.raises(ValueError, match="> 0"):
        quantize_to_ticks(arr, tick_size=0.0)
    with pytest.raises(ValueError, match="> 0"):
        quantize_to_ticks(arr, tick_size=-0.25)


def test_quantize_to_ticks_rejects_2d() -> None:
    with pytest.raises(ValueError, match="1-d"):
        quantize_to_ticks(np.zeros((2, 3)), tick_size=0.25)
