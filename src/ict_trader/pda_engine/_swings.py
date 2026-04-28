"""Pine `swings(length)` translation — shared by OrderBlock + StructureEvent detectors.

Pine source URL: https://www.tradingview.com/v/ib4uqBJx/
Pine author:     © LuxAlgo (Pine Wizard)
Pine license:    CC BY-NC-SA 4.0
                 https://creativecommons.org/licenses/by-nc-sa/4.0/

This module is **derivative work** under CC BY-NC-SA 4.0 — see
``order_block.py`` header for full license declaration.

Pine logic (line ~155-170):

```pine
upper = ta.highest(len)
lower = ta.lowest(len)
os := high[len] > upper ? 0 : low[len] < lower ? 1 : os
if os == 0 and os[1] != 0: top := swing.new(high[length], bar_index[length])
if os == 1 and os[1] != 1: btm := swing.new(low[length], bar_index[length])
```

Returns ``(swing_highs, swing_lows)`` lists ordered by bar index ascending.
"""

from __future__ import annotations

from decimal import Decimal
from typing import NamedTuple

from ..data_pipeline.models import Candle
from .models import FVGDirection


class SwingPoint(NamedTuple):
    """Pine `top` / `btm` swing point.

    Fields mirror Pine's swing object: index of the swing K, its price level,
    and direction (BULLISH = swing high, BEARISH = swing low). The Pine
    ``crossed`` flag is tracked externally via a ``set[int]`` of swing indices.
    """

    idx: int
    price: Decimal
    direction: FVGDirection


def detect_swings(bars: list[Candle], length: int) -> tuple[list[SwingPoint], list[SwingPoint]]:
    """Pine `swings(length)` translation. See module docstring for Pine source.

    Returns (swing_highs, swing_lows) ordered ascending by bar idx.
    """
    swings_high: list[SwingPoint] = []
    swings_low: list[SwingPoint] = []
    if len(bars) < length * 2 + 1:
        return swings_high, swings_low

    os = 0  # 0 = looking for swing high, 1 = looking for swing low (Pine convention)
    prev_os = 0
    for k in range(length, len(bars)):
        upper = max(b.high for b in bars[k - length + 1 : k + 1])
        lower = min(b.low for b in bars[k - length + 1 : k + 1])

        if k - length >= 0:
            past_high = bars[k - length].high
            past_low = bars[k - length].low
            if past_high > upper:
                os = 0
            elif past_low < lower:
                os = 1

        if os == 0 and prev_os != 0 and k - length >= 0:
            swings_high.append(
                SwingPoint(
                    idx=k - length,
                    price=bars[k - length].high,
                    direction=FVGDirection.BULLISH,
                )
            )
        if os == 1 and prev_os != 1 and k - length >= 0:
            swings_low.append(
                SwingPoint(
                    idx=k - length,
                    price=bars[k - length].low,
                    direction=FVGDirection.BEARISH,
                )
            )
        prev_os = os

    return swings_high, swings_low


def find_active_swings(
    swings: list[SwingPoint], current_idx: int, crossed: set[int]
) -> list[SwingPoint]:
    """Yield uncrossed swings before current_idx, most-recent-first (Pine semantics)."""
    return [s for s in reversed(swings) if s.idx < current_idx and s.idx not in crossed]
