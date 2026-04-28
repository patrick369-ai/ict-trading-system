"""Opening Gap Detector — NWOG (New Week Opening Gap) + NDOG (New Day Opening Gap).

Per knowledge/concepts/gap/{nwog,ndog}.yaml §identification + atom_minimalism rule:
    Detection: gap between consecutive bars whose ts_utc difference exceeds
    a session-break threshold. Classify NWOG vs NDOG by gap duration:
        gap >= 24h → NWOG (Fri ~17:00 ET → Sun 18:00 ET)
        else       → NDOG (e.g., 17:00 ET → 18:00 ET daily)

This detector is **not** a Pine→Python translation — calendar-based gap
detection is straightforward and not present in LuxAlgo ICT Concepts. License:
project default (no LuxAlgo derivative).

Atom minimalism (Patrick lock):
    - 1:1 (prev_close, next_open) pair → 1 OpeningGap entity
    - 2-state machine ACTIVE → FILLED only (yaml retention/expiry deferred)
    - quality flags via filled_by_bar_close (richer test info)
    - retention lifecycle (NWOG ~5w / NDOG ~5d) deferred to Phase 5+ Confluence

Detection rules:
    1. Iterate over consecutive bar pairs (i, i+1)
    2. Compute Δt = bars[i+1].ts_utc - bars[i].ts_utc
    3. If Δt > min_gap_seconds (default = 30 minutes), session break detected
    4. If Δt >= 24h → NWOG, else → NDOG
    5. Emit OpeningGap if prev_close != next_open (zero-gap not a PDA)

State advancement:
    For each emitted gap, walk subsequent bars; on first bar whose price
    range overlaps [bottom, top]: FILLED, with filled_by_bar_close indicating
    whether bar.close also inside the zone.

Not in this module:
    - retention / expiry tracking (Phase 5+ adds aging window)
    - HTF / killzone / at_htf_pda flags (Phase 5/7 backfill)
    - "rocket fuel" semantics (yaml notes — engine layer)
    - Event Horizon (yaml NWOG §key_levels, between adjacent NWOGs)
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from ..data_pipeline.models import Candle
from .base import PDAInputError
from .models import (
    FVGDirection,
    OpeningGap,
    OpeningGapState,
    OpeningGapType,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class OpeningGapConfig:
    """Detector parameters.

    - min_gap_seconds: minimum bar-interval gap to consider a session break
      (default 30 minutes). Smaller gaps are intra-session and ignored.
    - nwog_threshold_seconds: gaps >= this are NWOG (weekend-spanning).
      Default 24h. Holidays may produce >24h weekday gaps too — treated as
      NWOG-like in v0; Phase 5+ can refine via ET-day-of-week classification.
    """

    min_gap_seconds: int = 30 * 60  # 30 minutes
    nwog_threshold_seconds: int = 24 * 60 * 60  # 24 hours


# ---------------------------------------------------------------------------
# Detector
# ---------------------------------------------------------------------------


class OpeningGapDetector:
    """NWOG + NDOG detector via consecutive-bar timestamp gap detection."""

    def __init__(self, config: OpeningGapConfig | None = None) -> None:
        self._config = config or OpeningGapConfig()

    # ---- public ---------------------------------------------------------

    def scan_closed_bars(self, bars: list[Candle]) -> list[OpeningGap]:
        if len(bars) < 2:
            return []
        _assert_single_series(bars)

        gaps: list[OpeningGap] = []
        for i in range(len(bars) - 1):
            prev_bar = bars[i]
            next_bar = bars[i + 1]
            delta_seconds = (next_bar.ts_utc - prev_bar.ts_utc).total_seconds()
            if delta_seconds <= self._config.min_gap_seconds:
                continue  # intra-session; no break

            if prev_bar.close == next_bar.open:
                continue  # session break but zero-gap → not a PDA

            gap_type = (
                OpeningGapType.NWOG
                if delta_seconds >= self._config.nwog_threshold_seconds
                else OpeningGapType.NDOG
            )
            direction = (
                FVGDirection.BULLISH if next_bar.open > prev_bar.close else FVGDirection.BEARISH
            )
            top = max(prev_bar.close, next_bar.open)
            bottom = min(prev_bar.close, next_bar.open)

            gap = OpeningGap(
                symbol=prev_bar.symbol,
                timeframe=prev_bar.timeframe,
                gap_type=gap_type,
                direction=direction,
                prev_close_ts=prev_bar.ts_utc,
                prev_close_price=prev_bar.close,
                next_open_ts=next_bar.ts_utc,
                next_open_price=next_bar.open,
                top=top,
                bottom=bottom,
                state=OpeningGapState.ACTIVE,
                state_history=[(OpeningGapState.ACTIVE, next_bar.ts_utc)],
            )
            # Fill check skips bars[i+1] (the gap-creating bar itself); a fill
            # is by definition a *subsequent* retest, not the bar that opened
            # the gap. Start from bars[i+2].
            gap = self._advance_to_filled(gap, bars, start_idx=i + 2)
            gaps.append(gap)

        return gaps

    # ---- internals ------------------------------------------------------

    def _advance_to_filled(
        self, gap: OpeningGap, bars: list[Candle], *, start_idx: int
    ) -> OpeningGap:
        """First bar from start_idx onward whose price range overlaps [bottom, top]."""
        for j in range(start_idx, len(bars)):
            bar = bars[j]
            if bar.low <= gap.top and bar.high >= gap.bottom:
                body_inside = gap.bottom <= bar.close <= gap.top
                return gap.transition(
                    OpeningGapState.FILLED,
                    bar.ts_utc,
                    filled_ts=bar.ts_utc,
                    filled_by_bar_close=body_inside,
                )
        return gap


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
