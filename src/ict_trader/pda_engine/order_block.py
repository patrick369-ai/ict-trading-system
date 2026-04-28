"""Order Block Detector (Phase 3) — first PDA after Phase 2 PILOT.

Per docs/design/order_block.md v2 + Decision #23 / #25 + conflicts
#019-r1 / #022 lock.

Formation (Patrick 2026-04-26 + 2026-04-27 v2 lock):
    OB = (1) opposing-close cluster (1..N consecutive bars)
       + (2) displacement: bar.close crosses cluster_last.open
             (delegated to DisplacementDetector — Decision #23 detector-ization)
       + [Phase 4 backfill] formation_type = REVERSAL/CONTINUATION via MSS
         detector LTF-trend lookup

Sweep detection is a quality flag (``swept_liquidity_before``), NOT a
formation_type discriminator (Decision #25 / #019-r1 修订;原 sweep-as-
classification 在 ICT 原义里偏差).

Detection flow per scan_closed_bars:
    1. For each bar K[i] (i >= 2): check raw close-through-prev-open
       (geometry pre-screen, both directions)
    2. If raw candidate: walk back to find the opposing-close cluster
       (returns ClusterResult with truncated_at_data_start flag)
    3. Re-validate via DisplacementDetector with cluster_last_K.open
       as the proper anchor
    4. Detect sweep prior to cluster_first → ``swept_liquidity_before`` bool
    5. Emit OrderBlock(state=ACTIVE, formation_type=UNCLASSIFIED)
    6. Walk subsequent bars to advance state machine (simplified v2:
       no MITIGATED — stop_hunt detected as quality flag)

State machine (v2 simplified): see OBState (ACTIVE / TESTED / VALIDATED /
BROKEN). Decision #21 generalized: shape / displacement / location /
killzone are quality flags, never rejection.

Not in this module:
    - real LiquiditySweepDetector (Phase 4 — uses simplified swing-pivot here)
    - real CISDDetector (Phase 4)
    - real MSSDetector (Phase 4 — drives formation_type backfill)
    - event emission (Phase 5 SOP wraps)
    - Killzone / HTF flags (Phase 5/7 backfill)


⚠️ Decision #26 / ADR-005 (2026-04-28 战略 pivot):
    本 detector 当前是 from-scratch 实现(canonical reference),Sprint 1.A
    将通过 Pine→Python 翻译 redo(v3)。schema (Pydantic / state machine /
    quality flags / validator / None convention) 保留作 adapter wrap 模板;
    测试套保留作 black-box behavioral specs。
    详见 docs/PINE_TO_PYTHON_METHODOLOGY.md + docs/PINE_INDICATOR_INVENTORY.md。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import NamedTuple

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
    """Per docs/design/order_block.md v2 §10."""

    cluster_max_size: int = 5
    sweep_lookback_bars: int = 30
    swing_pivot_window: int = 3  # 3-bar pivot for simplified sweep detection


class ClusterResult(NamedTuple):
    """Per docs/design/order_block.md v2 §3.2 (整改 2).

    Walk-back returns this richer record so the caller can flag the rare
    case where the cluster reaches the data window edge without a natural
    break (same-direction K / doji / max_size). When that happens, the
    cluster might be longer than what we observed — recorded as the
    ``cluster_truncated_at_data_start`` quality flag on the emitted OB.
    """

    first_idx: int
    last_idx: int
    cluster_k_list: list[tuple[int, Candle]]
    truncated_at_data_start: bool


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
        first_idx = cluster.first_idx
        cluster_bars = [b for _, b in cluster.cluster_k_list]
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

        # Sweep detection (Phase 3 simplified — Decision #25 / #019-r1: 仅作
        # quality flag, NOT formation_type discriminator).
        swept, sweep_ts, sweep_price = self._has_sweep_before(bars, first_idx, direction)

        # Geometry of the cluster envelope.
        cluster_high = max(b.high for b in cluster_bars)
        cluster_low = min(b.low for b in cluster_bars)

        return OrderBlock(
            symbol=cur.symbol,
            timeframe=cur.timeframe,
            direction=direction,
            # Phase 3 emits all OBs as UNCLASSIFIED — Phase 4 MSS detector backfills.
            formation_type=OBFormationType.UNCLASSIFIED,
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
            # v2 quality flags
            swept_liquidity_before=swept,
            cluster_truncated_at_data_start=cluster.truncated_at_data_start,
        )

    # ---- cluster walk-back ---------------------------------------------

    def _find_cluster(
        self, bars: list[Candle], displacement_idx: int, direction: FVGDirection
    ) -> ClusterResult | None:
        """Walk backwards from bar before displacement, collect consecutive
        opposing-close candles.

        Returns ``None`` if no opposing candle present (doji at i-1 / same-color
        close immediately preceding). Otherwise returns ``ClusterResult`` with
        ``truncated_at_data_start=True`` when the loop reached ``bars[0]`` without
        triggering any natural break (Decision #25 整改 2 — quality flag for
        downstream awareness that the cluster might be longer than observed).

        Natural break conditions:
            (a) hit a same-direction-close candle
            (b) hit a doji (close == open) — Decision #21 strict
            (c) cluster_size >= cluster_max_size
        """
        cluster: list[tuple[int, Candle]] = []
        natural_break = False
        for j in range(displacement_idx - 1, -1, -1):
            bar = bars[j]
            # Doji exclusion (Decision #21 strict — direction undefined).
            if bar.close == bar.open:
                natural_break = True
                break
            opposing = (
                bar.close < bar.open if direction == FVGDirection.BULLISH else bar.close > bar.open
            )
            if not opposing:
                natural_break = True
                break
            cluster.insert(0, (j, bar))
            if len(cluster) >= self._config.cluster_max_size:
                natural_break = True
                break
        if not cluster:
            return None
        # Loop reached bars[0] without setting natural_break → data window edge.
        truncated = not natural_break
        return ClusterResult(
            first_idx=cluster[0][0],
            last_idx=cluster[-1][0],
            cluster_k_list=cluster,
            truncated_at_data_start=truncated,
        )

    # ---- simplified sweep detection ------------------------------------

    def _has_sweep_before(
        self, bars: list[Candle], cluster_first_idx: int, direction: FVGDirection
    ) -> tuple[bool, datetime | None, Decimal | None]:
        """Phase 3 simplified sweep: in the lookback window before the cluster,
        find a 3-bar swing pivot whose extreme was crossed by a subsequent bar
        before cluster_first.

        - bullish OB: looking for SSL sweep — a swing low (low[k] < low[k-1] AND
          low[k] < low[k+1]) whose low was undercut by some K.low between k+1
          and cluster_first_idx-1.
        - bearish OB: mirror with swing high.

        Returns ``(swept, sweep_ts, sweep_swing_price)``:
            (False, None, None)            — no sweep found
            (True,  datetime, Decimal)     — sweep found at returned ts/price

        v2 (Decision #25 / #019-r1): bool 在前,显式表达 quality-flag 语义。
        Phase 4 LiquiditySweepDetector replaces this with structure-aware logic.
        """
        cfg = self._config
        lookback_start = max(0, cluster_first_idx - cfg.sweep_lookback_bars)
        if cluster_first_idx - lookback_start < cfg.swing_pivot_window:
            return False, None, None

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
                        return True, bar.ts_utc, pivot_price
                else:
                    if bar.high > pivot_price:
                        return True, bar.ts_utc, pivot_price

        return False, None, None

    # ---- state machine --------------------------------------------------

    def _advance_state(self, ob: OrderBlock, bar: Candle) -> OrderBlock:
        """Apply one closed bar to the OB; no-op when terminal.

        v2 simplified state machine (Decision #25 / 整改 3):
            ACTIVE → TESTED  (bar wick enters [OB.low, OB.high])
            ACTIVE → BROKEN  (close-through, rare without retest)
            TESTED → VALIDATED  (close ≥ anchor + size*continuation_pct)
            TESTED → BROKEN  (close-through after retest)

        Stop hunt detection: bar pierces opposite edge but body closes back
        inside OB → state stays ACTIVE/TESTED, ``had_stop_hunt_through_ob``
        quality flag set True (monotonic — never reset).

        Priority on a single bar that triggers multiple conditions:
            close-through (BROKEN) > stop hunt + retest (TESTED + flag) > VALIDATED
        i.e. close decides direction; wick noise becomes flag, not state.
        """
        if ob.state in {OBState.VALIDATED, OBState.BROKEN}:
            return ob

        # 1. BROKEN — body close past OB on the reverse direction (close decisive).
        broken = bar.close < ob.low if ob.direction == FVGDirection.BULLISH else bar.close > ob.high
        if broken:
            return ob.transition(OBState.BROKEN, bar.ts_utc)

        # Detect stop hunt: wick pierced opposite edge but close stayed inside.
        # Bullish: bar.low < OB.low AND bar.close >= OB.low (close stayed in/above OB).
        # Bearish: bar.high > OB.high AND bar.close <= OB.high.
        if ob.direction == FVGDirection.BULLISH:
            stop_hunt = bar.low < ob.low and bar.close >= ob.low
        else:
            stop_hunt = bar.high > ob.high and bar.close <= ob.high

        # 2. ACTIVE → TESTED — bar wick enters [OB.low, OB.high] (任意触及).
        if ob.state == OBState.ACTIVE and bar.low <= ob.high and bar.high >= ob.low:
            new_ob = ob.transition(OBState.TESTED, bar.ts_utc)
            if stop_hunt and not new_ob.had_stop_hunt_through_ob:
                # quality flag is monotonic — set via model_copy (not transition).
                new_ob = new_ob.model_copy(update={"had_stop_hunt_through_ob": True})
            return new_ob

        # 3. TESTED → VALIDATED — close past anchor by 50% of OB.size.
        if ob.state == OBState.TESTED:
            # First: latch stop_hunt flag if it just happened (and not yet set).
            if stop_hunt and not ob.had_stop_hunt_through_ob:
                ob = ob.model_copy(update={"had_stop_hunt_through_ob": True})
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
