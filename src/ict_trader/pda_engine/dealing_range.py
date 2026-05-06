"""DealingRange Detector — swing-anchored Premium/Discount basis interval.

Per knowledge/concepts/key_level/dealing_range.yaml + premium_discount.yaml.
This detector is **not** a Pine→Python translation — Premium/Discount geometry
is straightforward arithmetic over swing pairs (50% midpoint partition).
Reuses ``_swings.detect_swings`` for swing identification (shared with
OB / Structure / OTE / Liquidity detectors); license: project default.

Atom minimalism (Patrick lock):
    - 1:1 (leg_start_swing, leg_end_swing) opposite-direction pair → 1
      DealingRange (mirrors OTEZone's leg-pairing rule)
    - 2-state machine ACTIVE → BROKEN only
    - Distinct from OTEZone: OTE is a 62-79% Fib retracement entry zone;
      DealingRange is the FULL [low, high] interval partitioned into
      premium / equilibrium / discount halves (PD basis / LocationScore
      quadrant input).

Detection algorithm:
    1. detect_swings → (swings_high, swings_low)
    2. Merge into a single time-ordered list
    3. For each consecutive opposite-type pair (prev, cur):
        - prev=swing_low, cur=swing_high → BULLISH range, formed at cur.ts
        - prev=swing_high, cur=swing_low → BEARISH range, formed at cur.ts
    4. Build the three embedded PremiumDiscountZones (premium / equilibrium
       / discount) from range_high / range_low / equilibrium_band_pct.
    5. Walk subsequent bars after the later swing:
        - close > range_high → BROKEN, broken_side = BULLISH (premium expansion)
        - close < range_low  → BROKEN, broken_side = BEARISH (discount expansion)

Quality flag inputs:
    - equilibrium_band_pct (default 0.05) → drives the EQ neutral band width;
      yaml's ``eq_neutral_zone_ticks`` (default 5) is the tick-based
      counterpart not exposed here (this detector is symbol-agnostic and
      stays on the fractional form).

Not in this module:
    - HTF / killzone / at_htf_pda flags (Phase 5/7 backfill)
    - yaml's ``rebalance`` substate (deferred to Confluence Engine)
    - IPDA 20-day variant (parameter-only divergence; same detector applies)
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from decimal import Decimal

from ..data_pipeline.models import Candle
from ..market_structure.models import PriceZone
from ._swings import SwingPoint, detect_swings
from .base import PDAInputError
from .models import (
    DealingRange,
    DealingRangeQuadrant,
    DealingRangeState,
    FVGDirection,
    PremiumDiscountZone,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DealingRangeConfig:
    """Detector parameters.

    - swing_length: Pine ``length=10`` default (shared with OB / OTE / Structure
      via _swings; keeping identical avoids divergent swing sets).
    - equilibrium_band_pct: half-width of the EQ neutral band as a fraction
      of range size (default 0.05 ⇒ ±5% around the 50% midpoint). Per
      premium_discount.yaml ``eq_neutral_zone_ticks`` (default 5 ticks)
      and dealing_range.yaml notes — this detector standardises on the
      fractional form to stay symbol-agnostic.
    """

    swing_length: int = 10
    equilibrium_band_pct: Decimal = Decimal("0.05")


# ---------------------------------------------------------------------------
# Detector
# ---------------------------------------------------------------------------


class DealingRangeDetector:
    """Compute Dealing Ranges from consecutive opposite-direction swing pairs.

    1 DealingRange per directional leg (1:1 with consecutive swing-low →
    swing-high pairs and vice versa). State machine ACTIVE → BROKEN follows
    streaming semantics; close past either swing extreme transitions to
    BROKEN with ``broken_side`` populated.
    """

    def __init__(self, config: DealingRangeConfig | None = None) -> None:
        self._config = config or DealingRangeConfig()
        if (
            self._config.equilibrium_band_pct <= Decimal("0")
            or self._config.equilibrium_band_pct >= Decimal("0.5")
        ):
            raise ValueError(
                f"equilibrium_band_pct ({self._config.equilibrium_band_pct}) "
                f"must be in (0, 0.5)"
            )

    # ---- public ---------------------------------------------------------

    def scan_closed_bars(self, bars: list[Candle]) -> list[DealingRange]:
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

        ranges: list[DealingRange] = []
        for i in range(1, len(merged)):
            prev_swing, prev_is_high = merged[i - 1]
            cur_swing, cur_is_high = merged[i]
            if prev_is_high == cur_is_high:
                continue  # same-direction; no leg between same-type swings
            if cur_is_high:
                # bullish leg: prev=low, cur=high
                dr = self._build_bullish_range(prev_swing, cur_swing, bars)
            else:
                # bearish leg: prev=high, cur=low
                dr = self._build_bearish_range(prev_swing, cur_swing, bars)
            if dr is not None:
                ranges.append(dr)

        ranges.sort(key=lambda r: r.formed_ts)
        return ranges

    # ---- internals ------------------------------------------------------

    def _build_bullish_range(
        self, leg_start: SwingPoint, leg_end: SwingPoint, bars: list[Candle]
    ) -> DealingRange | None:
        """leg_start = swing low (range_low), leg_end = swing high (range_high)."""
        return self._build_range(
            range_high=leg_end.price,
            range_high_idx=leg_end.idx,
            range_low=leg_start.price,
            range_low_idx=leg_start.idx,
            direction=FVGDirection.BULLISH,
            formed_idx=leg_end.idx,
            bars=bars,
        )

    def _build_bearish_range(
        self, leg_start: SwingPoint, leg_end: SwingPoint, bars: list[Candle]
    ) -> DealingRange | None:
        """leg_start = swing high (range_high), leg_end = swing low (range_low)."""
        return self._build_range(
            range_high=leg_start.price,
            range_high_idx=leg_start.idx,
            range_low=leg_end.price,
            range_low_idx=leg_end.idx,
            direction=FVGDirection.BEARISH,
            formed_idx=leg_end.idx,
            bars=bars,
        )

    def _build_range(
        self,
        *,
        range_high: Decimal,
        range_high_idx: int,
        range_low: Decimal,
        range_low_idx: int,
        direction: FVGDirection,
        formed_idx: int,
        bars: list[Candle],
    ) -> DealingRange | None:
        if range_high <= range_low:
            return None
        size = range_high - range_low
        equilibrium = (range_high + range_low) / Decimal(2)
        band_half = self._config.equilibrium_band_pct * size
        eq_top = equilibrium + band_half
        eq_bottom = equilibrium - band_half

        premium_zone = PremiumDiscountZone(
            quadrant=DealingRangeQuadrant.PREMIUM,
            price_zone=PriceZone(top=range_high, bottom=equilibrium, ce=None),
        )
        discount_zone = PremiumDiscountZone(
            quadrant=DealingRangeQuadrant.DISCOUNT,
            price_zone=PriceZone(top=equilibrium, bottom=range_low, ce=None),
        )
        equilibrium_zone = PremiumDiscountZone(
            quadrant=DealingRangeQuadrant.EQUILIBRIUM,
            price_zone=PriceZone(top=eq_top, bottom=eq_bottom, ce=equilibrium),
        )

        formed_bar = bars[formed_idx]
        dealing_range = DealingRange(
            symbol=formed_bar.symbol,
            timeframe=formed_bar.timeframe,
            direction=direction,
            range_high_swing_idx=range_high_idx,
            range_high_swing_ts=bars[range_high_idx].ts_utc,
            range_low_swing_idx=range_low_idx,
            range_low_swing_ts=bars[range_low_idx].ts_utc,
            price_zone=PriceZone(top=range_high, bottom=range_low, ce=equilibrium),
            equilibrium_band_pct=self._config.equilibrium_band_pct,
            premium_zone=premium_zone,
            discount_zone=discount_zone,
            equilibrium_zone=equilibrium_zone,
            formed_ts=formed_bar.ts_utc,
            state=DealingRangeState.ACTIVE,
            state_history=[(DealingRangeState.ACTIVE, formed_bar.ts_utc)],
        )
        return self._advance_to_broken(dealing_range, bars, formed_idx)

    def _advance_to_broken(
        self, dealing_range: DealingRange, bars: list[Candle], formed_idx: int
    ) -> DealingRange:
        """Walk bars after the later swing. Close past either extreme → BROKEN.

        BULLISH side break (close > range_high) takes precedence on equal-bar
        ties — the higher band is checked first per yaml premium_expansion
        precedence; deterministic regardless of which side the bar wicks
        further toward.
        """
        for j in range(formed_idx + 1, len(bars)):
            bar = bars[j]
            if bar.close > dealing_range.range_high:
                return dealing_range.transition(
                    DealingRangeState.BROKEN,
                    bar.ts_utc,
                    broken_side=FVGDirection.BULLISH,
                )
            if bar.close < dealing_range.range_low:
                return dealing_range.transition(
                    DealingRangeState.BROKEN,
                    bar.ts_utc,
                    broken_side=FVGDirection.BEARISH,
                )
        return dealing_range


# ---------------------------------------------------------------------------
# Backfill utility — quadrant classification of a price within a range
# ---------------------------------------------------------------------------


def backfill_pdz_quadrant(price: Decimal, dealing_range: DealingRange) -> DealingRangeQuadrant:
    """Classify ``price`` into PREMIUM / EQUILIBRIUM / DISCOUNT for a DealingRange.

    Per premium_discount.yaml position_check + the EQ neutral-band convention:
        ratio = (price - range_low) / (range_high - range_low)
        |ratio - 0.5| <= equilibrium_band_pct  → EQUILIBRIUM
        ratio > 0.5 + equilibrium_band_pct     → PREMIUM (incl. above range_high)
        ratio < 0.5 - equilibrium_band_pct     → DISCOUNT (incl. below range_low)

    Prices outside [range_low, range_high] still classify by which side of
    the equilibrium they sit on — the DealingRange entity itself separately
    tracks BROKEN state via ``state`` / ``broken_side`` (this helper does
    NOT mutate range state; it is read-only).

    Args:
        price: the price level under test.
        dealing_range: DealingRange entity (any state). Range geometry is
            read from ``range_high`` / ``range_low`` / ``equilibrium_band_pct``.

    Returns:
        DealingRangeQuadrant value (PREMIUM / EQUILIBRIUM / DISCOUNT).

    Raises:
        ValueError: if ``dealing_range`` is degenerate (range_high == range_low),
            which is impossible for a model-validated DealingRange but defended
            here for robustness against externally constructed callers.
    """
    size = dealing_range.range_high - dealing_range.range_low
    if size <= Decimal("0"):
        raise ValueError(
            f"DealingRange has non-positive size "
            f"(range_high={dealing_range.range_high}, range_low={dealing_range.range_low})"
        )
    ratio = (price - dealing_range.range_low) / size
    band = dealing_range.equilibrium_band_pct
    deviation = ratio - Decimal("0.5")
    if abs(deviation) <= band:
        return DealingRangeQuadrant.EQUILIBRIUM
    if deviation > band:
        return DealingRangeQuadrant.PREMIUM
    return DealingRangeQuadrant.DISCOUNT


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
