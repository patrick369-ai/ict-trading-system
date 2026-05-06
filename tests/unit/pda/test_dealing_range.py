"""DealingRange + Premium/Discount Zone unit tests — INN-165.

Per knowledge/concepts/key_level/dealing_range.yaml + premium_discount.yaml:
    state machine ACTIVE → BROKEN only (atom_minimalism)
    geometry:
        equilibrium = (range_high + range_low) / 2
        premium_zone     = [equilibrium,             range_high]
        discount_zone    = [range_low,               equilibrium]
        equilibrium_zone = [eq - band, eq + band]   (band = band_pct * size)
    backfill_pdz_quadrant(price, dr) classifies a price into one of three
        quadrants using ratio = (price - range_low) / size with the EQ neutral
        band (default 0.05 → ±5% around the 50% midpoint).

Distinct from OTEZone tests: OTE is a 62-79% Fib retracement entry zone;
DealingRange is the FULL [low, high] interval partitioned into halves.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from pydantic import ValidationError

from ict_trader.data_pipeline.models import Candle, Timeframe
from ict_trader.market_structure.models import PriceZone
from ict_trader.pda_engine import (
    DealingRange,
    DealingRangeConfig,
    DealingRangeDetector,
    DealingRangeQuadrant,
    DealingRangeState,
    FVGDirection,
    IllegalDealingRangeTransitionError,
    PDAInputError,
    PremiumDiscountZone,
    backfill_pdz_quadrant,
)

_T0 = datetime(2026, 4, 29, 13, 0, tzinfo=UTC)


def _bar(
    minute: int,
    o: str,
    h: str,
    low: str,
    c: str,
    tf: Timeframe = Timeframe.M5,
    symbol: str = "MNQ",
) -> Candle:
    return Candle(
        symbol=symbol,
        timeframe=tf,
        ts_utc=_T0 + timedelta(minutes=minute * 5),
        open=Decimal(o),
        high=Decimal(h),
        low=Decimal(low),
        close=Decimal(c),
        volume=Decimal("10"),
    )


def _det(
    swing_length: int = 3, band_pct: Decimal = Decimal("0.05")
) -> DealingRangeDetector:
    return DealingRangeDetector(
        config=DealingRangeConfig(swing_length=swing_length, equilibrium_band_pct=band_pct)
    )


def _bullish_leg() -> list[Candle]:
    """Bullish leg: swing_low at idx 7 (l=98) and swing_high at idx 10 (h=120).

    Reused from the OTE bullish-leg fixture — confirmed by detect_swings(length=3).
    """
    return [
        _bar(0, "115", "118", "115", "117"),
        _bar(1, "117", "118", "109", "112"),
        _bar(2, "112", "115", "111", "113"),
        _bar(3, "113", "115", "108", "109"),
        _bar(4, "109", "110", "100", "101"),
        _bar(5, "101", "102", "98", "99"),
        _bar(6, "99", "100", "98", "99"),
        _bar(7, "99", "104", "98", "103"),
        _bar(8, "103", "115", "102", "114"),
        _bar(9, "114", "120", "113", "119"),
        _bar(10, "119", "120", "117", "118"),
        _bar(11, "118", "119", "115", "116"),
        _bar(12, "116", "117", "108", "109"),
        _bar(13, "109", "110", "105", "106"),
        _bar(14, "106", "107", "103", "104"),
    ]


def _bullish_leg_then_break_up() -> list[Candle]:
    """Bullish leg with a later breakout above range_high (closes > 120)."""
    return [
        *_bullish_leg(),
        _bar(15, "104", "115", "103", "113"),
        _bar(16, "113", "120", "112", "118"),
        _bar(17, "118", "125", "117", "123"),  # close 123 > 120 → BROKEN bullish
        _bar(18, "123", "128", "122", "127"),
    ]


def _bullish_leg_then_break_down() -> list[Candle]:
    """Bullish leg with a later breakdown below range_low (closes < 98)."""
    return [
        *_bullish_leg(),
        _bar(15, "104", "105", "97", "97"),  # close 97 < 98 → BROKEN bearish
        _bar(16, "97", "98", "90", "92"),
    ]


# ---------------------------------------------------------------------------
# Detection — geometry
# ---------------------------------------------------------------------------


def test_t1_bullish_range_emits_after_low_to_high_leg() -> None:
    """After a confirmed swing-low → swing-high pair, a BULLISH DealingRange emits."""
    ranges = _det().scan_closed_bars(_bullish_leg())
    bullish = [r for r in ranges if r.direction == FVGDirection.BULLISH]
    assert bullish, "expected at least one bullish DealingRange"
    r = bullish[0]
    assert r.range_low == Decimal("98")
    assert r.range_high == Decimal("120")
    assert r.range_low_swing_idx < r.range_high_swing_idx


def test_t2_equilibrium_is_midpoint() -> None:
    """equilibrium = (range_high + range_low) / 2."""
    ranges = _det().scan_closed_bars(_bullish_leg())
    r = ranges[0]
    assert r.equilibrium == (r.range_high + r.range_low) / Decimal(2)
    assert r.ce == r.equilibrium  # CE alias


def test_t3_premium_zone_bounds() -> None:
    """Premium quadrant covers the upper half [equilibrium, range_high]."""
    r = _det().scan_closed_bars(_bullish_leg())[0]
    assert r.premium_zone.quadrant == DealingRangeQuadrant.PREMIUM
    assert r.premium_zone.bottom == r.equilibrium
    assert r.premium_zone.top == r.range_high
    assert r.premium_zone.size == r.range_high - r.equilibrium


def test_t4_discount_zone_bounds() -> None:
    """Discount quadrant covers the lower half [range_low, equilibrium]."""
    r = _det().scan_closed_bars(_bullish_leg())[0]
    assert r.discount_zone.quadrant == DealingRangeQuadrant.DISCOUNT
    assert r.discount_zone.bottom == r.range_low
    assert r.discount_zone.top == r.equilibrium
    assert r.discount_zone.size == r.equilibrium - r.range_low


def test_t5_equilibrium_zone_band_width() -> None:
    """Equilibrium band spans [eq - band, eq + band], band = band_pct * size."""
    r = _det(band_pct=Decimal("0.05")).scan_closed_bars(_bullish_leg())[0]
    size = r.range_high - r.range_low
    band_half = Decimal("0.05") * size
    assert r.equilibrium_zone.quadrant == DealingRangeQuadrant.EQUILIBRIUM
    assert r.equilibrium_zone.bottom == r.equilibrium - band_half
    assert r.equilibrium_zone.top == r.equilibrium + band_half
    # band sits inside [range_low, range_high] for any band_pct in (0, 0.5)
    assert r.range_low < r.equilibrium_zone.bottom
    assert r.equilibrium_zone.top < r.range_high


def test_t6_one_per_swing_pair() -> None:
    """1 DealingRange per consecutive opposite-direction swing pair (no aggregation)."""
    ranges = _det().scan_closed_bars(_bullish_leg())
    leg_keys = [
        (r.range_low_swing_idx, r.range_high_swing_idx, r.direction) for r in ranges
    ]
    assert len(leg_keys) == len(set(leg_keys))


def test_t7_sorted_by_formed_ts() -> None:
    """Detector returns ranges ordered by formed_ts ASC (deterministic)."""
    ranges = _det().scan_closed_bars(_bullish_leg_then_break_up())
    if len(ranges) >= 2:
        assert all(
            ranges[i].formed_ts <= ranges[i + 1].formed_ts for i in range(len(ranges) - 1)
        )


# ---------------------------------------------------------------------------
# State machine — ACTIVE → BROKEN
# ---------------------------------------------------------------------------


def test_t8_active_when_no_break() -> None:
    """No bar after the leg closes past either swing extreme → ACTIVE."""
    ranges = _det().scan_closed_bars(_bullish_leg())
    assert ranges, "expected at least one range"
    bullish = next(r for r in ranges if r.direction == FVGDirection.BULLISH)
    assert bullish.state == DealingRangeState.ACTIVE
    assert bullish.broken_ts is None
    assert bullish.broken_side is None


def test_t9_broken_on_close_above_range_high() -> None:
    """Closed bar above range_high → BROKEN with broken_side=BULLISH (premium_expansion)."""
    ranges = _det().scan_closed_bars(_bullish_leg_then_break_up())
    bullish = next(r for r in ranges if r.direction == FVGDirection.BULLISH)
    assert bullish.state == DealingRangeState.BROKEN
    assert bullish.broken_side == FVGDirection.BULLISH
    assert bullish.broken_ts is not None
    # State history records the transition once.
    states = [s for s, _ in bullish.state_history]
    assert states.count(DealingRangeState.BROKEN) == 1


def test_t10_broken_on_close_below_range_low() -> None:
    """Closed bar below range_low → BROKEN with broken_side=BEARISH (discount_expansion)."""
    ranges = _det().scan_closed_bars(_bullish_leg_then_break_down())
    bullish = next(r for r in ranges if r.direction == FVGDirection.BULLISH)
    assert bullish.state == DealingRangeState.BROKEN
    assert bullish.broken_side == FVGDirection.BEARISH
    assert bullish.broken_ts is not None


# ---------------------------------------------------------------------------
# Pydantic validators
# ---------------------------------------------------------------------------


def _premium(top: Decimal, bottom: Decimal) -> PremiumDiscountZone:
    return PremiumDiscountZone(
        quadrant=DealingRangeQuadrant.PREMIUM,
        price_zone=PriceZone(top=top, bottom=bottom, ce=None),
    )


def _discount(top: Decimal, bottom: Decimal) -> PremiumDiscountZone:
    return PremiumDiscountZone(
        quadrant=DealingRangeQuadrant.DISCOUNT,
        price_zone=PriceZone(top=top, bottom=bottom, ce=None),
    )


def _eq(top: Decimal, bottom: Decimal, mid: Decimal) -> PremiumDiscountZone:
    return PremiumDiscountZone(
        quadrant=DealingRangeQuadrant.EQUILIBRIUM,
        price_zone=PriceZone(top=top, bottom=bottom, ce=mid),
    )


def _well_formed_dr(**overrides: object) -> DealingRange:
    """Build a valid DealingRange; tests override individual fields to trigger validators."""
    range_high = Decimal("120")
    range_low = Decimal("100")
    eq_mid = Decimal("110")
    band_pct = Decimal("0.05")
    band_half = band_pct * (range_high - range_low)
    base: dict[str, object] = {
        "symbol": "MNQ",
        "timeframe": Timeframe.M5,
        "direction": FVGDirection.BULLISH,
        "range_high_swing_idx": 10,
        "range_high_swing_ts": _T0 + timedelta(minutes=50),
        "range_low_swing_idx": 5,
        "range_low_swing_ts": _T0 + timedelta(minutes=25),
        "price_zone": PriceZone(top=range_high, bottom=range_low, ce=eq_mid),
        "equilibrium_band_pct": band_pct,
        "premium_zone": _premium(top=range_high, bottom=eq_mid),
        "discount_zone": _discount(top=eq_mid, bottom=range_low),
        "equilibrium_zone": _eq(
            top=eq_mid + band_half, bottom=eq_mid - band_half, mid=eq_mid
        ),
        "formed_ts": _T0 + timedelta(minutes=50),
    }
    base.update(overrides)
    return DealingRange(**base)  # type: ignore[arg-type]


def test_t11_validator_rejects_high_le_low() -> None:
    """range_high must be strictly greater than range_low — enforced by PriceZone."""
    with pytest.raises(ValidationError, match=r"PriceZone top.*must be > bottom"):
        _well_formed_dr(price_zone=PriceZone(top=Decimal("100"), bottom=Decimal("100"), ce=None))


def test_t12_validator_rejects_bad_equilibrium() -> None:
    """price_zone.ce must equal (range_high + range_low) / 2."""
    with pytest.raises(ValidationError, match=r"price_zone.ce.*must equal"):
        _well_formed_dr(
            price_zone=PriceZone(
                top=Decimal("120"), bottom=Decimal("100"), ce=Decimal("105")
            )
        )


def test_t13_validator_rejects_band_pct_out_of_range() -> None:
    """equilibrium_band_pct must lie in (0, 0.5) — model-level guard."""
    with pytest.raises(ValidationError, match=r"equilibrium_band_pct.*must be in"):
        _well_formed_dr(equilibrium_band_pct=Decimal("0"))


def test_t14_validator_rejects_bullish_idx_order() -> None:
    """BULLISH DealingRange requires range_low_swing_idx < range_high_swing_idx."""
    with pytest.raises(
        ValidationError,
        match=r"BULLISH DealingRange requires range_low_swing_idx",
    ):
        _well_formed_dr(
            range_low_swing_idx=15,  # AFTER the high → invalid for bullish
            range_high_swing_idx=10,
        )


def test_t15_validator_rejects_broken_state_without_evidence() -> None:
    """state=BROKEN requires both broken_ts and broken_side."""
    with pytest.raises(ValidationError, match=r"state=BROKEN requires broken_ts"):
        _well_formed_dr(state=DealingRangeState.BROKEN)


def test_t16_validator_rejects_premium_zone_quadrant_mismatch() -> None:
    """premium_zone must carry quadrant=PREMIUM."""
    with pytest.raises(ValidationError, match=r"premium_zone.quadrant must be PREMIUM"):
        # Construct a DiscountZone where Premium is expected.
        _well_formed_dr(
            premium_zone=PremiumDiscountZone(
                quadrant=DealingRangeQuadrant.DISCOUNT,
                price_zone=PriceZone(top=Decimal("120"), bottom=Decimal("110"), ce=None),
            )
        )


def test_t17_validator_rejects_premium_discount_zone_top_le_bottom() -> None:
    """PriceZone enforces top > bottom — propagates via PremiumDiscountZone."""
    with pytest.raises(ValidationError, match=r"PriceZone top.*must be > bottom"):
        PremiumDiscountZone(
            quadrant=DealingRangeQuadrant.PREMIUM,
            price_zone=PriceZone(top=Decimal("100"), bottom=Decimal("100"), ce=None),
        )


def test_t18_illegal_transition_broken_to_active() -> None:
    """BROKEN is terminal — cannot transition back to ACTIVE."""
    dr = _well_formed_dr().transition(
        DealingRangeState.BROKEN,
        _T0 + timedelta(minutes=60),
        broken_side=FVGDirection.BULLISH,
    )
    assert dr.state == DealingRangeState.BROKEN
    with pytest.raises(IllegalDealingRangeTransitionError):
        DealingRange.check_transition(DealingRangeState.BROKEN, DealingRangeState.ACTIVE)


def test_t19_transition_requires_broken_side() -> None:
    """transition() to BROKEN must specify broken_side."""
    dr = _well_formed_dr()
    with pytest.raises(ValueError, match=r"BROKEN transition requires broken_side"):
        dr.transition(DealingRangeState.BROKEN, _T0 + timedelta(minutes=60))


# ---------------------------------------------------------------------------
# Detector edge cases
# ---------------------------------------------------------------------------


def test_t20_empty_bars_returns_empty() -> None:
    assert _det().scan_closed_bars([]) == []


def test_t21_mixed_symbols_raises() -> None:
    bars = [
        _bar(0, "100", "101", "100", "101"),
        _bar(1, "101", "102", "100", "101", symbol="ES"),
    ]
    with pytest.raises(PDAInputError, match=r"symbol="):
        _det().scan_closed_bars(bars)


def test_t22_config_rejects_band_pct_out_of_range() -> None:
    """DealingRangeConfig validator rejects band_pct ∉ (0, 0.5)."""
    with pytest.raises(ValueError, match=r"equilibrium_band_pct.*must be in"):
        DealingRangeDetector(
            config=DealingRangeConfig(swing_length=3, equilibrium_band_pct=Decimal("0.6"))
        )


# ---------------------------------------------------------------------------
# backfill_pdz_quadrant — quadrant classification helper
# ---------------------------------------------------------------------------


def test_t23_backfill_quadrant_premium() -> None:
    """price > eq + band → PREMIUM."""
    dr = _well_formed_dr()  # range [100, 120], eq=110, band=0.05*20=1.0 → eq band [109, 111]
    assert backfill_pdz_quadrant(Decimal("115"), dr) == DealingRangeQuadrant.PREMIUM


def test_t24_backfill_quadrant_discount() -> None:
    """price < eq - band → DISCOUNT."""
    dr = _well_formed_dr()
    assert backfill_pdz_quadrant(Decimal("105"), dr) == DealingRangeQuadrant.DISCOUNT


def test_t25_backfill_quadrant_equilibrium_at_mid() -> None:
    """price exactly at equilibrium → EQUILIBRIUM."""
    dr = _well_formed_dr()
    assert backfill_pdz_quadrant(Decimal("110"), dr) == DealingRangeQuadrant.EQUILIBRIUM


def test_t26_backfill_quadrant_at_band_edge_inclusive() -> None:
    """At the EQ band edge, classification is EQUILIBRIUM (inclusive boundary).

    Range [100, 120], eq=110, band_pct=0.05 → ratio band = [0.45, 0.55] →
    price band = [109, 111]. The exact endpoints belong to EQUILIBRIUM.
    """
    dr = _well_formed_dr()
    assert backfill_pdz_quadrant(Decimal("111"), dr) == DealingRangeQuadrant.EQUILIBRIUM
    assert backfill_pdz_quadrant(Decimal("109"), dr) == DealingRangeQuadrant.EQUILIBRIUM


def test_t27_backfill_quadrant_outside_range_classified_by_side() -> None:
    """Prices outside [range_low, range_high] still classify by which side of EQ."""
    dr = _well_formed_dr()
    # price way above range_high → still PREMIUM
    assert backfill_pdz_quadrant(Decimal("200"), dr) == DealingRangeQuadrant.PREMIUM
    # price way below range_low → DISCOUNT
    assert backfill_pdz_quadrant(Decimal("50"), dr) == DealingRangeQuadrant.DISCOUNT


def test_t28_backfill_quadrant_bullish_then_bearish_state_does_not_affect() -> None:
    """backfill_pdz_quadrant is read-only — works on BROKEN ranges too.

    State of the DealingRange (ACTIVE vs BROKEN) is irrelevant to the quadrant
    helper; the helper purely classifies a price against the geometry.
    """
    dr = _well_formed_dr().transition(
        DealingRangeState.BROKEN,
        _T0 + timedelta(minutes=60),
        broken_side=FVGDirection.BULLISH,
    )
    assert dr.state == DealingRangeState.BROKEN
    assert backfill_pdz_quadrant(Decimal("115"), dr) == DealingRangeQuadrant.PREMIUM
    assert backfill_pdz_quadrant(Decimal("105"), dr) == DealingRangeQuadrant.DISCOUNT


def test_t29_backfill_quadrant_uses_dr_band_pct() -> None:
    """A wider band_pct expands the EQ neutral region (configurable)."""
    # band_pct=0.25 → eq band = ±25% of 20 = 5 → EQ band [105, 115]
    dr = _well_formed_dr(
        equilibrium_band_pct=Decimal("0.25"),
        equilibrium_zone=_eq(
            top=Decimal("115"), bottom=Decimal("105"), mid=Decimal("110")
        ),
    )
    # 113 is within [105, 115] now (was PREMIUM under 0.05 band)
    assert backfill_pdz_quadrant(Decimal("113"), dr) == DealingRangeQuadrant.EQUILIBRIUM
    # 117 still PREMIUM
    assert backfill_pdz_quadrant(Decimal("117"), dr) == DealingRangeQuadrant.PREMIUM


def test_t30_atom_minimalism_two_states_only() -> None:
    """Per atom_minimalism: state machine has exactly ACTIVE and BROKEN."""
    states = {s.value for s in DealingRangeState}
    assert states == {"active", "broken"}


def test_t31_uses_shared_price_zone_pydantic() -> None:
    """DealingRange + PremiumDiscountZone embed the shared market_structure.PriceZone.

    Per PM coordination 2026-05-07 (alignment with W1-05 HTFPDAOverlap PR #109):
    detector-layer atoms feeding ConfluenceEngine v0.2 LocationScore must
    share one zone abstraction. This test asserts the embedded geometry
    types are EXACTLY ``ict_trader.market_structure.models.PriceZone`` —
    not a private copy.
    """
    dr = _well_formed_dr()
    assert isinstance(dr.price_zone, PriceZone)
    assert isinstance(dr.premium_zone.price_zone, PriceZone)
    assert isinstance(dr.discount_zone.price_zone, PriceZone)
    assert isinstance(dr.equilibrium_zone.price_zone, PriceZone)
    # Range-level PriceZone records ce = equilibrium midpoint.
    assert dr.price_zone.ce == dr.equilibrium
    # Convenience accessors project the shared PriceZone faithfully.
    assert dr.range_high == dr.price_zone.top
    assert dr.range_low == dr.price_zone.bottom


def test_t32_detector_emits_shared_price_zone() -> None:
    """Detector-emitted DealingRange embeds market_structure.PriceZone instances."""
    ranges = _det().scan_closed_bars(_bullish_leg())
    assert ranges
    r = ranges[0]
    assert isinstance(r.price_zone, PriceZone)
    assert isinstance(r.premium_zone.price_zone, PriceZone)
    assert isinstance(r.discount_zone.price_zone, PriceZone)
    assert isinstance(r.equilibrium_zone.price_zone, PriceZone)
    # ce on the range-level PriceZone tracks the equilibrium midpoint.
    assert r.price_zone.ce == (r.price_zone.top + r.price_zone.bottom) / Decimal(2)
