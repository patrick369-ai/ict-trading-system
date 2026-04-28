"""EqualLevels Detector — EQH / EQL clustering over LiquidityPool entities.

Per knowledge/concepts/external_liq/equal_highs_lows.yaml + atom_minimalism rule:
    EQH/EQL is a SEPARATE atom from BSL/SSL. This detector composes over the
    LiquidityPool entity set produced upstream — it does NOT re-detect swings.

This separation is the explicit Patrick lock from BSL/SSL Sprint 1.A.5
(conflicts.md #038): "EQH/EQL 应作独立 detector,从 LiquidityPool 集合中找
'间距 ≤ tick_tolerance 的 ≥2 个'作 EQH cluster — 不混入 BSL 几何"。

Atom minimalism (Patrick lock):
    - Detector takes list[LiquidityPool] as input (not bars-only)
    - Cluster := ≥2 same-type pools with:
        (a) price spread ≤ ``price_tolerance`` (default 0.75 = 3 ticks @ 0.25)
        (b) all pairwise swing_idx differences ≥ ``min_gap_bars`` (avoids
            same-wave noise from a single zigzag)
    - 2-state lifecycle ACTIVE → SWEPT
    - is_smooth quality flag inline (spread ≤ smooth_tolerance → smooth = DOL)

Detection algorithm (greedy single-pass clustering after price-sort):
    1. Partition pools by type (BSL vs SSL)
    2. For each partition:
        a. Sort by price ASC
        b. Greedy walk: start cluster at pool[0]; extend if
           pool[i].price - cluster_first.price <= tolerance, else finalize
           and start new cluster
        c. For each finalized cluster of size ≥ 2, verify pairwise min_gap_bars
        d. Emit EqualLevels with cluster members
    3. Walk subsequent bars (after formed_ts) to advance ACTIVE → SWEPT

License: project default (no Pine derivative — composition layer over our
own LiquidityPool entities).

Not in this module:
    - HTF / killzone flags (Phase 5/7 backfill)
    - smooth_vs_jagged DOL bias inference (Phase 7 Bias Engine)
    - Multi-TF EQ stacking (Phase 5 Confluence)
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from decimal import Decimal

from ..data_pipeline.models import Candle
from .base import PDAInputError
from .models import (
    EqualLevels,
    EqualLevelsState,
    EqualLevelsType,
    FVGDirection,
    LiquidityPool,
    LiquidityPoolType,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class EqualLevelsConfig:
    """Detector parameters.

    - price_tolerance: max spread (Decimal price units) within a cluster.
      Default 0.75 ≈ 3 ticks @ 0.25 tick size (MNQ / ES / NQ futures).
      For other instruments (e.g., 0.01 tick stocks), pass instrument-specific.
    - min_gap_bars: minimum swing_idx gap between any two cluster members
      (yaml min_gap_bars=5; avoids same-wave zigzag aliasing).
    - min_constituent_count: minimum pools per cluster (yaml=2).
    - smooth_tolerance: stricter spread threshold for ``is_smooth`` quality
      flag. Default 0.5 (≈ 2 ticks @ 0.25).
    """

    price_tolerance: Decimal = Decimal("0.75")
    min_gap_bars: int = 5
    min_constituent_count: int = 2
    smooth_tolerance: Decimal = Decimal("0.5")


# ---------------------------------------------------------------------------
# Detector
# ---------------------------------------------------------------------------


class EqualLevelsDetector:
    """Cluster LiquidityPools into EQH / EQL atoms; advance ACTIVE → SWEPT."""

    def __init__(self, config: EqualLevelsConfig | None = None) -> None:
        self._config = config or EqualLevelsConfig()

    # ---- public ---------------------------------------------------------

    def scan_closed_bars(self, pools: list[LiquidityPool], bars: list[Candle]) -> list[EqualLevels]:
        """Compose EqualLevels from pool list; advance state machine over bars.

        Args:
            pools: LiquidityPool entities (typically from
                LiquidityPoolDetector.scan_closed_bars output).
            bars: closed bar series for state-machine advancement (must share
                a single symbol / timeframe; lightweight check only).
        """
        if not pools:
            return []
        if bars:
            _assert_single_series(bars)

        bsl_pools = [p for p in pools if p.pool_type == LiquidityPoolType.BSL]
        ssl_pools = [p for p in pools if p.pool_type == LiquidityPoolType.SSL]

        result: list[EqualLevels] = []
        result.extend(
            self._cluster_and_emit(bsl_pools, EqualLevelsType.EQH, FVGDirection.BULLISH, bars)
        )
        result.extend(
            self._cluster_and_emit(ssl_pools, EqualLevelsType.EQL, FVGDirection.BEARISH, bars)
        )
        result.sort(key=lambda e: e.formed_ts)
        return result

    # ---- internals ------------------------------------------------------

    def _cluster_and_emit(
        self,
        pools: list[LiquidityPool],
        levels_type: EqualLevelsType,
        direction: FVGDirection,
        bars: list[Candle],
    ) -> list[EqualLevels]:
        if len(pools) < self._config.min_constituent_count:
            return []
        sorted_pools = sorted(pools, key=lambda p: p.price)

        out: list[EqualLevels] = []
        current: list[LiquidityPool] = [sorted_pools[0]]
        for p in sorted_pools[1:]:
            if p.price - current[0].price <= self._config.price_tolerance:
                current.append(p)
            else:
                # Finalize current.
                emitted = self._maybe_emit_cluster(current, levels_type, direction, bars)
                if emitted is not None:
                    out.append(emitted)
                current = [p]
        # Tail.
        emitted = self._maybe_emit_cluster(current, levels_type, direction, bars)
        if emitted is not None:
            out.append(emitted)
        return out

    def _maybe_emit_cluster(
        self,
        cluster: list[LiquidityPool],
        levels_type: EqualLevelsType,
        direction: FVGDirection,
        bars: list[Candle],
    ) -> EqualLevels | None:
        if len(cluster) < self._config.min_constituent_count:
            return None
        # Pairwise min_gap_bars check.
        idxs = [p.swing_idx for p in cluster]
        for i in range(len(idxs)):
            for j in range(i + 1, len(idxs)):
                if abs(idxs[i] - idxs[j]) < self._config.min_gap_bars:
                    return None  # too close — likely same wave

        prices = [p.price for p in cluster]
        price_min = min(prices)
        price_max = max(prices)
        price_avg = sum(prices, start=Decimal(0)) / Decimal(len(prices))
        # Sort cluster by swing_idx for time anchors.
        by_time = sorted(cluster, key=lambda p: p.swing_idx)
        formed_ts = by_time[-1].swing_ts  # latest constituent confirms cluster
        spread = price_max - price_min
        is_smooth = spread <= self._config.smooth_tolerance

        eq = EqualLevels(
            symbol=cluster[0].symbol,
            timeframe=cluster[0].timeframe,
            levels_type=levels_type,
            direction=direction,
            constituent_pool_ids=[p.id for p in by_time],
            constituent_count=len(cluster),
            price_min=price_min,
            price_max=price_max,
            price_avg=price_avg,
            swing_idx_first=by_time[0].swing_idx,
            swing_idx_last=by_time[-1].swing_idx,
            formed_ts=formed_ts,
            state=EqualLevelsState.ACTIVE,
            state_history=[(EqualLevelsState.ACTIVE, formed_ts)],
            is_smooth=is_smooth,
        )
        if bars:
            eq = self._advance_to_swept(eq, bars)
        return eq

    def _advance_to_swept(self, eq: EqualLevels, bars: list[Candle]) -> EqualLevels:
        """Walk bars after formed_ts. First wick beyond cluster band → SWEPT."""
        for j in range(eq.swing_idx_last + 1, len(bars)):
            bar = bars[j]
            if eq.levels_type == EqualLevelsType.EQH:
                if bar.high > eq.price_max:
                    return eq.transition(
                        EqualLevelsState.SWEPT,
                        bar.ts_utc,
                        swept_ts=bar.ts_utc,
                        swept_by_bar_close=bar.close > eq.price_max,
                    )
            else:  # EQL
                if bar.low < eq.price_min:
                    return eq.transition(
                        EqualLevelsState.SWEPT,
                        bar.ts_utc,
                        swept_ts=bar.ts_utc,
                        swept_by_bar_close=bar.close < eq.price_min,
                    )
        return eq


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
