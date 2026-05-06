"""OTE Zone Detector — Optimal Trade Entry Fib retracement zone.

Per knowledge/concepts/key_level/ote_zone.yaml + Patrick fib_layers lock
(2026-04-29):
    emit_trigger:  ICT canonical 0.62 / 0.705 / 0.79 (NOT LuxAlgo's 6-tier set)
    visualization: 0.5 / 0.618 / 0.786 — chart overlay only, NOT in atom emit
    quality_flag:  above 0.5 (Premium/Discount equilibrium) — Phase 5+

This detector is **not** a Pine→Python translation — Fib retracement geometry
is straightforward arithmetic over swing pairs. Reuses ``_swings.detect_swings``
for swing identification (shared with OB / Structure / Liquidity detectors).
License: project default (no LuxAlgo derivative beyond shared swings module).

Atom minimalism (Patrick lock):
    - 1:1 (leg_start_swing, leg_end_swing) pair → 1 OTEZone
    - 2-state machine ACTIVE → ENTERED only
    - Invalidation handled in detector loop (no separate INVALIDATED state)
    - yaml's setup_pending / retracing / entry_window / validated subdivisions
      deferred to Phase 5+ Confluence

Detection algorithm:
    1. detect_swings → (swings_high, swings_low)
    2. Merge into a single time-ordered list
    3. For each consecutive pair (prev, cur):
        - prev=swing_low, cur=swing_high → bullish leg → bullish OTE for retest
        - prev=swing_high, cur=swing_low → bearish leg → bearish OTE for retest
    4. Compute Fib zone:
        bullish: top = leg_end - 0.62*size, bottom = leg_end - 0.79*size
        bearish: top = leg_end + 0.79*size, bottom = leg_end + 0.62*size
    5. Walk subsequent bars after leg_end:
        - If close past leg_start (extreme breach) → OTE invalidated, stop
        - If wick into [bottom, top] → ENTERED
            entered_at_sweet_spot = (bar.low <= sweet_spot <= bar.high)

Not in this module:
    - HTF / killzone / at_htf_pda flags (Phase 5/7 backfill)
    - LuxAlgo visualization Fibs (chart overlay layer)
    - Premium/Discount above-0.5 quality flag (Phase 5 Confluence)
    - Sweep + displacement preconditions (yaml §formation_conditions, deferred
      to Phase 5 SOP-level chain via quality flags on the bar context)
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from decimal import Decimal

from ..data_pipeline.models import Candle
from ._swings import SwingPoint, detect_swings
from .base import PDAInputError
from .models import (
    FVGDirection,
    OTEZone,
    OTEZoneState,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class OTEZoneConfig:
    """Detector parameters.

    - swing_length: Pine `length=10` default (shared with other detectors via
      _swings; keeping identical avoids divergent swing sets).
    - fib_top: Fib retracement defining the zone's "shallow" boundary
      (default 0.62, ICT canonical entry zone start).
    - fib_bottom: Fib retracement defining the zone's "deep" boundary
      (default 0.79, ICT canonical entry zone end).
    - fib_sweet_spot: cpm_01 authoritative sweet spot (default 0.705).
    """

    swing_length: int = 10
    fib_top: Decimal = Decimal("0.62")
    fib_bottom: Decimal = Decimal("0.79")
    fib_sweet_spot: Decimal = Decimal("0.705")


# ---------------------------------------------------------------------------
# Detector
# ---------------------------------------------------------------------------


class OTEZoneDetector:
    """Compute OTE zones from consecutive swing pairs (1 zone per directional leg)."""

    def __init__(self, config: OTEZoneConfig | None = None) -> None:
        self._config = config or OTEZoneConfig()

    # ---- public ---------------------------------------------------------

    def scan_closed_bars(self, bars: list[Candle]) -> list[OTEZone]:
        if not bars:
            return []
        _assert_single_series(bars)

        swings_high, swings_low = detect_swings(bars, self._config.swing_length)
        if not swings_high and not swings_low:
            return []

        # Merge swings sorted by idx ASC; classify each as high or low.
        merged: list[tuple[SwingPoint, bool]] = []
        for s in swings_high:
            merged.append((s, True))  # is_high
        for s in swings_low:
            merged.append((s, False))
        merged.sort(key=lambda pair: pair[0].idx)

        zones: list[OTEZone] = []
        for i in range(1, len(merged)):
            prev_swing, prev_is_high = merged[i - 1]
            cur_swing, cur_is_high = merged[i]
            if prev_is_high == cur_is_high:
                continue  # same-direction; no leg between same-type swings
            if cur_is_high:
                # bullish leg: prev=low, cur=high
                zone = self._build_bullish_zone(prev_swing, cur_swing, bars)
            else:
                # bearish leg: prev=high, cur=low
                zone = self._build_bearish_zone(prev_swing, cur_swing, bars)
            if zone is not None:
                zones.append(zone)

        zones.sort(key=lambda z: z.leg_end_ts)
        return zones

    # ---- internals ------------------------------------------------------

    def _build_bullish_zone(
        self, leg_start: SwingPoint, leg_end: SwingPoint, bars: list[Candle]
    ) -> OTEZone | None:
        leg_size = leg_end.price - leg_start.price
        if leg_size <= Decimal("0"):
            return None
        top = leg_end.price - self._config.fib_top * leg_size
        bottom = leg_end.price - self._config.fib_bottom * leg_size
        sweet = leg_end.price - self._config.fib_sweet_spot * leg_size
        zone = OTEZone(
            symbol=bars[leg_end.idx].symbol,
            timeframe=bars[leg_end.idx].timeframe,
            direction=FVGDirection.BULLISH,
            leg_start_swing_idx=leg_start.idx,
            leg_start_ts=bars[leg_start.idx].ts_utc,
            leg_start_price=leg_start.price,
            leg_end_swing_idx=leg_end.idx,
            leg_end_ts=bars[leg_end.idx].ts_utc,
            leg_end_price=leg_end.price,
            top=top,
            bottom=bottom,
            sweet_spot_price=sweet,
            state=OTEZoneState.ACTIVE,
            state_history=[(OTEZoneState.ACTIVE, bars[leg_end.idx].ts_utc)],
        )
        return self._advance_to_entered(zone, bars)

    def _build_bearish_zone(
        self, leg_start: SwingPoint, leg_end: SwingPoint, bars: list[Candle]
    ) -> OTEZone | None:
        leg_size = leg_start.price - leg_end.price
        if leg_size <= Decimal("0"):
            return None
        top = leg_end.price + self._config.fib_bottom * leg_size  # 79% retrace = highest of zone
        bottom = leg_end.price + self._config.fib_top * leg_size  # 62% retrace = lowest of zone
        sweet = leg_end.price + self._config.fib_sweet_spot * leg_size
        zone = OTEZone(
            symbol=bars[leg_end.idx].symbol,
            timeframe=bars[leg_end.idx].timeframe,
            direction=FVGDirection.BEARISH,
            leg_start_swing_idx=leg_start.idx,
            leg_start_ts=bars[leg_start.idx].ts_utc,
            leg_start_price=leg_start.price,
            leg_end_swing_idx=leg_end.idx,
            leg_end_ts=bars[leg_end.idx].ts_utc,
            leg_end_price=leg_end.price,
            top=top,
            bottom=bottom,
            sweet_spot_price=sweet,
            state=OTEZoneState.ACTIVE,
            state_history=[(OTEZoneState.ACTIVE, bars[leg_end.idx].ts_utc)],
        )
        return self._advance_to_entered(zone, bars)

    def _advance_to_entered(self, zone: OTEZone, bars: list[Candle]) -> OTEZone:
        """Walk bars after leg_end. If bar wicks into [bottom, top] → ENTERED.

        Stop early if invalidation occurs (close past leg_start swing extreme).
        """
        for j in range(zone.leg_end_swing_idx + 1, len(bars)):
            bar = bars[j]
            # Invalidation check first (close past swing extreme).
            if zone.direction == FVGDirection.BULLISH:
                if bar.close < zone.leg_start_price:
                    return zone  # invalidated; stays ACTIVE
            else:
                if bar.close > zone.leg_start_price:
                    return zone
            # Entry check: bar's price range overlaps the OTE zone.
            if bar.low <= zone.top and bar.high >= zone.bottom:
                # entered_at_sweet_spot = bar's range covers the sweet spot price
                at_sweet = bar.low <= zone.sweet_spot_price <= bar.high
                return zone.transition(
                    OTEZoneState.ENTERED,
                    bar.ts_utc,
                    entered_ts=bar.ts_utc,
                    entered_at_sweet_spot=at_sweet,
                )
        return zone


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
# Batch backend (M2 Stream B / INN-EXEC-B1b — append-only per spec §4.6)
# ---------------------------------------------------------------------------

import json as _json  # noqa: E402
from typing import Any as _Any  # noqa: E402

import numpy as _np  # noqa: E402
import pandas as _pd  # type: ignore[import-untyped]  # noqa: E402

from ..numerical import find_swing_points as _find_swing_points  # noqa: E402


def _ote_empty_df() -> _pd.DataFrame:
    return _pd.DataFrame(
        {
            "symbol": _pd.Series(dtype="string"),
            "timeframe": _pd.Series(dtype="string"),
            "direction": _pd.Series(dtype="string"),
            "leg_start_ts_ns": _pd.Series(dtype="int64"),
            "leg_end_ts_ns": _pd.Series(dtype="int64"),
            "leg_start_price": _pd.Series(dtype="float64"),
            "leg_end_price": _pd.Series(dtype="float64"),
            "top": _pd.Series(dtype="float64"),
            "bottom": _pd.Series(dtype="float64"),
            "sweet_spot_price": _pd.Series(dtype="float64"),
            "state": _pd.Series(dtype="string"),
            "state_history_json": _pd.Series(dtype="string"),
            "entered_ts_ns": _pd.array([], dtype="Int64"),
            "entered_at_sweet_spot": _pd.array([], dtype="boolean"),
        }
    )


def _ote_method_scan_closed_bars_batch(
    self: OTEZoneDetector,
    arrays: dict[str, _Any],
    **config_overrides: _Any,
) -> _pd.DataFrame:
    """Batch backend per ``docs/m2/pda_vectorization_contract.md`` §4.6.

    Generates one OTE zone per directional swing leg (1:1 with consecutive
    swing-low → swing-high pairs and vice versa). State machine
    ACTIVE → ENTERED follows streaming semantics; ``leg_start`` close-through
    invalidates without state transition.
    """
    cfg = self._config
    swing_length = int(config_overrides.get("swing_length", cfg.swing_length))
    fib_top = float(config_overrides.get("fib_top", cfg.fib_top))
    fib_bottom = float(config_overrides.get("fib_bottom", cfg.fib_bottom))
    fib_sweet = float(config_overrides.get("fib_sweet_spot", cfg.fib_sweet_spot))

    high_a = _np.asarray(arrays["high"], dtype=_np.float64)
    low_a = _np.asarray(arrays["low"], dtype=_np.float64)
    close_a = _np.asarray(arrays["close"], dtype=_np.float64)
    ts_ns_a = _np.asarray(arrays["ts_utc_ns"], dtype=_np.int64)
    n = int(high_a.shape[0])
    if n == 0:
        return _ote_empty_df()
    symbol = str(arrays["symbol"])
    timeframe_s = str(arrays["timeframe"])

    sh_idx, sl_idx = _find_swing_points(high_a, low_a, swing_length)
    if sh_idx.size == 0 and sl_idx.size == 0:
        return _ote_empty_df()

    # Merge: list of (idx, is_high)
    merged: list[tuple[int, bool]] = []
    for s in sh_idx.tolist():
        merged.append((int(s), True))
    for s in sl_idx.tolist():
        merged.append((int(s), False))
    merged.sort(key=lambda p: p[0])

    rows: list[dict[str, _Any]] = []
    for i in range(1, len(merged)):
        prev_idx, prev_hi = merged[i - 1]
        cur_idx, cur_hi = merged[i]
        if prev_hi == cur_hi:
            continue
        if cur_hi:
            # bullish leg: low → high
            leg_start_price = float(low_a[prev_idx])
            leg_end_price = float(high_a[cur_idx])
            leg_size = leg_end_price - leg_start_price
            if leg_size <= 0:
                continue
            top = leg_end_price - fib_top * leg_size
            bottom = leg_end_price - fib_bottom * leg_size
            sweet = leg_end_price - fib_sweet * leg_size
            direction = "bullish"
        else:
            leg_start_price = float(high_a[prev_idx])
            leg_end_price = float(low_a[cur_idx])
            leg_size = leg_start_price - leg_end_price
            if leg_size <= 0:
                continue
            top = leg_end_price + fib_bottom * leg_size
            bottom = leg_end_price + fib_top * leg_size
            sweet = leg_end_price + fib_sweet * leg_size
            direction = "bearish"

        leg_end_ts = int(ts_ns_a[cur_idx])
        state = "active"
        history: list[tuple[str, int]] = [(state, leg_end_ts)]
        entered_ts: int | None = None
        at_sweet: bool | None = None

        for j in range(cur_idx + 1, n):
            c = float(close_a[j])
            h = float(high_a[j])
            low = float(low_a[j])
            ts_ns = int(ts_ns_a[j])

            # Invalidation: close past leg_start price.
            if direction == "bullish":
                if c < leg_start_price:
                    break
            else:
                if c > leg_start_price:
                    break

            if low <= top and h >= bottom:
                entered_ts = ts_ns
                at_sweet = bool(low <= sweet <= h)
                state = "entered"
                history.append((state, ts_ns))
                break

        rows.append(
            {
                "symbol": symbol,
                "timeframe": timeframe_s,
                "direction": direction,
                "leg_start_ts_ns": int(ts_ns_a[prev_idx]),
                "leg_end_ts_ns": leg_end_ts,
                "leg_start_price": leg_start_price,
                "leg_end_price": leg_end_price,
                "top": top,
                "bottom": bottom,
                "sweet_spot_price": sweet,
                "state": state,
                "state_history_json": _json.dumps(history),
                "entered_ts_ns": entered_ts,
                "entered_at_sweet_spot": at_sweet,
            }
        )

    if not rows:
        return _ote_empty_df()

    df = _pd.DataFrame(rows)
    df = df.sort_values("leg_end_ts_ns").reset_index(drop=True)
    df = df.astype(
        {
            "symbol": "string",
            "timeframe": "string",
            "direction": "string",
            "leg_start_ts_ns": "int64",
            "leg_end_ts_ns": "int64",
            "leg_start_price": "float64",
            "leg_end_price": "float64",
            "top": "float64",
            "bottom": "float64",
            "sweet_spot_price": "float64",
            "state": "string",
            "state_history_json": "string",
        }
    )
    df["entered_ts_ns"] = _pd.array([r["entered_ts_ns"] for r in rows], dtype="Int64")
    df["entered_at_sweet_spot"] = _pd.array(
        [r["entered_at_sweet_spot"] for r in rows], dtype="boolean"
    )
    return df


OTEZoneDetector.scan_closed_bars_batch = _ote_method_scan_closed_bars_batch  # type: ignore[attr-defined]
