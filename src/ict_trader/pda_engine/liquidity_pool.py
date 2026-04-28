"""Liquidity Pool Detector (BSL + SSL) — swing 1:1 mapping (no cluster).

Pine source ref: https://www.tradingview.com/v/ib4uqBJx/
Pine author:     © LuxAlgo (Pine Wizard)
Pine license:    CC BY-NC-SA 4.0
                 https://creativecommons.org/licenses/by-nc-sa/4.0/

This Python translation is **derivative work** under CC BY-NC-SA 4.0 because
it reuses the swing detection translated from LuxAlgo's ``swings(length)``
function (via ``_swings.py``). The cluster-based BSL/SSL implementation in the
Pine source is **NOT** translated here — Patrick 2026-04-29 lock explicitly
rejected the cluster aggregation approach.

If this project ever pivots to commercial use, this file MUST be rewritten.

------------------------------------------------------------------------------
**Sprint 1.A.5 (Patrick lock 2026-04-29):BSL / SSL via swing 1:1**

**Design lock**(Patrick 2026-04-29):

1. **No cluster aggregation** — every swing high → 1 BSL entity, every swing
   low → 1 SSL entity. LuxAlgo Pine's "group nearby swings within ATR range"
   is rejected (conflates BSL with EQH; violates Decision #21 atom-level
   geometry; loses traceability to source swing). EQH / EQL is a separate
   atom + future detector that operates over the set of LiquidityPool
   entities (not embedded here).

2. **Two-state lifecycle** — ACTIVE → SWEPT only. yaml's TAPPED / BROKEN /
   MITIGATED states deferred (atom layer stays minimal; Phase 5+ Confluence
   Engine reads ``swept_by_bar_close`` quality flag to discriminate
   wick-only-sweep vs body-close-through downstream).

3. **No tier field** — yaml ``tier_classification`` (PWH=major / PDH=medium /
   M5_swing=minor) deferred until Phase 5 Confluence needs HTF aggregation.

**Translation**:
    1. Detect swings via shared ``_swings.detect_swings()``
    2. For each swing high → emit BSL pool (direction=BULLISH, price=swing.high)
       For each swing low  → emit SSL pool (direction=BEARISH, price=swing.low)
    3. Walk subsequent bars: SWEPT triggered when
        - BSL: ``bar.high > pool.price`` (wick or body crosses upward)
        - SSL: ``bar.low  < pool.price`` (wick or body crosses downward)
       Set ``swept_by_bar_close=True`` if ``bar.close`` also crosses
       (stronger break info for downstream consumers).

Not in this module:
    - EQH / EQL detection (separate atom, future Sprint)
    - tier classification (Phase 5+ Confluence)
    - sweep + reversal context (Phase 4 LS detector wraps this with
      additional SWEEP_DETECTED event semantics; this module emits the
      passive pool entity, not the event)
    - HTF / killzone flags (Phase 5/7 backfill)
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from ..data_pipeline.models import Candle
from ._swings import detect_swings
from .base import PDAInputError
from .models import (
    FVGDirection,
    LiquidityPool,
    LiquidityPoolState,
    LiquidityPoolType,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LiquidityPoolConfig:
    """Detector parameters.

    - swing_length: Pine `length=10` default (shared with OB / StructureEvent
      detectors via _swings module — unifies swing identification).
    """

    swing_length: int = 10


# ---------------------------------------------------------------------------
# Detector
# ---------------------------------------------------------------------------


class LiquidityPoolDetector:
    """BSL + SSL detector via 1:1 swing mapping.

    Pipeline:
        1. detect_swings() → (swings_high, swings_low)
        2. Emit one BSL per swing high, one SSL per swing low
        3. Advance ACTIVE → SWEPT on first wick crossing
    """

    def __init__(self, config: LiquidityPoolConfig | None = None) -> None:
        self._config = config or LiquidityPoolConfig()

    # ---- public ---------------------------------------------------------

    def scan_closed_bars(self, bars: list[Candle]) -> list[LiquidityPool]:
        if not bars:
            return []
        _assert_single_series(bars)

        swings_high, swings_low = detect_swings(bars, self._config.swing_length)
        if not swings_high and not swings_low:
            return []

        pools: list[LiquidityPool] = []

        for s in swings_high:
            pool = LiquidityPool(
                symbol=bars[s.idx].symbol,
                timeframe=bars[s.idx].timeframe,
                pool_type=LiquidityPoolType.BSL,
                direction=FVGDirection.BULLISH,
                swing_idx=s.idx,
                swing_ts=bars[s.idx].ts_utc,
                price=s.price,
                state=LiquidityPoolState.ACTIVE,
                state_history=[(LiquidityPoolState.ACTIVE, bars[s.idx].ts_utc)],
            )
            pool = self._advance_to_swept(pool, bars)
            pools.append(pool)

        for s in swings_low:
            pool = LiquidityPool(
                symbol=bars[s.idx].symbol,
                timeframe=bars[s.idx].timeframe,
                pool_type=LiquidityPoolType.SSL,
                direction=FVGDirection.BEARISH,
                swing_idx=s.idx,
                swing_ts=bars[s.idx].ts_utc,
                price=s.price,
                state=LiquidityPoolState.ACTIVE,
                state_history=[(LiquidityPoolState.ACTIVE, bars[s.idx].ts_utc)],
            )
            pool = self._advance_to_swept(pool, bars)
            pools.append(pool)

        # Sort by swing_idx for deterministic ordering.
        pools.sort(key=lambda p: p.swing_idx)
        return pools

    # ---- internals ------------------------------------------------------

    def _advance_to_swept(self, pool: LiquidityPool, bars: list[Candle]) -> LiquidityPool:
        """Walk bars after swing — first wick beyond level → SWEPT.

        BSL: bar.high > price → swept (set swept_by_bar_close=bar.close > price).
        SSL: bar.low  < price → swept (set swept_by_bar_close=bar.close < price).
        """
        for j in range(pool.swing_idx + 1, len(bars)):
            bar = bars[j]
            if pool.pool_type == LiquidityPoolType.BSL:
                if bar.high > pool.price:
                    return pool.transition(
                        LiquidityPoolState.SWEPT,
                        bar.ts_utc,
                        swept_ts=bar.ts_utc,
                        swept_by_bar_close=bar.close > pool.price,
                    )
            else:  # SSL
                if bar.low < pool.price:
                    return pool.transition(
                        LiquidityPoolState.SWEPT,
                        bar.ts_utc,
                        swept_ts=bar.ts_utc,
                        swept_by_bar_close=bar.close < pool.price,
                    )
        return pool


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _assert_single_series(bars: list[Candle]) -> None:
    symbol = bars[0].symbol
    timeframe = bars[0].timeframe
    for i, b in enumerate(bars):
        if b.symbol != symbol:
            raise PDAInputError(f"bars[{i}] symbol={b.symbol!r} != expected {symbol!r}")
        if b.timeframe != timeframe:
            raise PDAInputError(
                f"bars[{i}] timeframe={b.timeframe.value} != expected {timeframe.value}"
            )
