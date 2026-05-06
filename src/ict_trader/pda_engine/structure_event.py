"""Structure Event Detector (MSS + BOS) — Pine→Python from LuxAlgo ICT Concepts.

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
**Sprint 1.A.4 (Decision #26 / ADR-005,2026-04-29):MSS + BOS combined detector**

LuxAlgo Pine emits MSS and BOS from the **same** swing close-through trigger,
distinguishing by maintaining a directional state variable ``dir``:

```pine
// pseudocode of Pine's MSS/BOS emission (line ~340-380 region)
if close > top.y and not top.crossed
    top.crossed := true
    if dir < 1
        // bearish or neutral was prior; this is a REVERSAL → MSS
        emit_mss_bullish(top.y, top.x)
        dir := 1
    else
        // bullish was prior; this is CONTINUATION → BOS
        emit_bos_bullish(top.y, top.x)
        // dir stays 1
// mirror for bearish (close < btm.y)
```

**Translation rules**:
    - Reuses ``_swings.detect_swings()`` (same Pine function as OB detector)
    - Maintains ``dir`` state across the bar series (-1 / 0 / +1)
    - On each swing close-through, emit ``StructureEvent``:
        - event_type = MSS if reverses prior_dir, else BOS
        - direction = BULLISH (close > swing_high) or BEARISH (close < swing_low)
    - Tracks crossed swings with ``set[int]`` of swing indices (Pine
      ``top.crossed := true`` semantics)

**Backfill APIs**(per Decision #019-r1 + conflicts.md #036):

    backfill_ob_formation_type(obs, events) — for each OB whose
        displacement_bar_ts matches an event's trigger_bar_ts, set
        formation_type=REVERSAL (MSS) or CONTINUATION (BOS).

    backfill_breaker_mss_confirmed(breakers, events, lookback_bars) — for each
        Breaker, look back ``lookback_bars`` from formed_ts; mss_confirmed=True
        if any MSS event in window with matching direction (Bullish breaker /
        support → look for bullish MSS; Bearish breaker / resistance → bearish MSS).

Not in this module:
    - sweep detection (Phase 4 LiquiditySweepDetector — backfills prior_liquidity_swept)
    - displacement ATR-multiple (Phase 4 Displacement detector backfill)
    - HTF / killzone flags (Phase 5/7 backfill)
    - event emission to Redis (Phase 5 SOP wraps)
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from ..data_pipeline.models import Candle
from ._swings import detect_swings, find_active_swings
from .base import PDAInputError
from .models import (
    BreakerBlock,
    FVGDirection,
    OBFormationType,
    OrderBlock,
    StructureEvent,
    StructureEventState,
    StructureEventType,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class StructureEventConfig:
    """Detector parameters.

    - swing_length: Pine `length=10` default (shared with OB detector;
      keeping it identical avoids divergent swing identification across
      detectors that Phase 5 Confluence will compose).
    - breaker_mss_lookback_bars: bars to look back from a Breaker's formed_ts
      when checking for a confirming MSS (default 20, ICT canonical typical
      LTF lookback).
    """

    swing_length: int = 10
    breaker_mss_lookback_bars: int = 20


# ---------------------------------------------------------------------------
# Detector
# ---------------------------------------------------------------------------


class StructureEventDetector:
    """Combined MSS + BOS detector via LuxAlgo swing close-through + dir state.

    Pipeline:
        1. Detect swings (shared with OB detector via _swings module)
        2. Walk bars chronologically maintaining ``dir`` state (-1 / 0 / +1)
        3. On each uncrossed swing close-through, emit StructureEvent with
           event_type=MSS|BOS based on whether direction reverses or continues
        4. Update dir to the new direction
    """

    def __init__(self, config: StructureEventConfig | None = None) -> None:
        self._config = config or StructureEventConfig()

    # ---- public ---------------------------------------------------------

    def scan_closed_bars(self, bars: list[Candle]) -> list[StructureEvent]:
        if not bars:
            return []
        _assert_single_series(bars)

        swings_high, swings_low = detect_swings(bars, self._config.swing_length)
        crossed: set[int] = set()
        dir_state: int = 0  # Pine `dir` variable: -1 / 0 / +1

        events: list[StructureEvent] = []
        for i in range(1, len(bars)):
            cur = bars[i]

            # Bullish trigger: close > most recent uncrossed swing high.
            for swing in find_active_swings(swings_high, i, crossed):
                if cur.close > swing.price:
                    crossed.add(swing.idx)
                    new_dir = 1
                    event_type = (
                        StructureEventType.MSS if dir_state != new_dir else StructureEventType.BOS
                    )
                    events.append(
                        StructureEvent(
                            symbol=cur.symbol,
                            timeframe=cur.timeframe,
                            event_type=event_type,
                            direction=FVGDirection.BULLISH,
                            swing_idx=swing.idx,
                            swing_price=swing.price,
                            swing_ts=bars[swing.idx].ts_utc,
                            trigger_bar_ts=cur.ts_utc,
                            trigger_bar_close=cur.close,
                            prior_dir=dir_state,
                            new_dir=new_dir,
                            state=StructureEventState.DETECTED,
                            state_history=[(StructureEventState.DETECTED, cur.ts_utc)],
                        )
                    )
                    dir_state = new_dir
                    break  # one event per direction per bar

            # Bearish trigger: close < most recent uncrossed swing low.
            for swing in find_active_swings(swings_low, i, crossed):
                if cur.close < swing.price:
                    crossed.add(swing.idx)
                    new_dir = -1
                    event_type = (
                        StructureEventType.MSS if dir_state != new_dir else StructureEventType.BOS
                    )
                    events.append(
                        StructureEvent(
                            symbol=cur.symbol,
                            timeframe=cur.timeframe,
                            event_type=event_type,
                            direction=FVGDirection.BEARISH,
                            swing_idx=swing.idx,
                            swing_price=swing.price,
                            swing_ts=bars[swing.idx].ts_utc,
                            trigger_bar_ts=cur.ts_utc,
                            trigger_bar_close=cur.close,
                            prior_dir=dir_state,
                            new_dir=new_dir,
                            state=StructureEventState.DETECTED,
                            state_history=[(StructureEventState.DETECTED, cur.ts_utc)],
                        )
                    )
                    dir_state = new_dir
                    break

        return events


# ---------------------------------------------------------------------------
# Backfill APIs
# ---------------------------------------------------------------------------


def backfill_ob_formation_type(
    obs: list[OrderBlock], events: list[StructureEvent]
) -> list[OrderBlock]:
    """Set ``OrderBlock.formation_type`` per Decision #019-r1.

    For each OB, locate the StructureEvent with matching ``trigger_bar_ts``
    (the same close-through that triggered the OB emission) and the same
    direction. MSS context → REVERSAL OB; BOS context → CONTINUATION OB.

    Returns a new list of OrderBlocks (model_copy with formation_type set);
    does not mutate inputs. OBs with no matching event keep ``UNCLASSIFIED``.
    """
    by_ts_dir: dict[tuple[object, FVGDirection], StructureEvent] = {}
    for ev in events:
        by_ts_dir[(ev.trigger_bar_ts, ev.direction)] = ev

    out: list[OrderBlock] = []
    for ob in obs:
        match = by_ts_dir.get((ob.displacement_bar_ts, ob.direction))
        if match is None:
            out.append(ob)
            continue
        formation = (
            OBFormationType.REVERSAL
            if match.event_type == StructureEventType.MSS
            else OBFormationType.CONTINUATION
        )
        out.append(ob.model_copy(update={"formation_type": formation}))
    return out


def backfill_breaker_mss_confirmed(
    breakers: list[BreakerBlock],
    events: list[StructureEvent],
    bars: list[Candle],
    lookback_bars: int = 20,
) -> list[BreakerBlock]:
    """Set ``BreakerBlock.mss_confirmed`` per conflicts.md #036.

    For each Breaker, scan structure events with matching direction whose
    trigger_bar_ts falls within ``lookback_bars`` of the Breaker's ``formed_ts``.
    If any such event is MSS, ``mss_confirmed=True``; otherwise False.

    Direction matching follows Breaker role-flip semantics:
        - Bullish breaker (support) needs bullish MSS upstream
        - Bearish breaker (resistance) needs bearish MSS upstream

    Returns a new list of BreakerBlocks; does not mutate inputs.
    """
    if not breakers:
        return []

    ts_index = {b.ts_utc: i for i, b in enumerate(bars)}

    out: list[BreakerBlock] = []
    for br in breakers:
        formed_idx = ts_index.get(br.formed_ts)
        if formed_idx is None:
            out.append(br)
            continue
        window_start_idx = max(0, formed_idx - lookback_bars)
        confirmed = False
        for ev in events:
            if ev.direction != br.direction:
                continue
            if ev.event_type != StructureEventType.MSS:
                continue
            ev_idx = ts_index.get(ev.trigger_bar_ts)
            if ev_idx is None:
                continue
            if window_start_idx <= ev_idx <= formed_idx:
                confirmed = True
                break
        out.append(br.model_copy(update={"mss_confirmed": confirmed}))
    return out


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
# Batch backend (M2 Stream B / INN-EXEC-B1b — append-only per spec §4.7)
# ---------------------------------------------------------------------------

import json as _json  # noqa: E402
from typing import Any as _Any  # noqa: E402

import numpy as _np  # noqa: E402
import pandas as _pd  # type: ignore[import-untyped]  # noqa: E402

from ..numerical import find_swing_points as _find_swing_points  # noqa: E402


def _se_empty_df() -> _pd.DataFrame:
    return _pd.DataFrame(
        {
            "symbol": _pd.Series(dtype="string"),
            "timeframe": _pd.Series(dtype="string"),
            "event_type": _pd.Series(dtype="string"),
            "direction": _pd.Series(dtype="string"),
            "swing_idx": _pd.Series(dtype="int64"),
            "swing_price": _pd.Series(dtype="float64"),
            "swing_ts_ns": _pd.Series(dtype="int64"),
            "trigger_bar_ts_ns": _pd.Series(dtype="int64"),
            "trigger_bar_close": _pd.Series(dtype="float64"),
            "prior_dir": _pd.Series(dtype="int64"),
            "new_dir": _pd.Series(dtype="int64"),
            "state": _pd.Series(dtype="string"),
            "state_history_json": _pd.Series(dtype="string"),
        }
    )


def _se_method_scan_closed_bars_batch(
    self: StructureEventDetector,
    arrays: dict[str, _Any],
    **config_overrides: _Any,
) -> _pd.DataFrame:
    """Batch backend per ``docs/m2/pda_vectorization_contract.md`` §4.7.

    Walks bars chronologically with a directional ``dir`` state (-1 / 0 / +1)
    matching streaming Pine line ~340-380; emits MSS on direction reversal,
    BOS on continuation. Same swings as OrderBlock detector via shared
    ``find_swing_points``.
    """
    cfg = self._config
    swing_length = int(config_overrides.get("swing_length", cfg.swing_length))

    high_a = _np.asarray(arrays["high"], dtype=_np.float64)
    low_a = _np.asarray(arrays["low"], dtype=_np.float64)
    close_a = _np.asarray(arrays["close"], dtype=_np.float64)
    ts_ns_a = _np.asarray(arrays["ts_utc_ns"], dtype=_np.int64)
    n = int(high_a.shape[0])
    if n == 0:
        return _se_empty_df()
    symbol = str(arrays["symbol"])
    timeframe_s = str(arrays["timeframe"])

    sh_idx, sl_idx = _find_swing_points(high_a, low_a, swing_length)
    if sh_idx.size == 0 and sl_idx.size == 0:
        return _se_empty_df()

    sh_list = sh_idx.tolist()
    sl_list = sl_idx.tolist()
    crossed: set[int] = set()
    dir_state = 0

    rows: list[dict[str, _Any]] = []
    for i in range(1, n):
        c = float(close_a[i])

        # Bullish trigger.
        for s in reversed(sh_list):
            if s >= i or s in crossed:
                continue
            sprice = float(high_a[s])
            if c > sprice:
                crossed.add(s)
                new_dir = 1
                event_type = "mss" if dir_state != new_dir else "bos"
                rows.append(
                    {
                        "symbol": symbol,
                        "timeframe": timeframe_s,
                        "event_type": event_type,
                        "direction": "bullish",
                        "swing_idx": int(s),
                        "swing_price": sprice,
                        "swing_ts_ns": int(ts_ns_a[s]),
                        "trigger_bar_ts_ns": int(ts_ns_a[i]),
                        "trigger_bar_close": c,
                        "prior_dir": dir_state,
                        "new_dir": new_dir,
                        "state": "detected",
                        "state_history_json": _json.dumps([("detected", int(ts_ns_a[i]))]),
                    }
                )
                dir_state = new_dir
                break

        # Bearish trigger.
        for s in reversed(sl_list):
            if s >= i or s in crossed:
                continue
            sprice = float(low_a[s])
            if c < sprice:
                crossed.add(s)
                new_dir = -1
                event_type = "mss" if dir_state != new_dir else "bos"
                rows.append(
                    {
                        "symbol": symbol,
                        "timeframe": timeframe_s,
                        "event_type": event_type,
                        "direction": "bearish",
                        "swing_idx": int(s),
                        "swing_price": sprice,
                        "swing_ts_ns": int(ts_ns_a[s]),
                        "trigger_bar_ts_ns": int(ts_ns_a[i]),
                        "trigger_bar_close": c,
                        "prior_dir": dir_state,
                        "new_dir": new_dir,
                        "state": "detected",
                        "state_history_json": _json.dumps([("detected", int(ts_ns_a[i]))]),
                    }
                )
                dir_state = new_dir
                break

    if not rows:
        return _se_empty_df()

    df = _pd.DataFrame(rows)
    df = df.astype(
        {
            "symbol": "string",
            "timeframe": "string",
            "event_type": "string",
            "direction": "string",
            "swing_idx": "int64",
            "swing_price": "float64",
            "swing_ts_ns": "int64",
            "trigger_bar_ts_ns": "int64",
            "trigger_bar_close": "float64",
            "prior_dir": "int64",
            "new_dir": "int64",
            "state": "string",
            "state_history_json": "string",
        }
    )
    return df


StructureEventDetector.scan_closed_bars_batch = _se_method_scan_closed_bars_batch  # type: ignore[attr-defined]
