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


# ---------------------------------------------------------------------------
# Batch backend (M2 Stream B / INN-EXEC-B1b — append-only per spec §4.8)
# ---------------------------------------------------------------------------

import json as _json  # noqa: E402
from typing import Any as _Any  # noqa: E402

import numpy as _np  # noqa: E402
import pandas as _pd  # type: ignore[import-untyped]  # noqa: E402


def _ls_empty_df() -> _pd.DataFrame:
    return _pd.DataFrame(
        {
            "symbol": _pd.Series(dtype="string"),
            "timeframe": _pd.Series(dtype="string"),
            "direction": _pd.Series(dtype="string"),
            "pool_swing_idx": _pd.Series(dtype="int64"),
            "pool_price": _pd.Series(dtype="float64"),
            "swept_ts_ns": _pd.Series(dtype="int64"),
            "swept_bar_high": _pd.Series(dtype="float64"),
            "swept_bar_low": _pd.Series(dtype="float64"),
            "state": _pd.Series(dtype="string"),
            "state_history_json": _pd.Series(dtype="string"),
            "had_reversal": _pd.array([], dtype="boolean"),
            "reversal_close_through_level": _pd.array([], dtype="boolean"),
            "reversal_bar_ts_ns": _pd.array([], dtype="Int64"),
            "swept_by_bar_close": _pd.array([], dtype="boolean"),
        }
    )


def _ls_method_scan_closed_bars_batch(
    self: LiquiditySweepDetector,
    pools_batch: _pd.DataFrame,
    arrays: dict[str, _Any],
    **config_overrides: _Any,
) -> _pd.DataFrame:
    """Batch backend per ``docs/m2/pda_vectorization_contract.md`` §4.8.

    Filters pools in ``swept`` state; classifies reversal vs continuation
    within ``reversal_window_bars`` (default 10).
    """
    cfg = self._config
    window = int(config_overrides.get("reversal_window_bars", cfg.reversal_window_bars))

    if pools_batch.empty:
        return _ls_empty_df()

    swept_pools = pools_batch[pools_batch["state"] == "swept"]
    if swept_pools.empty:
        return _ls_empty_df()

    high_a = _np.asarray(arrays["high"], dtype=_np.float64)
    low_a = _np.asarray(arrays["low"], dtype=_np.float64)
    close_a = _np.asarray(arrays["close"], dtype=_np.float64)
    ts_ns_a = _np.asarray(arrays["ts_utc_ns"], dtype=_np.int64)
    n = int(ts_ns_a.shape[0])
    symbol = str(arrays["symbol"])
    timeframe_s = str(arrays["timeframe"])

    rows: list[dict[str, _Any]] = []
    for _, p in swept_pools.iterrows():
        swept_ts_raw = p.get("swept_ts_ns")
        if swept_ts_raw is None or _pd.isna(swept_ts_raw):
            continue
        swept_ts = int(swept_ts_raw)
        match = _np.where(ts_ns_a == swept_ts)[0]
        if match.size == 0:
            high_v = float(p["price"])
            low_v = float(p["price"])
            swept_idx = -1
        else:
            swept_idx = int(match[0])
            high_v = float(high_a[swept_idx])
            low_v = float(low_a[swept_idx])

        direction = "bullish" if str(p["pool_type"]) == "bsl" else "bearish"
        pool_price = float(p["price"])
        had_reversal = False
        reversal_ts: int | None = None
        reversal_close_through = False

        if swept_idx >= 0:
            end_idx = min(swept_idx + window, n - 1)
            for j in range(swept_idx + 1, end_idx + 1):
                c = float(close_a[j])
                if direction == "bullish":
                    if c < pool_price:
                        had_reversal = True
                        reversal_ts = int(ts_ns_a[j])
                        reversal_close_through = True
                        break
                else:
                    if c > pool_price:
                        had_reversal = True
                        reversal_ts = int(ts_ns_a[j])
                        reversal_close_through = True
                        break
            classified_at = int(ts_ns_a[end_idx])
        else:
            classified_at = swept_ts

        history: list[tuple[str, int]] = [
            ("active", swept_ts),
            ("classified", classified_at),
        ]
        swept_by_close_raw = p.get("swept_by_bar_close")
        swept_by_close = (
            bool(swept_by_close_raw)
            if swept_by_close_raw is not None and not _pd.isna(swept_by_close_raw)
            else False
        )
        rows.append(
            {
                "symbol": symbol,
                "timeframe": timeframe_s,
                "direction": direction,
                "pool_swing_idx": int(p["swing_idx"]),
                "pool_price": pool_price,
                "swept_ts_ns": swept_ts,
                "swept_bar_high": high_v,
                "swept_bar_low": low_v,
                "state": "classified",
                "state_history_json": _json.dumps(history),
                "had_reversal": had_reversal,
                "reversal_close_through_level": reversal_close_through if had_reversal else False,
                "reversal_bar_ts_ns": reversal_ts,
                "swept_by_bar_close": swept_by_close,
            }
        )

    if not rows:
        return _ls_empty_df()

    df = _pd.DataFrame(rows)
    df = df.sort_values("swept_ts_ns").reset_index(drop=True)
    df = df.astype(
        {
            "symbol": "string",
            "timeframe": "string",
            "direction": "string",
            "pool_swing_idx": "int64",
            "pool_price": "float64",
            "swept_ts_ns": "int64",
            "swept_bar_high": "float64",
            "swept_bar_low": "float64",
            "state": "string",
            "state_history_json": "string",
        }
    )
    df["had_reversal"] = _pd.array([r["had_reversal"] for r in rows], dtype="boolean")
    df["reversal_close_through_level"] = _pd.array(
        [r["reversal_close_through_level"] for r in rows], dtype="boolean"
    )
    df["reversal_bar_ts_ns"] = _pd.array(
        [r["reversal_bar_ts_ns"] for r in rows], dtype="Int64"
    )
    df["swept_by_bar_close"] = _pd.array(
        [r["swept_by_bar_close"] for r in rows], dtype="boolean"
    )
    return df


LiquiditySweepDetector.scan_closed_bars_batch = _ls_method_scan_closed_bars_batch  # type: ignore[attr-defined]
