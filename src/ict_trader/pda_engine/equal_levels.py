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


# ---------------------------------------------------------------------------
# Batch backend (M2 Stream B / INN-EXEC-B1b — append-only per spec §4.12)
# ---------------------------------------------------------------------------

import json as _json  # noqa: E402
from typing import Any as _Any  # noqa: E402

import numpy as _np  # noqa: E402
import pandas as _pd  # type: ignore[import-untyped]  # noqa: E402


def _eq_empty_df() -> _pd.DataFrame:
    return _pd.DataFrame(
        {
            "symbol": _pd.Series(dtype="string"),
            "timeframe": _pd.Series(dtype="string"),
            "level_type": _pd.Series(dtype="string"),
            "direction": _pd.Series(dtype="string"),
            "constituent_count": _pd.Series(dtype="int64"),
            "price_min": _pd.Series(dtype="float64"),
            "price_max": _pd.Series(dtype="float64"),
            "price_avg": _pd.Series(dtype="float64"),
            "swing_idx_first": _pd.Series(dtype="int64"),
            "swing_idx_last": _pd.Series(dtype="int64"),
            "formed_ts_ns": _pd.Series(dtype="int64"),
            "is_smooth": _pd.array([], dtype="boolean"),
            "state": _pd.Series(dtype="string"),
            "state_history_json": _pd.Series(dtype="string"),
            "swept_ts_ns": _pd.array([], dtype="Int64"),
            "swept_by_bar_close": _pd.array([], dtype="boolean"),
        }
    )


def _eq_method_scan_closed_bars_batch(
    self: EqualLevelsDetector,
    pools_batch: _pd.DataFrame,
    arrays: dict[str, _Any],
    **config_overrides: _Any,
) -> _pd.DataFrame:
    """Batch backend per ``docs/m2/pda_vectorization_contract.md`` §4.12.

    Greedy single-pass clustering after per-type price sort; pairwise
    ``min_gap_bars`` filter; ACTIVE → SWEPT advancement on first wick beyond
    the cluster band.
    """
    cfg = self._config
    price_tolerance = float(config_overrides.get("price_tolerance", cfg.price_tolerance))
    min_gap_bars = int(config_overrides.get("min_gap_bars", cfg.min_gap_bars))
    min_count = int(config_overrides.get("min_constituent_count", cfg.min_constituent_count))
    smooth_tol = float(config_overrides.get("smooth_tolerance", cfg.smooth_tolerance))

    if pools_batch.empty:
        return _eq_empty_df()

    high_a = _np.asarray(arrays["high"], dtype=_np.float64)
    low_a = _np.asarray(arrays["low"], dtype=_np.float64)
    close_a = _np.asarray(arrays["close"], dtype=_np.float64)
    ts_ns_a = _np.asarray(arrays["ts_utc_ns"], dtype=_np.int64)
    n = int(ts_ns_a.shape[0])
    symbol = str(arrays["symbol"])
    timeframe_s = str(arrays["timeframe"])

    rows: list[dict[str, _Any]] = []

    def _cluster(pool_type: str, level_type: str, direction: str) -> None:
        subset = pools_batch[pools_batch["pool_type"] == pool_type]
        if subset.empty or len(subset) < min_count:
            return
        sorted_subset = subset.sort_values("price").reset_index(drop=True)
        # Greedy run: extend if price - cluster_first_price <= tolerance.
        prices = sorted_subset["price"].to_numpy(dtype=_np.float64)
        idxs = sorted_subset["swing_idx"].to_numpy(dtype=_np.int64)
        ts_arr = sorted_subset["swing_ts_ns"].to_numpy(dtype=_np.int64)
        m = len(prices)
        run_start = 0
        for k in range(1, m + 1):
            if k < m and (prices[k] - prices[run_start]) <= price_tolerance:
                continue
            cluster_idxs = list(range(run_start, k))
            run_start = k
            if len(cluster_idxs) < min_count:
                continue
            # Pairwise min_gap_bars on swing_idx.
            cidxs = idxs[cluster_idxs]
            ok = True
            for a in range(len(cidxs)):
                for b in range(a + 1, len(cidxs)):
                    if abs(int(cidxs[a]) - int(cidxs[b])) < min_gap_bars:
                        ok = False
                        break
                if not ok:
                    break
            if not ok:
                continue

            cluster_prices = prices[cluster_idxs]
            cluster_ts = ts_arr[cluster_idxs]
            price_min = float(cluster_prices.min())
            price_max = float(cluster_prices.max())
            price_avg = float(cluster_prices.mean())
            spread = price_max - price_min
            is_smooth = spread <= smooth_tol
            # Sort by swing_idx for time anchor.
            order = _np.argsort(cidxs)
            sorted_idxs = cidxs[order]
            sorted_ts = cluster_ts[order]
            formed_ts = int(sorted_ts[-1])

            # State propagation: SWEPT after swing_idx_last.
            state = "active"
            history: list[tuple[str, int]] = [(state, formed_ts)]
            swept_ts: int | None = None
            swept_by_close: bool | None = None
            last_swing_idx = int(sorted_idxs[-1])
            for j in range(last_swing_idx + 1, n):
                if level_type == "eqh":
                    if float(high_a[j]) > price_max:
                        swept_ts = int(ts_ns_a[j])
                        swept_by_close = bool(float(close_a[j]) > price_max)
                        state = "swept"
                        history.append((state, swept_ts))
                        break
                else:
                    if float(low_a[j]) < price_min:
                        swept_ts = int(ts_ns_a[j])
                        swept_by_close = bool(float(close_a[j]) < price_min)
                        state = "swept"
                        history.append((state, swept_ts))
                        break

            rows.append(
                {
                    "symbol": symbol,
                    "timeframe": timeframe_s,
                    "level_type": level_type,
                    "direction": direction,
                    "constituent_count": len(cluster_idxs),
                    "price_min": price_min,
                    "price_max": price_max,
                    "price_avg": price_avg,
                    "swing_idx_first": int(sorted_idxs[0]),
                    "swing_idx_last": last_swing_idx,
                    "formed_ts_ns": formed_ts,
                    "is_smooth": is_smooth,
                    "state": state,
                    "state_history_json": _json.dumps(history),
                    "swept_ts_ns": swept_ts,
                    "swept_by_bar_close": swept_by_close,
                }
            )

    _cluster("bsl", "eqh", "bullish")
    _cluster("ssl", "eql", "bearish")

    if not rows:
        return _eq_empty_df()

    df = _pd.DataFrame(rows)
    df = df.sort_values("formed_ts_ns").reset_index(drop=True)
    df = df.astype(
        {
            "symbol": "string",
            "timeframe": "string",
            "level_type": "string",
            "direction": "string",
            "constituent_count": "int64",
            "price_min": "float64",
            "price_max": "float64",
            "price_avg": "float64",
            "swing_idx_first": "int64",
            "swing_idx_last": "int64",
            "formed_ts_ns": "int64",
            "state": "string",
            "state_history_json": "string",
        }
    )
    df["is_smooth"] = _pd.array([r["is_smooth"] for r in rows], dtype="boolean")
    df["swept_ts_ns"] = _pd.array([r["swept_ts_ns"] for r in rows], dtype="Int64")
    df["swept_by_bar_close"] = _pd.array(
        [r["swept_by_bar_close"] for r in rows], dtype="boolean"
    )
    return df


EqualLevelsDetector.scan_closed_bars_batch = _eq_method_scan_closed_bars_batch  # type: ignore[attr-defined]
