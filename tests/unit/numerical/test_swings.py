"""Tests for ``ict_trader.numerical.swings.find_swing_points`` — equivalence to
``pda_engine._swings.detect_swings``.
"""

from __future__ import annotations

from decimal import Decimal

import numpy as np
import pytest

from ict_trader.data_pipeline.models import Candle
from ict_trader.numerical import find_swing_points
from ict_trader.pda_engine._swings import detect_swings

from ._fixtures import make_bar


def _bars_from_hl(highs: list[float], lows: list[float]) -> list[Candle]:
    """Build minimal Candle list for streaming detect_swings."""
    return [
        make_bar(i, "100", f"{h:.2f}", f"{lo:.2f}", "100")
        for i, (h, lo) in enumerate(zip(highs, lows, strict=True))
    ]


def test_find_swing_points_matches_streaming_simple_zigzag() -> None:
    """Hand-crafted bull/bear zigzag — both impls must agree on swing idx."""
    highs = [1.0, 2.0, 5.0, 3.0, 4.0, 1.0, 2.0, 3.0, 6.0, 4.0]
    lows = [0.5, 1.5, 4.5, 2.5, 3.5, 0.5, 1.5, 2.5, 5.5, 3.5]
    length = 2

    bars = _bars_from_hl(highs, lows)
    sw_high_streaming, sw_low_streaming = detect_swings(bars, length)
    streaming_high_idx = [s.idx for s in sw_high_streaming]
    streaming_low_idx = [s.idx for s in sw_low_streaming]

    sh, sl = find_swing_points(
        np.asarray(highs, dtype=np.float64),
        np.asarray(lows, dtype=np.float64),
        length,
    )
    assert sh.tolist() == streaming_high_idx
    assert sl.tolist() == streaming_low_idx


def test_find_swing_points_random_series_matches_streaming() -> None:
    rng = np.random.default_rng(42)
    n = 80
    base = np.cumsum(rng.normal(0, 1, n)) + 100.0
    highs = base + rng.uniform(0, 1, n)
    lows = base - rng.uniform(0, 1, n)
    length = 5

    sh, sl = find_swing_points(highs, lows, length)

    bars = [
        make_bar(
            i, "100", f"{highs[i]:.4f}", f"{lows[i]:.4f}", "100"
        )
        for i in range(n)
    ]
    sw_high, sw_low = detect_swings(bars, length)
    expected_high = [s.idx for s in sw_high]
    expected_low = [s.idx for s in sw_low]

    assert sh.tolist() == expected_high
    assert sl.tolist() == expected_low

    # Verify Decimal price matches float at the swing idx (sanity)
    for s in sw_high:
        assert s.price == Decimal(f"{highs[s.idx]:.4f}")


def test_find_swing_points_empty_when_too_short() -> None:
    sh, sl = find_swing_points(np.zeros(2), np.zeros(2), length=3)
    assert sh.shape == (0,)
    assert sl.shape == (0,)
    assert sh.dtype == np.int64
    assert sl.dtype == np.int64


def test_find_swing_points_dtype_lock() -> None:
    highs = np.array([1.0, 5.0, 2.0, 1.0, 3.0, 1.0, 1.0], dtype=np.float64)
    lows = np.array([0.5, 4.5, 1.5, 0.5, 2.5, 0.5, 0.5], dtype=np.float64)
    sh, sl = find_swing_points(highs, lows, length=2)
    assert sh.dtype == np.int64
    assert sl.dtype == np.int64


def test_find_swing_points_invalid_length() -> None:
    with pytest.raises(ValueError, match=">= 1"):
        find_swing_points(np.zeros(5), np.zeros(5), length=0)


def test_find_swing_points_shape_mismatch() -> None:
    with pytest.raises(ValueError, match="shape mismatch"):
        find_swing_points(np.zeros(5), np.zeros(4), length=1)


def test_find_swing_points_flat_series_no_swings() -> None:
    n = 10
    highs = np.full(n, 1.0)
    lows = np.full(n, 0.5)
    sh, sl = find_swing_points(highs, lows, length=2)
    assert sh.shape == (0,)
    assert sl.shape == (0,)
