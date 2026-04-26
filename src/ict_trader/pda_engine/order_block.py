"""Order Block Detector (Phase 3) — first PDA after Phase 2 PILOT.

Per docs/design/order_block.md v1 + Decision #23 + conflicts #019/#022 lock.

Formation (Patrick 2026-04-26 lock):
    OB = (1) liquidity sweep [reversal_ob only, simplified Phase 3 version]
       + (2) opposing-close cluster (1..N consecutive bars)
       + (3) displacement: bar.close crosses cluster_last.open
             (delegated to DisplacementDetector — Decision #23 detector-ization)

Detection flow per scan_closed_bars:
    1. For each bar K[i] (i >= 2): check raw close-through-prev-open
       (geometry pre-screen, both directions)
    2. If raw candidate: walk back to find the opposing-close cluster
    3. Re-validate via DisplacementDetector with cluster_last_K.open
       as the proper anchor
    4. Detect sweep prior to cluster_first → formation_type
    5. Emit OrderBlock(state=ACTIVE)
    6. Walk subsequent bars to advance state machine

State machine: see OBState (ACTIVE / TESTED / VALIDATED / MITIGATED / BROKEN).
Decision #21 generalized: shape / displacement / location / killzone are
quality flags, never rejection.

Not in this module:
    - real LiquiditySweepDetector (Phase 4 — uses simplified swing-pivot here)
    - real CISDDetector (Phase 4)
    - event emission (Phase 5 SOP wraps)
    - Killzone / HTF flags (Phase 5/7 backfill)
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from ..data_pipeline.models import Candle
from .base import PDAInputError
from .displacement import (
    DisplacementConfig,
    DisplacementDetector,
)
from .models import (
    FVGDirection,
    OBFormationType,
    OBState,
    OrderBlock,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class OrderBlockConfig:
    """Per docs/design/order_block.md v1 §10."""

    cluster_max_size: int = 5
    sweep_lookback_bars: int = 30
    swing_pivot_window: int = 3  # 3-bar pivot for simplified sweep detection


# ---------------------------------------------------------------------------
# Detector
# ---------------------------------------------------------------------------


class OrderBlockDetector:
    """Compose DisplacementDetector + cluster walk-back + simplified sweep."""

    def __init__(
        self,
        config: OrderBlockConfig | None = None,
        displacement_config: DisplacementConfig | None = None,
    ) -> None:
        self._config = config or OrderBlockConfig()
        self._disp_det = DisplacementDetector(displacement_config)

    # ---- public ---------------------------------------------------------

    def scan_closed_bars(self, bars: list[Candle]) -> list[OrderBlock]:
        if not bars:
            return []
        _assert_single_series(bars)

        raw_obs: list[OrderBlock] = []
        emitted_displacement_ids: set[str] = set()
        for i in range(1, len(bars)):
            ob = self._try_form(bars, i)
            if ob is None:
                continue
            # Dedup: a single displacement_id should map to one OB only.
            disp_key = str(ob.displacement_id)
            if disp_key in emitted_displacement_ids:
                continue
            emitted_displacement_ids.add(disp_key)
            raw_obs.append(ob)

        # Advance state machine over each OB independently.
        out: list[OrderBlock] = []
        for ob in raw_obs:
            disp_idx = _bar_index_at(bars, ob.displacement_bar_ts)
            if disp_idx is None:
                out.append(ob)
                continue
            current = ob
            for j in range(disp_idx + 1, len(bars)):
                current = self._advance_state(current, bars[j])
                if current.state in {
                    OBState.MITIGATED,
                    OBState.BROKEN,
                    OBState.VALIDATED,
                }:
                    break
            out.append(current)
        return out

    # ---- form -----------------------------------------------------------

    def _try_form(self, bars: list[Candle], i: int) -> OrderBlock | None:
        """Try to form an OB ending at bar K[i] as the displacement bar."""
        # Geometry pre-screen — close must be on a different side from prev.open.
        prev = bars[i - 1]
        cur = bars[i]
        if cur.close > prev.open:
            direction = FVGDirection.BULLISH
        elif cur.close < prev.open:
            direction = FVGDirection.BEARISH
        else:
            return None

        # Walk back to find opposing-close cluster ending at bar i-1.
        cluster = self._find_cluster(bars, i, direction)
        if cluster is None:
            return None
        first_idx, last_idx, cluster_bars = cluster
        cluster_last = cluster_bars[-1]

        # Validate displacement via DisplacementDetector with the proper anchor.
        anchor_open = cluster_last.open

        def anchor_resolver(_bars: list[Candle], idx: int) -> tuple[datetime, Decimal] | None:
            if idx != i:
                return None
            return cluster_last.ts_utc, anchor_open

        disp = self._disp_det.find_after(
            bars,
            cur.ts_utc,
            anchor_resolver,
            direction,
            max_lookahead=1,  # candidate bar IS bar i
        )
        if disp is None:
            return None

        # Sweep detection (simplified Phase 3).
        sweep_ts, sweep_price = self._has_sweep_before(bars, first_idx, direction)
        formation_type = (
            OBFormationType.REVERSAL if sweep_ts is not None else OBFormationType.CONTINUATION
        )

        # Geometry of the cluster envelope.
        cluster_high = max(b.high for b in cluster_bars)
        cluster_low = min(b.low for b in cluster_bars)

        # Optional quality enrichments (cheap, useful for reviewers).
        sweep_strength: Decimal | None = None
        if sweep_price is not None:
            anchor_extreme = cluster_low if direction == FVGDirection.BULLISH else cluster_high
            sweep_strength = abs(anchor_extreme - sweep_price)

        return OrderBlock(
            symbol=cur.symbol,
            timeframe=cur.timeframe,
            direction=direction,
            formation_type=formation_type,
            cluster_first_ts=cluster_bars[0].ts_utc,
            cluster_last_ts=cluster_last.ts_utc,
            cluster_size=len(cluster_bars),
            high=cluster_high,
            low=cluster_low,
            cluster_last_open=anchor_open,
            sweep_ts=sweep_ts,
            sweep_swing_price=sweep_price,
            displacement_id=disp.id,
            displacement_bar_ts=cur.ts_utc,
            displacement_bar_close=cur.close,
            state=OBState.ACTIVE,
            state_history=[(OBState.ACTIVE, cur.ts_utc)],
            sweep_strength=sweep_strength,
        )

    # ---- cluster walk-back ---------------------------------------------

    def _find_cluster(
        self, bars: list[Candle], displacement_idx: int, direction: FVGDirection
    ) -> tuple[int, int, list[Candle]] | None:
        """Walk backwards from bar before displacement, collect consecutive
        opposing-close candles.

        Returns (first_idx, last_idx, cluster_bars) or None if no opposing
        candle present (e.g. doji at i-1, or same-color close).
        """
        cluster: list[tuple[int, Candle]] = []
        for j in range(displacement_idx - 1, -1, -1):
            bar = bars[j]
            opposing = (
                bar.close < bar.open if direction == FVGDirection.BULLISH else bar.close > bar.open
            )
            if not opposing:
                break
            if bar.close == bar.open:  # doji breaks cluster (Decision #21 strict)
                break
            cluster.insert(0, (j, bar))
            if len(cluster) >= self._config.cluster_max_size:
                break
        if not cluster:
            return None
        return cluster[0][0], cluster[-1][0], [b for _, b in cluster]

    # ---- simplified sweep detection ------------------------------------

    def _has_sweep_before(
        self, bars: list[Candle], cluster_first_idx: int, direction: FVGDirection
    ) -> tuple[datetime | None, Decimal | None]:
        """Phase 3 simplified sweep: in the lookback window before the cluster,
        find a 3-bar swing pivot whose extreme was crossed by a subsequent bar
        before cluster_first.

        - bullish OB: looking for SSL sweep — a swing low (low[k] < low[k-1] AND
          low[k] < low[k+1]) whose low was undercut by some K.low between k+1
          and cluster_first_idx-1.
        - bearish OB: mirror with swing high.

        Returns (sweep_ts, sweep_swing_price) or (None, None).
        Phase 4 LiquiditySweepDetector replaces this.
        """
        cfg = self._config
        lookback_start = max(0, cluster_first_idx - cfg.sweep_lookback_bars)
        if cluster_first_idx - lookback_start < cfg.swing_pivot_window:
            return None, None

        # Build candidate pivots in [lookback_start+1, cluster_first_idx-2]
        # so that pivot bar has neighbors on both sides.
        pivots: list[tuple[int, Decimal]] = []
        for k in range(lookback_start + 1, cluster_first_idx - 1):
            if k - 1 < 0 or k + 1 >= len(bars):
                continue
            prev_b, cur_b, next_b = bars[k - 1], bars[k], bars[k + 1]
            if direction == FVGDirection.BULLISH:
                if cur_b.low < prev_b.low and cur_b.low < next_b.low:
                    pivots.append((k, cur_b.low))
            else:
                if cur_b.high > prev_b.high and cur_b.high > next_b.high:
                    pivots.append((k, cur_b.high))

        # For each pivot, check if any later bar within the lookback window
        # crossed it (sweep signature).
        for pivot_idx, pivot_price in pivots:
            for m in range(pivot_idx + 2, cluster_first_idx):
                bar = bars[m]
                if direction == FVGDirection.BULLISH:
                    if bar.low < pivot_price:
                        return bar.ts_utc, pivot_price
                else:
                    if bar.high > pivot_price:
                        return bar.ts_utc, pivot_price

        return None, None

    # ---- state machine --------------------------------------------------

    def _advance_state(self, ob: OrderBlock, bar: Candle) -> OrderBlock:
        """Apply one closed bar to the OB; no-op when terminal."""
        if ob.state in {OBState.VALIDATED, OBState.MITIGATED, OBState.BROKEN}:
            return ob

        # 1. BROKEN — body close past OB on the reverse direction.
        # Bullish OB broken: close < OB.low; Bearish: close > OB.high.
        broken = bar.close < ob.low if ob.direction == FVGDirection.BULLISH else bar.close > ob.high
        if broken:
            return ob.transition(OBState.BROKEN, bar.ts_utc)

        # 2. MITIGATED — price wick reaches the opposite edge.
        # Bullish: bar.low <= OB.low; Bearish: bar.high >= OB.high.
        mitigated_touch = (
            bar.low <= ob.low if ob.direction == FVGDirection.BULLISH else bar.high >= ob.high
        )
        if mitigated_touch:
            return ob.transition(OBState.MITIGATED, bar.ts_utc)

        # 3. TESTED — price wick enters cluster but not opposite edge.
        if ob.state == OBState.ACTIVE and bar.low <= ob.high and bar.high >= ob.low:
            return ob.transition(OBState.TESTED, bar.ts_utc)

        # 4. VALIDATED — TESTED + follow-through past anchor by 50% of OB.size.
        if ob.state == OBState.TESTED:
            anchor = ob.cluster_last_open
            travelled = (
                bar.close - anchor if ob.direction == FVGDirection.BULLISH else anchor - bar.close
            )
            if travelled >= ob.size * Decimal("0.5"):
                return ob.transition(OBState.VALIDATED, bar.ts_utc)

        return ob


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _bar_index_at(bars: list[Candle], ts: datetime) -> int | None:
    for idx, b in enumerate(bars):
        if b.ts_utc == ts:
            return idx
    return None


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


__all__ = [
    "OrderBlockConfig",
    "OrderBlockDetector",
]
