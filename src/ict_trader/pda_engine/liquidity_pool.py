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


# ---------------------------------------------------------------------------
# Batch backend (M2 Stream B / INN-EXEC-B1b — append-only per spec §4.11)
# ---------------------------------------------------------------------------

import json as _json  # noqa: E402
from typing import Any as _Any  # noqa: E402

import numpy as _np  # noqa: E402
import pandas as _pd  # type: ignore[import-untyped]  # noqa: E402

from ..numerical import find_swing_points as _find_swing_points  # noqa: E402


def _lp_empty_df() -> _pd.DataFrame:
    return _pd.DataFrame(
        {
            "symbol": _pd.Series(dtype="string"),
            "timeframe": _pd.Series(dtype="string"),
            "pool_type": _pd.Series(dtype="string"),
            "direction": _pd.Series(dtype="string"),
            "swing_idx": _pd.Series(dtype="int64"),
            "swing_ts_ns": _pd.Series(dtype="int64"),
            "price": _pd.Series(dtype="float64"),
            "state": _pd.Series(dtype="string"),
            "state_history_json": _pd.Series(dtype="string"),
            "swept_ts_ns": _pd.array([], dtype="Int64"),
            "swept_by_bar_close": _pd.array([], dtype="boolean"),
        }
    )


def _lp_method_scan_closed_bars_batch(
    self: LiquidityPoolDetector,
    arrays: dict[str, _Any],
    **config_overrides: _Any,
) -> _pd.DataFrame:
    """Batch backend per ``docs/m2/pda_vectorization_contract.md`` §4.11.

    1:1 swing → pool mapping; ACTIVE → SWEPT on first wick crossing.
    """
    cfg = self._config
    swing_length = int(config_overrides.get("swing_length", cfg.swing_length))

    high_a = _np.asarray(arrays["high"], dtype=_np.float64)
    low_a = _np.asarray(arrays["low"], dtype=_np.float64)
    close_a = _np.asarray(arrays["close"], dtype=_np.float64)
    ts_ns_a = _np.asarray(arrays["ts_utc_ns"], dtype=_np.int64)
    n = int(high_a.shape[0])
    if n == 0:
        return _lp_empty_df()
    symbol = str(arrays["symbol"])
    timeframe_s = str(arrays["timeframe"])

    sh_idx, sl_idx = _find_swing_points(high_a, low_a, swing_length)
    if sh_idx.size == 0 and sl_idx.size == 0:
        return _lp_empty_df()

    rows: list[dict[str, _Any]] = []

    def _walk_swept(
        pool_type: str, direction: str, idx: int, price: float
    ) -> dict[str, _Any]:
        formed_ts = int(ts_ns_a[idx])
        state = "active"
        history: list[tuple[str, int]] = [(state, formed_ts)]
        swept_ts: int | None = None
        swept_by_close: bool | None = None
        for j in range(idx + 1, n):
            if pool_type == "bsl":
                if float(high_a[j]) > price:
                    swept_ts = int(ts_ns_a[j])
                    swept_by_close = bool(float(close_a[j]) > price)
                    state = "swept"
                    history.append((state, swept_ts))
                    break
            else:
                if float(low_a[j]) < price:
                    swept_ts = int(ts_ns_a[j])
                    swept_by_close = bool(float(close_a[j]) < price)
                    state = "swept"
                    history.append((state, swept_ts))
                    break
        return {
            "symbol": symbol,
            "timeframe": timeframe_s,
            "pool_type": pool_type,
            "direction": direction,
            "swing_idx": idx,
            "swing_ts_ns": formed_ts,
            "price": price,
            "state": state,
            "state_history_json": _json.dumps(history),
            "swept_ts_ns": swept_ts,
            "swept_by_bar_close": swept_by_close,
        }

    for s in sh_idx.tolist():
        rows.append(_walk_swept("bsl", "bullish", int(s), float(high_a[int(s)])))
    for s in sl_idx.tolist():
        rows.append(_walk_swept("ssl", "bearish", int(s), float(low_a[int(s)])))

    if not rows:
        return _lp_empty_df()

    df = _pd.DataFrame(rows)
    df = df.sort_values("swing_idx").reset_index(drop=True)
    df = df.astype(
        {
            "symbol": "string",
            "timeframe": "string",
            "pool_type": "string",
            "direction": "string",
            "swing_idx": "int64",
            "swing_ts_ns": "int64",
            "price": "float64",
            "state": "string",
            "state_history_json": "string",
        }
    )
    df["swept_ts_ns"] = _pd.array([r["swept_ts_ns"] for r in rows], dtype="Int64")
    df["swept_by_bar_close"] = _pd.array(
        [r["swept_by_bar_close"] for r in rows], dtype="boolean"
    )
    # Re-sort after astype since column order changed.
    df = df.sort_values("swing_idx").reset_index(drop=True)
    return df


LiquidityPoolDetector.scan_closed_bars_batch = _lp_method_scan_closed_bars_batch  # type: ignore[attr-defined]
