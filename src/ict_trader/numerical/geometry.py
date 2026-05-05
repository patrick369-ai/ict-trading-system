"""Vectorized close-through-anchor — equivalent of ``_geometry.crosses_candle_open``.

Spec: ``docs/m2/pda_vectorization_contract.md`` §3.2 (``crosses_anchor``).

Per Decision #022 (conflicts.md lock) the canonical Displacement / OB /
MSS / CISD geometry is "candle close strictly past anchor.open" — strict
``>`` for bullish, strict ``<`` for bearish. ``=`` does not count, since
that would mean price has not actually moved past the anchor. This
helper applies that comparison element-wise.
"""

from __future__ import annotations

import numpy as np


def crosses_anchor(
    closes: np.ndarray,
    anchor_prices: np.ndarray,
    bullish_mask: np.ndarray,
) -> np.ndarray:
    """Element-wise strict cross of ``closes`` past ``anchor_prices``.

    Output[i] = True when:
      - ``bullish_mask[i] is True``  and ``closes[i] >  anchor_prices[i]``
      - ``bullish_mask[i] is False`` and ``closes[i] <  anchor_prices[i]``

    Args:
        closes: ``float64`` 1-d array.
        anchor_prices: ``float64`` 1-d array (same length as ``closes``).
        bullish_mask: ``bool`` 1-d array (same length). True = bullish
            cross direction, False = bearish.

    Returns:
        ``bool`` 1-d array, same length.

    Raises:
        ValueError: shape mismatch.

    Example:
        >>> import numpy as np
        >>> closes = np.array([10.0, 9.0, 11.0])
        >>> anchor = np.array([ 9.5, 9.5,  9.5])
        >>> bull   = np.array([True, False, False])
        >>> crosses_anchor(closes, anchor, bull).tolist()
        [True, True, False]
    """
    if closes.shape != anchor_prices.shape or closes.shape != bullish_mask.shape:
        raise ValueError(
            "crosses_anchor shape mismatch: "
            f"closes={closes.shape} anchor={anchor_prices.shape} "
            f"bullish={bullish_mask.shape}"
        )
    bullish_cross = closes > anchor_prices
    bearish_cross = closes < anchor_prices
    return np.where(bullish_mask, bullish_cross, bearish_cross).astype(np.bool_)
