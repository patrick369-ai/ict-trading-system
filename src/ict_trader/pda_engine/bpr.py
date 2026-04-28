"""BPR Detector — Balanced Price Range via bullish FVG ∩ bearish FVG overlap.

Per knowledge/concepts/gap/bpr.yaml §formation_conditions:
    BPR forms wherever a bullish FVG (BISI) and a bearish FVG (SIBI) have a
    geometrically positive overlap. The overlap zone is a high-probability
    reaction region (yaml §usage).

Atom minimalism (Patrick lock — `feedback_atom_minimalism` memory):
    - 1:1 (bullish_fvg, bearish_fvg) pair → 1 BPR entity (no aggregation)
    - 2-state machine ACTIVE → TESTED only (yaml validated/broken deferred)
    - direction-agnostic (BPR is a zone, not a directional setup)
    - BPR_4_CANDLE micro variant deferred to a future detector

This detector composes over upstream FVG entities — the geometry is pure
overlap arithmetic, no Pine source needed (BPR not in LuxAlgo ICT Concepts
indicator). License: project default (no LuxAlgo derivative).

Test semantics:
    TESTED triggers on the first bar whose price range overlaps [bottom, top]:
        bar.low <= bpr.top AND bar.high >= bpr.bottom
    test_body_inside quality flag:
        True if bpr.bottom <= bar.close <= bpr.top (body stayed in zone — clean)
        False otherwise (body pierced through — potential failure context)

Not in this module:
    - BPR_4_CANDLE 4-candle micro overlap variant (deferred)
    - IFVG ∩ FVG composition (deferred — IFVG support in future iteration)
    - HTF / killzone / at_htf_pda flags (Phase 5/7 backfill)
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from ..data_pipeline.models import Candle
from .base import PDAInputError
from .models import BPR, FVG, BPRState, FVGDirection

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class BPRConfig:
    """Detector parameters.

    No tunable thresholds — BPR formation is pure geometric overlap of two
    parent FVGs (Decision #21 emit-gate principle: identification is
    geometry/structure only).
    """


# ---------------------------------------------------------------------------
# Detector
# ---------------------------------------------------------------------------


class BPRDetector:
    """Compose BPR entities over upstream FVG output.

    Pipeline:
        1. Partition FVGs into bullish / bearish lists
        2. For each (bullish, bearish) pair:
            - Compute overlap top = min(b.top, b2.top), bottom = max(b.bottom, b2.bottom)
            - If top > bottom → emit BPR
        3. Walk subsequent bars after BPR.formed_ts: ACTIVE → TESTED on first
           bar overlap with [bottom, top].
    """

    def __init__(self, config: BPRConfig | None = None) -> None:
        self._config = config or BPRConfig()

    # ---- public ---------------------------------------------------------

    def scan_closed_bars(self, fvgs: list[FVG], bars: list[Candle]) -> list[BPR]:
        """Emit BPRs from FVG list; advance TESTED state over the bar series.

        Args:
            fvgs: completed FVG entities (e.g. from FVGDetector.scan_closed_bars)
            bars: closed bars (must share a single symbol/timeframe — invariant
                  delegated to upstream FVG detector; minimal check here).
        """
        if not fvgs:
            return []
        if not bars:
            # If no bars, we can still emit BPRs in ACTIVE state; tested
            # check requires bars. Return ACTIVE-only entities.
            return self._compose_bprs(fvgs, advance_state=False, bars=[])
        _assert_single_series(bars)

        return self._compose_bprs(fvgs, advance_state=True, bars=bars)

    # ---- internals ------------------------------------------------------

    def _compose_bprs(
        self, fvgs: list[FVG], *, advance_state: bool, bars: list[Candle]
    ) -> list[BPR]:
        bullish = [f for f in fvgs if f.direction == FVGDirection.BULLISH]
        bearish = [f for f in fvgs if f.direction == FVGDirection.BEARISH]

        out: list[BPR] = []
        for bull in bullish:
            for bear in bearish:
                top = min(bull.top, bear.top)
                bottom = max(bull.bottom, bear.bottom)
                if top <= bottom:
                    continue  # no positive overlap
                bpr = BPR(
                    symbol=bull.symbol,
                    timeframe=bull.timeframe,
                    parent_bullish_fvg_id=bull.id,
                    parent_bearish_fvg_id=bear.id,
                    top=top,
                    bottom=bottom,
                    formed_ts=max(bull.right_ts, bear.right_ts),
                    state=BPRState.ACTIVE,
                    state_history=[(BPRState.ACTIVE, max(bull.right_ts, bear.right_ts))],
                )
                if advance_state:
                    bpr = self._advance_to_tested(bpr, bars)
                out.append(bpr)

        # Deterministic ordering by formation timestamp.
        out.sort(key=lambda b: b.formed_ts)
        return out

    def _advance_to_tested(self, bpr: BPR, bars: list[Candle]) -> BPR:
        """First bar after formed_ts whose price range overlaps [bottom, top] → TESTED."""
        formed_idx = _bar_index_after(bars, bpr.formed_ts)
        if formed_idx is None:
            return bpr
        for j in range(formed_idx, len(bars)):
            bar = bars[j]
            # Bar's price range overlaps BPR zone.
            if bar.low <= bpr.top and bar.high >= bpr.bottom:
                body_inside = bpr.bottom <= bar.close <= bpr.top
                return bpr.transition(
                    BPRState.TESTED,
                    bar.ts_utc,
                    tested_ts=bar.ts_utc,
                    test_body_inside=body_inside,
                )
        return bpr


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _bar_index_after(bars: list[Candle], ts: object) -> int | None:
    """Return the index of the first bar with ts_utc strictly after ``ts``."""
    for idx, b in enumerate(bars):
        if b.ts_utc > ts:  # type: ignore[operator]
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
