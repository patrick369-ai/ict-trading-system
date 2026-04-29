"""LiquiditySweep Detector — derive sweep events from LiquidityPool.SWEPT transitions.

Per knowledge/concepts/event/liquidity_sweep.yaml + atom_minimalism rule:
    1 source LiquidityPool.SWEPT transition → 1 LiquiditySweep event entity.
    Composes over upstream LiquidityPool output;not Pine-derived(自构 layer over
    BSL/SSL atom),license: project default.

Atom minimalism (Patrick lock):
    - 1:1 derivation (no aggregation across pools)
    - 2-state machine ACTIVE → CLASSIFIED (yaml GENERIC/STOP_HUNT/STOP_RAID
      variants → ``had_reversal: bool`` quality flag,not separate states)
    - reversal classification done in detector loop after a configurable window

Detection algorithm:
    1. Filter LiquidityPool entities to those in SWEPT state
    2. For each, emit LiquiditySweep with parent_pool_id + geometry + direction
    3. Walk bars from swept_ts forward up to ``reversal_window_bars``;
       classify reversal:
         BSL sweep (BULLISH event): reversal = bar.close < pool.price (close
           back below the level — body confirmation of failed breakout)
         SSL sweep (BEARISH event): reversal = bar.close > pool.price
    4. Set state = CLASSIFIED with had_reversal True/False (always Bool, not None)

Stop Hunt = swept + reversed within window (had_reversal=True) — high-probability
Turtle Soup / OSOK / IFVG entry context. Phase 5+ Confluence reads this flag.

Continuation = swept + no reversal (had_reversal=False) — break-and-go context;
parent pool is invalidated for reaction setups.

Not in this module:
    - magnitude_atr (Phase 4 ATR computation backfills)
    - htf_aligned / in_killzone (Phase 5/7 backfill)
    - aggregation across simultaneously-swept pools (Phase 5 Confluence)
    - relationship to MSS event (Phase 5 SOP composes sweep + MSS for reversal-context confirmation)
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from ..data_pipeline.models import Candle
from .base import PDAInputError
from .models import (
    FVGDirection,
    LiquidityPool,
    LiquidityPoolState,
    LiquidityPoolType,
    LiquiditySweep,
    LiquiditySweepState,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LiquiditySweepConfig:
    """Detector parameters.

    - reversal_window_bars: bars to wait after swept_ts for reversal classification.
      Default 10 — typical ICT Stop Hunt reversal happens within 5-15 LTF bars.
      If price doesn't close back through within this window, classify as
      had_reversal=False (continuation context).
    """

    reversal_window_bars: int = 10


# ---------------------------------------------------------------------------
# Detector
# ---------------------------------------------------------------------------


class LiquiditySweepDetector:
    """Emit LiquiditySweep events from SWEPT LiquidityPool entities."""

    def __init__(self, config: LiquiditySweepConfig | None = None) -> None:
        self._config = config or LiquiditySweepConfig()

    # ---- public ---------------------------------------------------------

    def scan_closed_bars(
        self, pools: list[LiquidityPool], bars: list[Candle]
    ) -> list[LiquiditySweep]:
        """Compose LiquiditySweep events; classify reversal vs continuation.

        Args:
            pools: LiquidityPool entities (typically from LiquidityPoolDetector).
                Only those in SWEPT state contribute events.
            bars: closed bars for reversal-window analysis.
        """
        if not pools:
            return []
        if bars:
            _assert_single_series(bars)

        sweeps: list[LiquiditySweep] = []
        for pool in pools:
            if pool.state != LiquidityPoolState.SWEPT:
                continue
            if pool.swept_ts is None:
                logger.warning("Pool %s in SWEPT state but swept_ts is None; skipping", pool.id)
                continue
            sweep = self._emit_sweep(pool, bars)
            if bars:
                sweep = self._classify_reversal(sweep, bars)
            sweeps.append(sweep)

        sweeps.sort(key=lambda s: s.swept_ts)
        return sweeps

    # ---- internals ------------------------------------------------------

    def _emit_sweep(self, pool: LiquidityPool, bars: list[Candle]) -> LiquiditySweep:
        # Find the swept bar's high/low for magnitude.
        swept_bar = None
        for b in bars:
            if b.ts_utc == pool.swept_ts:
                swept_bar = b
                break
        # If the swept bar isn't in the input slice, fall back to pool.price
        # for both high/low (degenerate case — magnitude=0 but still emit).
        if swept_bar is None:
            high = pool.price
            low = pool.price
        else:
            high = swept_bar.high
            low = swept_bar.low

        direction = (
            FVGDirection.BULLISH
            if pool.pool_type == LiquidityPoolType.BSL
            else FVGDirection.BEARISH
        )

        # parent pool's swept_by_bar_close should never be None when state=SWEPT,
        # but coerce defensively (validator on LiquidityPool ensures it).
        swept_by_close = pool.swept_by_bar_close if pool.swept_by_bar_close is not None else False

        # narrow Optional -> datetime for type checker; verified non-None above.
        assert pool.swept_ts is not None  # type-narrowing assertion (validated above)
        return LiquiditySweep(
            parent_pool_id=pool.id,
            symbol=pool.symbol,
            timeframe=pool.timeframe,
            direction=direction,
            pool_price=pool.price,
            swept_ts=pool.swept_ts,
            swept_bar_high=high,
            swept_bar_low=low,
            swept_by_bar_close=swept_by_close,
            state=LiquiditySweepState.ACTIVE,
            state_history=[(LiquiditySweepState.ACTIVE, pool.swept_ts)],
        )

    def _classify_reversal(self, sweep: LiquiditySweep, bars: list[Candle]) -> LiquiditySweep:
        """Walk up to N bars after swept_ts. If close re-crosses pool.price → reversal."""
        sweep_idx = None
        for j, b in enumerate(bars):
            if b.ts_utc == sweep.swept_ts:
                sweep_idx = j
                break
        if sweep_idx is None:
            # No bars to analyze — leave ACTIVE.
            return sweep

        end_idx = min(sweep_idx + self._config.reversal_window_bars, len(bars) - 1)
        had_reversal = False
        reversal_bar_ts = None
        reversal_close_through = False

        for j in range(sweep_idx + 1, end_idx + 1):
            bar = bars[j]
            if sweep.direction == FVGDirection.BULLISH:
                # BSL was swept (price went up through level). Reversal = close back below level.
                if bar.close < sweep.pool_price:
                    had_reversal = True
                    reversal_bar_ts = bar.ts_utc
                    reversal_close_through = True
                    break
            else:
                # SSL was swept (price went down through level). Reversal = close back above level.
                if bar.close > sweep.pool_price:
                    had_reversal = True
                    reversal_bar_ts = bar.ts_utc
                    reversal_close_through = True
                    break

        # Always transition to CLASSIFIED — had_reversal is bool (not None).
        classified_at = bars[end_idx].ts_utc
        return sweep.transition(
            LiquiditySweepState.CLASSIFIED,
            classified_at,
            classified_ts=classified_at,
            had_reversal=had_reversal,
            reversal_close_through_level=reversal_close_through if had_reversal else False,
            reversal_bar_ts=reversal_bar_ts,
        )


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
