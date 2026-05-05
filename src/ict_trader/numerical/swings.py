"""Vectorized Pine ``swings(length)`` — equivalent of ``_swings.detect_swings``.

Spec: ``docs/m2/pda_vectorization_contract.md`` §3.2 + §4.4 / §4.7.

Returns ``(swing_high_indices, swing_low_indices)`` as int64 numpy arrays
ordered ascending. Callers index into ``highs`` / ``lows`` to get prices.
This mirrors the streaming implementation in
``pda_engine/_swings.py:detect_swings`` — the algorithm is the LuxAlgo
``swings(length)`` translation under CC BY-NC-SA 4.0; this module only
re-expresses the same state machine in array form, no business change.

Pine source: https://www.tradingview.com/v/ib4uqBJx/ (LuxAlgo, Pine Wizard)
License: CC BY-NC-SA 4.0
"""

from __future__ import annotations

import numpy as np

from .rolling import rolling_max, rolling_min


def find_swing_points(
    highs: np.ndarray,
    lows: np.ndarray,
    length: int,
) -> tuple[np.ndarray, np.ndarray]:
    """Vectorized Pine ``swings(length)`` — returns (swing_high_idx, swing_low_idx).

    Mirrors ``pda_engine._swings.detect_swings`` exactly. Uses rolling
    extremes on the leading-``length`` window then walks the OS state
    transitions in a single pass; the OS transitions are inherently
    sequential so there is no full-vectorization. Allocation and
    comparisons run in numpy primitives.

    Algorithm (Pine):
        upper = ta.highest(length)            # rolling max, right-aligned
        lower = ta.lowest(length)             # rolling min, right-aligned
        if past_high[length] > upper:  os = 0  # swing high candidate
        elif past_low[length] < lower: os = 1  # swing low candidate
        on transition os 0 -> non-0: emit swing high at idx (k - length)
        on transition os 1 -> non-1: emit swing low  at idx (k - length)

    Args:
        highs: ``float64`` 1-d array (shape ``(N,)``).
        lows: ``float64`` 1-d array (shape ``(N,)``).
        length: pivot half-window (>= 1). Streaming default: 10 (OB),
            3 (LiquidityPool), per detector config.

    Returns:
        ``(swing_high_idx, swing_low_idx)`` — both ``int64`` 1-d numpy
        arrays, sorted ascending. Empty arrays when input is too short.

    Raises:
        ValueError: ``length < 1`` or shape mismatch.

    Example:
        >>> import numpy as np
        >>> highs = np.array([1.0, 5.0, 2.0, 1.0, 3.0, 1.0, 1.0])
        >>> lows  = np.array([0.5, 4.5, 1.5, 0.5, 2.5, 0.5, 0.5])
        >>> sh, sl = find_swing_points(highs, lows, length=2)
        >>> sh.tolist(), sl.tolist()
        ([1], [3])
    """
    if length < 1:
        raise ValueError(f"find_swing_points length must be >= 1, got {length}")
    if highs.shape != lows.shape:
        raise ValueError(
            f"find_swing_points shape mismatch: highs={highs.shape} lows={lows.shape}"
        )

    n = highs.shape[0]
    if n < 2 * length + 1:
        return (
            np.empty(0, dtype=np.int64),
            np.empty(0, dtype=np.int64),
        )

    upper = rolling_max(highs, length)
    lower = rolling_min(lows, length)

    swing_highs: list[int] = []
    swing_lows: list[int] = []

    os = 0
    prev_os = 0
    for k in range(length, n):
        past_idx = k - length
        if past_idx >= 0:
            past_high = highs[past_idx]
            past_low = lows[past_idx]
            ref_upper = upper[k]
            ref_lower = lower[k]
            if past_high > ref_upper:
                os = 0
            elif past_low < ref_lower:
                os = 1

        if os == 0 and prev_os != 0 and past_idx >= 0:
            swing_highs.append(past_idx)
        if os == 1 and prev_os != 1 and past_idx >= 0:
            swing_lows.append(past_idx)
        prev_os = os

    return (
        np.asarray(swing_highs, dtype=np.int64),
        np.asarray(swing_lows, dtype=np.int64),
    )
