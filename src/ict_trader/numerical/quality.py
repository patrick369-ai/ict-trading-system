"""Quality / displacement / tick helpers.

Spec: ``docs/m2/pda_vectorization_contract.md`` §3.2.

- ``displacement_flag``: vectorized equivalent of
  ``pda_engine.fvg._displacement_flag`` — ``(high - low) >= atr * multiplier``
  applied to each bar. Where ``atr`` is ``NaN`` (warm-up) the output is
  ``False`` per spec contract; downstream batch backends responsible for
  re-projecting to nullable ``BooleanDtype`` (``pd.NA`` for NaN ATR).
- ``quantize_to_ticks``: round-half-even to the nearest tick — defensive
  guard against floating drift during fixture construction.
"""

from __future__ import annotations

import numpy as np


def displacement_flag(
    highs: np.ndarray,
    lows: np.ndarray,
    atr: np.ndarray,
    multiplier: float,
) -> np.ndarray:
    """Element-wise displacement test — ``(high - low) >= atr * multiplier``.

    Mirrors streaming ``pda_engine.fvg._displacement_flag`` semantics, with
    one boundary tweak per spec §3.2: where ``atr`` is ``NaN`` (warm-up
    period) the streaming impl returns ``None``; this helper returns
    ``False`` so the result is a plain ``bool`` array. The detector
    batch backend re-projects ``False`` ↔ ``pd.NA`` based on the same
    ``isnan(atr)`` mask before emitting the DataFrame.

    Args:
        highs: ``float64`` 1-d array.
        lows: ``float64`` 1-d array (same length).
        atr: ``float64`` 1-d array (same length); may contain NaN
            (typically positions ``[0, period - 2]``).
        multiplier: ATR multiplier (e.g. 1.5 per FVG default).

    Returns:
        ``bool`` 1-d array, same length. False where ``atr`` is NaN.

    Raises:
        ValueError: shape mismatch.

    Example:
        >>> import numpy as np
        >>> highs = np.array([12.0, 11.0, 14.0])
        >>> lows  = np.array([10.0, 10.5, 10.0])
        >>> atr   = np.array([np.nan, 1.0, 2.0])
        >>> displacement_flag(highs, lows, atr, multiplier=1.5).tolist()
        [False, False, True]
    """
    if highs.shape != lows.shape or highs.shape != atr.shape:
        raise ValueError(
            "displacement_flag shape mismatch: "
            f"highs={highs.shape} lows={lows.shape} atr={atr.shape}"
        )
    if multiplier < 0:
        raise ValueError(f"displacement_flag multiplier must be >= 0, got {multiplier}")

    valid = ~np.isnan(atr)
    spans = highs - lows
    threshold = atr * multiplier
    flagged = np.zeros(highs.shape[0], dtype=np.bool_)
    flagged[valid] = spans[valid] >= threshold[valid]
    return flagged


def quantize_to_ticks(prices: np.ndarray, tick_size: float) -> np.ndarray:
    """Round each price half-even to the nearest tick — drift defense.

    Numpy's ``np.round`` uses banker's rounding (ROUND_HALF_EVEN), matching
    Python's built-in ``round`` and ``Decimal`` default — same convention
    as the emit-time bridge in ``bridge.float_to_decimal``.

    Args:
        prices: ``float64`` 1-d array.
        tick_size: positive ``float`` tick increment (e.g. 0.25 for NQ).

    Returns:
        ``float64`` 1-d array, each element rounded to the nearest
        multiple of ``tick_size``.

    Raises:
        ValueError: ``tick_size <= 0`` or non-1-d input.

    Example:
        >>> import numpy as np
        >>> quantize_to_ticks(np.array([15014.249, 15014.376]), 0.25).tolist()
        [15014.25, 15014.5]
    """
    if prices.ndim != 1:
        raise ValueError(f"quantize_to_ticks expects 1-d, got shape {prices.shape}")
    if not np.isfinite(tick_size) or tick_size <= 0:
        raise ValueError(f"quantize_to_ticks tick_size must be > 0, got {tick_size!r}")

    return np.round(prices / tick_size) * tick_size
