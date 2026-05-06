"""Breaker Block Detector — Pine→Python translation from LuxAlgo ICT Concepts.

Pine source URL: https://www.tradingview.com/v/ib4uqBJx/
Pine author:     © LuxAlgo (Pine Wizard)
Pine license:    CC BY-NC-SA 4.0
                 https://creativecommons.org/licenses/by-nc-sa/4.0/

This Python translation is **derivative work** under CC BY-NC-SA 4.0:
- BY (Attribution):    LuxAlgo authored the original Pine logic
- NC (Non-Commercial): For Patrick's personal quant trading system only;
                       NOT for commercial sale / SaaS / public distribution
- SA (Share-Alike):    This Python file is also CC BY-NC-SA 4.0

If this project ever pivots to commercial use, this file MUST be rewritten
(find alternative Pine source under MIT/Apache/MPL or write from-scratch).

------------------------------------------------------------------------------
**Sprint 1.A.3 (Decision #26 / ADR-005,2026-04-29):Breaker via OB.breaker**

LuxAlgo Pine treats Breaker as **OB-derived**, not as an independent detector.
When a Bullish OB body-closes through its bottom, Pine flips
``element.breaker := true`` and the same price zone now acts as resistance
(role flip). Mirror for Bearish OB.

**Pine source pattern**(Pine line ~810,bullish OB consumption):

```pine
if min(close, open) < element.btm  // body-close drops below OB bottom
    element.breaker := true
    element.broken_at := bar_index
```

**Translation strategy**:
    1. Run OrderBlockDetector on bars (LuxAlgo single-K OB identification).
    2. For every OB that ended in OBState.BROKEN, emit a BreakerBlock at the
       BROKEN transition timestamp.
    3. BreakerBlock geometry inherits parent OB top/bottom; direction is
       OPPOSITE of parent OB (role flip).
    4. Continue advancing BreakerState over remaining bars (FORMED → TESTED
       → VALIDATED / INVALIDATED).

**Direction convention** (per breaker_block.yaml roles + LuxAlgo Pine):

    | Parent OB direction | Breaker direction | Breaker role  |
    |---------------------|-------------------|---------------|
    | BULLISH (support)   | BEARISH           | resistance(-BB)|
    | BEARISH (resistance)| BULLISH           | support (+BB) |

**Divergence from breaker_block.yaml ICT canonical**:

The yaml defines Breaker formation via sweep + MSS confluence at swing
breach (5-step sequence). LuxAlgo Pine simplifies this to "broken OB =
breaker". Until Sprint 1.A.4 MSS detector is online, the
``mss_confirmed`` quality flag stays None (= unknown). Phase 4 MSS
detector backfills it. This deviation is logged in conflicts.md #036
(LuxAlgo Breaker simplification vs ICT canonical).

Not in this module:
    - sweep + MSS confluence validation (Phase 4 backfill)
    - HTF / killzone flags (Phase 5/7 backfill)
    - INVERSION_BREAKER spawn (tier2 deferred)
    - event emission (Phase 5 SOP wraps)
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from decimal import Decimal

from ..data_pipeline.models import Candle
from .base import PDAInputError
from .models import (
    BreakerBlock,
    BreakerState,
    FVGDirection,
    OBState,
    OrderBlock,
)
from .order_block import OrderBlockConfig, OrderBlockDetector

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class BreakerConfig:
    """Breaker detector parameters.

    - ob_config: forwarded to internal OrderBlockDetector (LuxAlgo defaults)
    - validation_pct_of_size: travel past ce required to validate
      (FORMED→VALIDATED or TESTED→VALIDATED). Default 0.5 (50% of breaker
      size), matching OB state machine convention (Decision #25 retained).
    """

    ob_config: OrderBlockConfig | None = None
    validation_pct_of_size: Decimal = Decimal("0.5")


# ---------------------------------------------------------------------------
# Detector
# ---------------------------------------------------------------------------


class BreakerDetector:
    """Derive BreakerBlocks from OrderBlockDetector output.

    Pipeline:
        1. Run OrderBlockDetector on bars
        2. For each OB ending in BROKEN, emit BreakerBlock at BROKEN ts
        3. Advance BreakerState over bars after the BROKEN ts
    """

    def __init__(self, config: BreakerConfig | None = None) -> None:
        self._config = config or BreakerConfig()
        self._ob_detector = OrderBlockDetector(config=self._config.ob_config)

    # ---- public ---------------------------------------------------------

    def scan_closed_bars(self, bars: list[Candle]) -> list[BreakerBlock]:
        if not bars:
            return []
        _assert_single_series(bars)

        obs = self._ob_detector.scan_closed_bars(bars)
        return self.derive_from_obs(obs, bars)

    def derive_from_obs(self, obs: list[OrderBlock], bars: list[Candle]) -> list[BreakerBlock]:
        """Derive BreakerBlocks from a list of completed OBs + the bar series.

        Caller is expected to have already run OrderBlockDetector (or to be
        supplying OBs from an upstream source). This split makes the detector
        easier to test and re-usable in pipelines that already have OBs.
        """
        if not obs:
            return []

        breakers: list[BreakerBlock] = []
        for ob in obs:
            if ob.state != OBState.BROKEN:
                continue
            broken_ts = _broken_ts(ob)
            if broken_ts is None:
                logger.warning(
                    "OB %s in BROKEN state but no BROKEN entry in state_history; skipping",
                    ob.id,
                )
                continue
            breaker = _emit_breaker(ob, broken_ts)
            broken_idx = _bar_index_at(bars, broken_ts)
            if broken_idx is None:
                breakers.append(breaker)
                continue
            current = breaker
            for j in range(broken_idx + 1, len(bars)):
                current = self._advance_state(current, bars[j])
                if current.state in {BreakerState.VALIDATED, BreakerState.INVALIDATED}:
                    break
            breakers.append(current)
        return breakers

    # ---- state machine --------------------------------------------------

    def _advance_state(self, br: BreakerBlock, bar: Candle) -> BreakerBlock:
        """Breaker state machine.

        Transitions:
            FORMED → TESTED        (price wick re-enters [bottom, top])
            FORMED → INVALIDATED   (close-through opposite side, rare)
            TESTED → VALIDATED     (close past ce by 50% size in breaker direction)
            TESTED → INVALIDATED   (close-through opposite side)

        "Close-through opposite side" semantics:
            - Bullish breaker (acts as support): close < bottom = INVALIDATED
            - Bearish breaker (acts as resistance): close > top = INVALIDATED

        "Close past ce by 50% size" (validation):
            - Bullish breaker: close ≥ ce + 0.5 * size (i.e., close ≥ top)
            - Bearish breaker: close ≤ ce - 0.5 * size (i.e., close ≤ bottom)
        """
        if br.state in {BreakerState.VALIDATED, BreakerState.INVALIDATED}:
            return br

        # 1. INVALIDATED check (close-through opposite side).
        if br.direction == FVGDirection.BULLISH:
            invalidated = bar.close < br.bottom
        else:
            invalidated = bar.close > br.top
        if invalidated:
            return br.transition(BreakerState.INVALIDATED, bar.ts_utc)

        # 2. FORMED → TESTED — wick enters breaker zone.
        if br.state == BreakerState.FORMED and bar.low <= br.top and bar.high >= br.bottom:
            return br.transition(BreakerState.TESTED, bar.ts_utc)

        # 3. TESTED → VALIDATED — close past ce by validation_pct.
        if br.state == BreakerState.TESTED:
            travelled = (
                bar.close - br.ce if br.direction == FVGDirection.BULLISH else br.ce - bar.close
            )
            threshold = br.size * self._config.validation_pct_of_size
            if travelled >= threshold:
                return br.transition(BreakerState.VALIDATED, bar.ts_utc)

        return br


# ---------------------------------------------------------------------------
# Emit / helpers
# ---------------------------------------------------------------------------


def _emit_breaker(ob: OrderBlock, broken_ts: object) -> BreakerBlock:
    """Build BreakerBlock from a BROKEN OB.

    Direction flip: parent OB BULLISH → BEARISH breaker (was support, now
    resistance) and vice versa. Geometry inherits OB top/bottom unchanged.
    """
    inverted_direction = (
        FVGDirection.BEARISH if ob.direction == FVGDirection.BULLISH else FVGDirection.BULLISH
    )

    from datetime import datetime

    if not isinstance(broken_ts, datetime):
        raise TypeError(f"broken_ts must be datetime, got {type(broken_ts).__name__}")

    return BreakerBlock(
        parent_ob_id=ob.id,
        symbol=ob.symbol,
        timeframe=ob.timeframe,
        direction=inverted_direction,
        top=ob.high,
        bottom=ob.low,
        formed_ts=broken_ts,
        parent_ob_displacement_id=ob.displacement_id,
        state=BreakerState.FORMED,
        state_history=[(BreakerState.FORMED, broken_ts)],
        # Quality flags — Phase 4/5/7 backfill, except parent stop-hunt carry-over.
        parent_had_stop_hunt=ob.had_stop_hunt_through_ob,
    )


def _broken_ts(ob: OrderBlock) -> object | None:
    """Find the timestamp at which OB transitioned to BROKEN state."""
    for state, ts in ob.state_history:
        if state == OBState.BROKEN:
            return ts
    return None


def _bar_index_at(bars: list[Candle], ts: object) -> int | None:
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


# ---------------------------------------------------------------------------
# Batch backend (M2 Stream B / INN-EXEC-B1b — append-only per spec §4.5)
# ---------------------------------------------------------------------------

import json as _json  # noqa: E402
from typing import Any as _Any  # noqa: E402

import numpy as _np  # noqa: E402
import pandas as _pd  # type: ignore[import-untyped]  # noqa: E402


def _br_empty_df() -> _pd.DataFrame:
    return _pd.DataFrame(
        {
            "symbol": _pd.Series(dtype="string"),
            "timeframe": _pd.Series(dtype="string"),
            "direction": _pd.Series(dtype="string"),
            "parent_ob_anchor_ts_ns": _pd.Series(dtype="int64"),
            "top": _pd.Series(dtype="float64"),
            "bottom": _pd.Series(dtype="float64"),
            "formed_ts_ns": _pd.Series(dtype="int64"),
            "state": _pd.Series(dtype="string"),
            "state_history_json": _pd.Series(dtype="string"),
            "parent_had_stop_hunt": _pd.array([], dtype="boolean"),
            "mss_confirmed": _pd.array([], dtype="boolean"),
        }
    )


def _br_method_scan_closed_bars_batch(
    self: BreakerDetector,
    obs_batch: _pd.DataFrame,
    arrays: dict[str, _Any],
    **config_overrides: _Any,
) -> _pd.DataFrame:
    """Batch backend per ``docs/m2/pda_vectorization_contract.md`` §4.5.

    Filters OBs ending in ``broken`` state; emits a flipped-direction
    BreakerBlock per OB and propagates state machine
    (FORMED → TESTED → VALIDATED / INVALIDATED) over subsequent bars.
    """
    cfg = self._config
    validation_pct = float(
        config_overrides.get("validation_pct_of_size", cfg.validation_pct_of_size)
    )

    if obs_batch.empty:
        return _br_empty_df()

    broken = obs_batch[obs_batch["state"] == "broken"]
    if broken.empty:
        return _br_empty_df()

    high_a = _np.asarray(arrays["high"], dtype=_np.float64)
    low_a = _np.asarray(arrays["low"], dtype=_np.float64)
    close_a = _np.asarray(arrays["close"], dtype=_np.float64)
    ts_ns_a = _np.asarray(arrays["ts_utc_ns"], dtype=_np.int64)
    n = int(ts_ns_a.shape[0])
    symbol = str(arrays["symbol"])
    timeframe_s = str(arrays["timeframe"])

    rows: list[dict[str, _Any]] = []
    for _, ob in broken.iterrows():
        history_str = str(ob["state_history_json"])
        try:
            ob_history = _json.loads(history_str)
        except (TypeError, ValueError):
            continue
        broken_ts: int | None = None
        for label, ts_val in ob_history:
            if label == "broken":
                broken_ts = int(ts_val)
                break
        if broken_ts is None:
            continue

        # Flip direction.
        direction = "bearish" if str(ob["direction"]) == "bullish" else "bullish"
        top = float(ob["top"])
        bottom = float(ob["bottom"])
        ce = (top + bottom) / 2.0
        size = top - bottom

        state = "formed"
        history: list[tuple[str, int]] = [(state, broken_ts)]

        # Find broken_ts index in bars; advance from idx+1.
        match = _np.where(ts_ns_a == broken_ts)[0]
        if match.size:
            start = int(match[0]) + 1
            for j in range(start, n):
                c = float(close_a[j])
                h = float(high_a[j])
                low = float(low_a[j])
                ts_ns = int(ts_ns_a[j])

                invalidated = c < bottom if direction == "bullish" else c > top
                if invalidated:
                    state = "invalidated"
                    history.append((state, ts_ns))
                    break

                if state == "formed" and low <= top and h >= bottom:
                    state = "tested"
                    history.append((state, ts_ns))
                    continue

                if state == "tested":
                    travelled = c - ce if direction == "bullish" else ce - c
                    if travelled >= size * validation_pct:
                        state = "validated"
                        history.append((state, ts_ns))
                        break

        had_sh_raw = ob.get("had_stop_hunt_through_ob", False)
        had_sh = bool(had_sh_raw) if had_sh_raw is not None and not _pd.isna(had_sh_raw) else False
        rows.append(
            {
                "symbol": symbol,
                "timeframe": timeframe_s,
                "direction": direction,
                "parent_ob_anchor_ts_ns": int(ob["anchor_ts_ns"]),
                "top": top,
                "bottom": bottom,
                "formed_ts_ns": broken_ts,
                "state": state,
                "state_history_json": _json.dumps(history),
                "parent_had_stop_hunt": had_sh,
                "mss_confirmed": None,
            }
        )

    if not rows:
        return _br_empty_df()

    df = _pd.DataFrame(rows)
    df = df.astype(
        {
            "symbol": "string",
            "timeframe": "string",
            "direction": "string",
            "parent_ob_anchor_ts_ns": "int64",
            "top": "float64",
            "bottom": "float64",
            "formed_ts_ns": "int64",
            "state": "string",
            "state_history_json": "string",
        }
    )
    df["parent_had_stop_hunt"] = _pd.array(
        [r["parent_had_stop_hunt"] for r in rows], dtype="boolean"
    )
    df["mss_confirmed"] = _pd.array([None] * len(rows), dtype="boolean")
    return df


BreakerDetector.scan_closed_bars_batch = _br_method_scan_closed_bars_batch  # type: ignore[attr-defined]
