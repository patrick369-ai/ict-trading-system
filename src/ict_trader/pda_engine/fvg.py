"""FVG Detector + quality flag computation (Phase 2 PILOT).

Per docs/design/fvg_detector.md v3 §3.1-3.3:
    - Formation = pure 3-candle geometry
    - Displacement / HTF alignment / Killzone are quality *modifiers*, never
      rejection criteria (Patrick's 2026-04-24 YAML override)
    - State machine = ACTIVE / TESTED / MITIGATED / INVERTED
    - IFVG spawn is delegated to ifvg.py for separation of concerns

Not in this module:
    - event emission (Phase 5 SOP wraps)
    - Killzone / HTF bias filtering (Phase 4/7)
    - realtime streaming (Phase 5 wires `Aggregator.update_realtime` in)
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from decimal import Decimal

from ..data_pipeline.models import Candle, Timeframe
from .base import PDAInputError
from .models import FVG, FVGDirection, FVGState, FVGStrength

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Detector config
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FVGConfig:
    """FVG detector knobs. Defaults pulled from fair_value_gap.yaml parameters."""

    min_size_ticks: int = 1  # filter tiny FVGs
    min_body_ratio: Decimal = Decimal("0.5")  # doji filter
    atr_period: int = 14  # displacement proxy window
    displacement_multiplier: Decimal = Decimal("1.5")  # conflicts #022 locked


# ---------------------------------------------------------------------------
# Public detector
# ---------------------------------------------------------------------------


class FVGDetector:
    """Scans a closed-bar series and returns every geometric FVG + quality flags."""

    def __init__(self, tick_size: Decimal, config: FVGConfig | None = None) -> None:
        if tick_size <= 0:
            raise PDAInputError(f"tick_size must be positive, got {tick_size}")
        self._tick_size = tick_size
        self._config = config or FVGConfig()

    # ---- formation + state ----

    def scan_closed_bars(self, bars: list[Candle]) -> list[FVG]:
        """Per design doc v3 §3.1-3.2."""
        if not bars:
            return []
        _assert_single_series(bars)

        # ATR-14 incrementally (§3.3 has_displacement modifier).
        atrs = _compute_atr(bars, self._config.atr_period)

        # Pass 1: detect FVGs at each i (0 < i < len-1).
        raw_fvgs: list[FVG] = []
        for i in range(1, len(bars) - 1):
            fvg = self._try_form(bars, i, atrs[i])
            if fvg is not None:
                raw_fvgs.append(fvg)

        if not raw_fvgs:
            return []

        # Pass 2: advance state by walking subsequent bars over each FVG.
        # This is O(F * B_remaining) but both are small in practice.
        for fvg_idx, fvg in enumerate(raw_fvgs):
            mid_i = _bar_index_by_ts(bars, fvg.mid_ts)
            current = fvg
            for j in range(mid_i + 2, len(bars)):
                bar = bars[j]
                current = self._advance_state(current, bar)
                if current.state in {FVGState.INVERTED}:
                    break  # IFVG spawn handled by IFVGDetector — terminal here
            raw_fvgs[fvg_idx] = current

        return raw_fvgs

    # ---- formation helper ----

    def _try_form(self, bars: list[Candle], i: int, atr_i: Decimal | None) -> FVG | None:
        left, mid, right = bars[i - 1], bars[i], bars[i + 1]

        # Session-break filter (§3.1 #3) — excludes weekend / NWOG / NDOG.
        if _crosses_session_break(left, right, mid.timeframe):
            return None

        # Geometric check (§3.1).
        if left.high < right.low:
            direction = FVGDirection.BULLISH
            top, bottom = right.low, left.high
        elif left.low > right.high:
            direction = FVGDirection.BEARISH
            top, bottom = left.low, right.high
        else:
            return None

        # Min-size filter (§3.1 #1).
        if (top - bottom) < self._config.min_size_ticks * self._tick_size:
            return None

        # Doji filter (§3.1 #2).
        mid_body = abs(mid.close - mid.open)
        mid_range = mid.high - mid.low
        if mid_range == 0 or (mid_body / mid_range) < self._config.min_body_ratio:
            return None

        return FVG(
            symbol=mid.symbol,
            timeframe=mid.timeframe,
            direction=direction,
            left_ts=left.ts_utc,
            mid_ts=mid.ts_utc,
            right_ts=right.ts_utc,
            top=top,
            bottom=bottom,
            state=FVGState.ACTIVE,
            state_history=[(FVGState.ACTIVE, right.ts_utc)],
            strength=_classify_strength(left, mid, right),
            has_displacement=_displacement_flag(mid, atr_i, self._config.displacement_multiplier),
            htf_aligned=None,  # Phase 7 backfills
            in_killzone=None,  # Phase 5 backfills
        )

    # ---- state advance helper ----

    def _advance_state(self, fvg: FVG, bar: Candle) -> FVG:
        """Apply one closed bar to the FVG; no-op if terminal."""
        if fvg.state in {FVGState.INVERTED}:
            return fvg

        # 1. INVERTED check first (beats MITIGATED in a single bar).
        if _body_closes_through(bar, fvg):
            return fvg.transition(FVGState.INVERTED, bar.ts_utc)

        # 2. MITIGATED check — full fill touches the opposite edge.
        if _full_fill(bar, fvg):
            if fvg.state == FVGState.ACTIVE:
                return fvg.transition(FVGState.MITIGATED, bar.ts_utc)
            if fvg.state == FVGState.TESTED:
                return fvg.transition(FVGState.MITIGATED, bar.ts_utc)

        # 3. TESTED — touched but not fully filled, not inverted.
        if fvg.state == FVGState.ACTIVE and _touches_gap(bar, fvg):
            return fvg.transition(FVGState.TESTED, bar.ts_utc)

        return fvg


# ---------------------------------------------------------------------------
# Geometry primitives
# ---------------------------------------------------------------------------


def _touches_gap(bar: Candle, fvg: FVG) -> bool:
    """Bar wick enters [bottom, top] but does not cross the opposite edge."""
    return bar.low <= fvg.top and bar.high >= fvg.bottom


def _full_fill(bar: Candle, fvg: FVG) -> bool:
    """Wick touches the opposite edge (bullish: low ≤ bottom / bearish: high ≥ top)."""
    if fvg.direction == FVGDirection.BULLISH:
        return bar.low <= fvg.bottom
    return bar.high >= fvg.top


def _body_closes_through(bar: Candle, fvg: FVG) -> bool:
    """ICT rule per Patrick Q4 2026-04-25: close past the reverse edge.

    A bullish FVG inverts when a bar closes below the bottom edge. This
    captures the "实体填补并 displacement (close 突破)" definition —
    either a body fully past (small bar) or a large bar whose close
    makes it through to the reverse side. Wick alone does NOT trigger
    (wick excursion is a test, not acceptance).
    """
    if fvg.direction == FVGDirection.BULLISH:
        return bar.close < fvg.bottom
    return bar.close > fvg.top


# ---------------------------------------------------------------------------
# Quality modifiers
# ---------------------------------------------------------------------------


def _classify_strength(left: Candle, mid: Candle, right: Candle) -> FVGStrength:
    """Per YAML strength_grades (docs_extraction/ict_pd_arrays.md NEW)."""
    mid_body_top = max(mid.open, mid.close)
    mid_body_bottom = min(mid.open, mid.close)
    left_top = left.high
    left_bottom = left.low

    mid_in_left = (mid_body_top <= left_top) and (mid_body_bottom >= left_bottom)
    if mid_in_left:
        return FVGStrength.WEAK

    # Mid broke past left; check if right is inside mid.
    mid_top = mid.high
    mid_bottom = mid.low
    right_in_mid = (right.high <= mid_top) and (right.low >= mid_bottom)
    if right_in_mid:
        return FVGStrength.QUIETLY_STRONG

    return FVGStrength.EXCEPTIONAL


def _displacement_flag(mid: Candle, atr: Decimal | None, multiplier: Decimal) -> bool | None:
    """True when mid bar's range >= multiplier * ATR14. None when ATR unavailable."""
    if atr is None:
        return None
    return (mid.high - mid.low) >= (atr * multiplier)


def _compute_atr(bars: list[Candle], period: int) -> list[Decimal | None]:
    """Simple ATR — True Range rolling mean. Returns per-bar list aligned to input."""
    if len(bars) < period + 1:
        return [None] * len(bars)

    true_ranges: list[Decimal] = []
    prev_close: Decimal | None = None
    for bar in bars:
        if prev_close is None:
            tr = bar.high - bar.low
        else:
            tr = max(
                bar.high - bar.low,
                abs(bar.high - prev_close),
                abs(bar.low - prev_close),
            )
        true_ranges.append(tr)
        prev_close = bar.close

    atrs: list[Decimal | None] = [None] * len(bars)
    for i in range(period - 1, len(bars)):
        window = true_ranges[i - period + 1 : i + 1]
        atrs[i] = sum(window, Decimal(0)) / Decimal(period)
    return atrs


# ---------------------------------------------------------------------------
# Input invariants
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


def _bar_index_by_ts(bars: list[Candle], ts: object) -> int:
    for idx, b in enumerate(bars):
        if b.ts_utc == ts:
            return idx
    raise PDAInputError(f"ts {ts!r} not found in bars")


# ---------------------------------------------------------------------------
# Session-break (placeholder for Phase 5 Killzone / session engine)
# ---------------------------------------------------------------------------


def _crosses_session_break(left: Candle, right: Candle, tf: Timeframe) -> bool:
    """Heuristic gap across weekend / NWOG / NDOG detection.

    Strategy: if the gap between the left candle's close time and the right
    candle's open time exceeds 2 * tf.seconds(), a session break occurred
    (normally the gap is exactly tf.seconds()). This is approximate but
    sufficient to exclude weekend / overnight gaps from FVG formation.

    Phase 5 will replace this with session-engine-aware detection.
    """
    expected_gap = tf.seconds()
    actual_gap = int((right.ts_utc - left.ts_utc).total_seconds())
    return actual_gap > 2 * expected_gap
