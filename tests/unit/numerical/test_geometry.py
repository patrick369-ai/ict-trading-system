"""Tests for ``ict_trader.numerical.geometry.crosses_anchor`` — vectorized
equivalent of ``pda_engine._geometry.crosses_candle_open``.
"""

from __future__ import annotations

from decimal import Decimal

import numpy as np
import pytest

from ict_trader.numerical import crosses_anchor
from ict_trader.pda_engine._geometry import crosses_candle_open
from ict_trader.pda_engine.models import FVGDirection

from ._fixtures import make_bar


def test_crosses_anchor_matches_streaming_bullish_strict() -> None:
    """Strict ``>`` — equality must NOT count (Decision #022 lock)."""
    closes = np.array([10.0, 9.0, 9.5])
    anchor = np.array([9.5, 9.5, 9.5])
    bull = np.array([True, True, True])
    np.testing.assert_array_equal(
        crosses_anchor(closes, anchor, bull),
        np.array([True, False, False]),
    )

    # Streaming reference parity
    for c, a in zip(closes, anchor, strict=True):
        bar = make_bar(0, "0", f"{c}", "0", f"{c}")
        assert crosses_candle_open(bar, Decimal(str(a)), FVGDirection.BULLISH) == (
            c > a
        )


def test_crosses_anchor_matches_streaming_bearish_strict() -> None:
    closes = np.array([10.0, 9.0, 9.5])
    anchor = np.array([9.5, 9.5, 9.5])
    bear = np.array([False, False, False])
    np.testing.assert_array_equal(
        crosses_anchor(closes, anchor, bear),
        np.array([False, True, False]),
    )


def test_crosses_anchor_mixed_directions() -> None:
    closes = np.array([10.0, 9.0, 9.5, 11.0])
    anchor = np.array([9.5, 9.5, 9.5, 10.5])
    bull = np.array([True, False, True, True])
    np.testing.assert_array_equal(
        crosses_anchor(closes, anchor, bull),
        np.array([True, True, False, True]),
    )


def test_crosses_anchor_dtype_and_shape() -> None:
    closes = np.array([1.0, 2.0])
    anchor = np.array([1.5, 1.5])
    bull = np.array([True, False])
    out = crosses_anchor(closes, anchor, bull)
    assert out.dtype == np.bool_
    assert out.shape == (2,)


def test_crosses_anchor_shape_mismatch() -> None:
    with pytest.raises(ValueError, match="shape mismatch"):
        crosses_anchor(np.zeros(3), np.zeros(2), np.zeros(3, dtype=bool))


def test_crosses_anchor_random_parity_with_streaming() -> None:
    rng = np.random.default_rng(7)
    n = 64
    closes = rng.uniform(99, 101, n)
    anchor = rng.uniform(99, 101, n)
    bull = rng.choice([True, False], n)

    np_out = crosses_anchor(closes, anchor, bull)

    expected = []
    for i in range(n):
        bar = make_bar(i, "0", "0", "0", f"{closes[i]:.6f}")
        d = FVGDirection.BULLISH if bull[i] else FVGDirection.BEARISH
        expected.append(crosses_candle_open(bar, Decimal(str(anchor[i])), d))
    np.testing.assert_array_equal(np_out, np.asarray(expected))
