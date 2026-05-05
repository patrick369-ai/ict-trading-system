"""Rolling-window helpers — vectorized equivalents of streaming primitives.

Spec: ``docs/m2/pda_vectorization_contract.md`` §3.2.

All helpers are pure numpy; no pandas, no allocations beyond the result
arrays. ``rolling_max`` / ``rolling_min`` mirror Pine ``ta.highest`` /
``ta.lowest`` (right-aligned, NaN for the warm-up). ``compute_atr``
mirrors ``pda_engine.fvg._compute_atr`` byte-for-byte (Wilder-style first
TR + simple rolling mean) so streaming and batch ATR are bit-identical
when the input bars round-trip through ``candles_to_arrays``.
"""

from __future__ import annotations

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view


def _validate_period(arr: np.ndarray, period: int, *, name: str) -> None:
    if period < 1:
        raise ValueError(f"{name} period must be >= 1, got {period}")
    if arr.ndim != 1:
        raise ValueError(f"{name} expects 1-d array, got shape {arr.shape}")


def rolling_max(arr: np.ndarray, period: int) -> np.ndarray:
    """Right-aligned rolling max — Pine ``ta.highest(len)`` equivalent.

    Args:
        arr: ``float64`` 1-d array (shape ``(N,)``).
        period: window length (>= 1). ``period=1`` returns ``arr`` copy.

    Returns:
        ``float64`` 1-d array (shape ``(N,)``). The first ``period - 1``
        positions are ``NaN`` (warm-up); positions ``[period-1, N)`` hold
        ``max(arr[i - period + 1 : i + 1])``.

    Raises:
        ValueError: ``period < 1`` or non-1-d input.

    Example:
        >>> import numpy as np
        >>> rolling_max(np.array([1.0, 3.0, 2.0, 5.0]), 2).tolist()
        [nan, 3.0, 3.0, 5.0]
    """
    _validate_period(arr, period, name="rolling_max")
    n = arr.shape[0]
    out = np.full(n, np.nan, dtype=np.float64)
    if n < period:
        return out
    windows = sliding_window_view(arr, window_shape=period)
    out[period - 1 :] = windows.max(axis=1)
    return out


def rolling_min(arr: np.ndarray, period: int) -> np.ndarray:
    """Right-aligned rolling min — Pine ``ta.lowest(len)`` equivalent.

    Args:
        arr: ``float64`` 1-d array.
        period: window length (>= 1).

    Returns:
        ``float64`` 1-d array; first ``period - 1`` positions are ``NaN``;
        rest hold ``min(arr[i - period + 1 : i + 1])``.

    Example:
        >>> import numpy as np
        >>> rolling_min(np.array([4.0, 1.0, 3.0, 2.0]), 2).tolist()
        [nan, 1.0, 1.0, 2.0]
    """
    _validate_period(arr, period, name="rolling_min")
    n = arr.shape[0]
    out = np.full(n, np.nan, dtype=np.float64)
    if n < period:
        return out
    windows = sliding_window_view(arr, window_shape=period)
    out[period - 1 :] = windows.min(axis=1)
    return out


def compute_atr(
    highs: np.ndarray,
    lows: np.ndarray,
    closes: np.ndarray,
    period: int,
) -> np.ndarray:
    """Simple ATR (True Range rolling mean) — streaming-equivalent vectorized.

    Mirrors ``pda_engine.fvg._compute_atr`` exactly:
    - First bar TR = ``high - low`` (no prior close).
    - Subsequent bar TR = ``max(high - low, |high - prev_close|, |low - prev_close|)``.
    - ATR[i] = mean of TR[i - period + 1 : i + 1] for i in ``[period - 1, N)``.
    - When ``len(bars) < period + 1`` the streaming impl short-circuits
      to all-NaN; we replicate that quirk so equivalence holds.

    Args:
        highs: ``float64`` 1-d array.
        lows: ``float64`` 1-d array (same length as highs).
        closes: ``float64`` 1-d array (same length as highs).
        period: rolling-mean window length (>= 1).

    Returns:
        ``float64`` 1-d array of ATR values; positions ``[0, period - 2]``
        are ``NaN``; if input length ``< period + 1`` the full array is
        ``NaN`` (matches streaming early-return).

    Example:
        >>> import numpy as np
        >>> highs  = np.array([10.0, 11.0, 12.0, 13.0])
        >>> lows   = np.array([ 9.0, 10.0, 11.0, 12.0])
        >>> closes = np.array([ 9.5, 10.5, 11.5, 12.5])
        >>> compute_atr(highs, lows, closes, 2).tolist()
        [nan, 1.25, 1.5, 1.5]
    """
    if highs.shape != lows.shape or highs.shape != closes.shape:
        raise ValueError(
            f"compute_atr shape mismatch: highs={highs.shape} "
            f"lows={lows.shape} closes={closes.shape}"
        )
    _validate_period(highs, period, name="compute_atr")

    n = highs.shape[0]
    out = np.full(n, np.nan, dtype=np.float64)
    if n < period + 1:
        return out

    tr = np.empty(n, dtype=np.float64)
    tr[0] = highs[0] - lows[0]
    if n > 1:
        prev_close = closes[:-1]
        tr1 = highs[1:] - lows[1:]
        tr2 = np.abs(highs[1:] - prev_close)
        tr3 = np.abs(lows[1:] - prev_close)
        tr[1:] = np.maximum(np.maximum(tr1, tr2), tr3)

    windows = sliding_window_view(tr, window_shape=period)
    out[period - 1 :] = windows.mean(axis=1)
    return out
