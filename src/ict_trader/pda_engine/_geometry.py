"""Shared geometric helpers for PDA detectors.

Phase 3 introduces these to avoid duplicating "close-through-anchor" logic
across DisplacementDetector / OrderBlockDetector / future MSS / CISD. Pure
functions, no state — each detector wraps these in its own state machine.
"""

from __future__ import annotations

from decimal import Decimal

from ..data_pipeline.models import Candle
from .models import FVGDirection


def crosses_candle_open(bar: Candle, anchor_open: Decimal, direction: FVGDirection) -> bool:
    """True when ``bar.close`` strictly crosses ``anchor_open`` per direction.

    Per Decision #23 (Patrick 2026-04-26) and conflicts.md #022 lock —
    this is the canonical Displacement geometric judgement, used by OB /
    MSS / CISD. Strict ``>`` / ``<`` (equality does not count, because it
    would mean price has not actually moved past the anchor).
    """
    if direction == FVGDirection.BULLISH:
        return bar.close > anchor_open
    return bar.close < anchor_open
