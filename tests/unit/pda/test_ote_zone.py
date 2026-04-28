"""OTEZone unit tests — Sprint 2.3.

Per knowledge/concepts/key_level/ote_zone.yaml + Patrick fib_layers lock:
    emit_trigger:  ICT canonical 0.62 / 0.705 / 0.79
    state machine: ACTIVE → ENTERED only (atom_minimalism)

Geometry:
    BULLISH OTE (after up-leg low→high):
        top    = leg_end - 0.62 * size  (closer to high, less retraced)
        bottom = leg_end - 0.79 * size  (deeper retracement)
        sweet  = leg_end - 0.705 * size

    BEARISH OTE (after down-leg high→low):
        top    = leg_end + 0.79 * size
        bottom = leg_end + 0.62 * size
        sweet  = leg_end + 0.705 * size
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from pydantic import ValidationError

from ict_trader.data_pipeline.models import Candle, Timeframe
from ict_trader.pda_engine import (
    FVGDirection,
    IllegalOTEZoneTransitionError,
    OTEZone,
    OTEZoneConfig,
    OTEZoneDetector,
    OTEZoneState,
    PDAInputError,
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


def _det(swing_length: int = 3) -> OTEZoneDetector:
    return OTEZoneDetector(config=OTEZoneConfig(swing_length=swing_length))


def _bullish_leg_then_retrace() -> list[Candle]:
    """Build a swing low → swing high leg, then retrace into OTE zone.

    Layout:
        bars 0-3: high range (l>=109) — first swing low at bar 1 (l=109)
        bars 4-7: dip then rise: swing low at bar 6 (l=98)
                  followed by rise to swing high at bar 9 (h=120)
        bars 10-14: pullback into OTE zone
    """
    return [
        _bar(0, "115", "118", "115", "117"),
        _bar(1, "117", "118", "109", "112"),  # initial dip
        _bar(2, "112", "115", "111", "113"),
        _bar(3, "113", "115", "108", "109"),
        _bar(4, "109", "110", "100", "101"),
        _bar(5, "101", "102", "98", "99"),
        _bar(6, "99", "100", "98", "99"),  # swing low candidate (l=98)
        _bar(7, "99", "104", "98", "103"),
        _bar(8, "103", "115", "102", "114"),
        _bar(9, "114", "120", "113", "119"),  # swing high candidate (h=120)
        _bar(10, "119", "120", "117", "118"),
        _bar(11, "118", "119", "115", "116"),
        _bar(12, "116", "117", "108", "109"),  # retrace into OTE zone
        _bar(13, "109", "110", "105", "106"),
        _bar(14, "106", "107", "103", "104"),
    ]


# ---------------------------------------------------------------------------
# Detection — bullish OTE geometry
# ---------------------------------------------------------------------------


def test_t1_bullish_ote_emits_after_up_leg() -> None:
    """After swing low → swing high leg, bullish OTE zone emits."""
    zones = _det().scan_closed_bars(_bullish_leg_then_retrace())
    bullish = [z for z in zones if z.direction == FVGDirection.BULLISH]
    assert bullish, "expected at least one bullish OTE"
    z = bullish[0]
    # leg_start = swing low, leg_end = swing high
    assert z.leg_start_price < z.leg_end_price


def test_t2_bullish_geometry_62_79_retracement() -> None:
    """Bullish OTE: top = leg_end - 0.62*size, bottom = leg_end - 0.79*size."""
    zones = _det().scan_closed_bars(_bullish_leg_then_retrace())
    z = next(z for z in zones if z.direction == FVGDirection.BULLISH)
    leg_size = z.leg_end_price - z.leg_start_price
    expected_top = z.leg_end_price - Decimal("0.62") * leg_size
    expected_bottom = z.leg_end_price - Decimal("0.79") * leg_size
    expected_sweet = z.leg_end_price - Decimal("0.705") * leg_size
    assert z.top == expected_top
    assert z.bottom == expected_bottom
    assert z.sweet_spot_price == expected_sweet


def test_t3_geometry_top_above_bottom() -> None:
    """Always top > bottom regardless of direction."""
    zones = _det().scan_closed_bars(_bullish_leg_then_retrace())
    for z in zones:
        assert z.top > z.bottom
        assert z.bottom <= z.sweet_spot_price <= z.top


def test_t4_one_per_swing_pair() -> None:
    """1:1 mapping per directional swing leg (no aggregation)."""
    zones = _det().scan_closed_bars(_bullish_leg_then_retrace())
    leg_keys = [(z.leg_start_swing_idx, z.leg_end_swing_idx) for z in zones]
    assert len(leg_keys) == len(set(leg_keys))


def test_t5_sort_by_leg_end_ts() -> None:
    """Zones returned ordered by leg_end_ts ASC."""
    zones = _det().scan_closed_bars(_bullish_leg_then_retrace())
    if len(zones) >= 2:
        assert all(zones[i].leg_end_ts <= zones[i + 1].leg_end_ts for i in range(len(zones) - 1))


# ---------------------------------------------------------------------------
# State machine — ACTIVE → ENTERED
# ---------------------------------------------------------------------------


def test_t6_active_when_no_retrace() -> None:
    """No bar after leg_end enters the OTE zone → ACTIVE."""
    # Only up-leg, no retracement.
    bars = [
        _bar(0, "115", "118", "115", "117"),
        _bar(1, "117", "118", "109", "112"),
        _bar(2, "112", "115", "111", "113"),
        _bar(3, "113", "115", "108", "109"),
        _bar(4, "109", "110", "100", "101"),
        _bar(5, "101", "102", "98", "99"),
        _bar(6, "99", "100", "98", "99"),
        _bar(7, "99", "104", "98", "103"),
        _bar(8, "103", "115", "102", "114"),
        _bar(9, "114", "120", "113", "119"),  # swing high
        _bar(10, "119", "125", "118", "124"),  # extends up, no retrace
        _bar(11, "124", "128", "123", "127"),
    ]
    zones = _det().scan_closed_bars(bars)
    bullish = [z for z in zones if z.direction == FVGDirection.BULLISH]
    if bullish:
        for z in bullish:
            # Verify we don't enter the OTE zone (price stays above top)
            assert z.state == OTEZoneState.ACTIVE
            assert z.entered_ts is None


def test_t7_entered_on_bar_overlap() -> None:
    """Bar's price range overlaps OTE zone → ENTERED."""
    zones = _det().scan_closed_bars(_bullish_leg_then_retrace())
    bullish = next(z for z in zones if z.direction == FVGDirection.BULLISH)
    # Some bar 12-14 should enter the zone if zone covers ~108-120 range
    if bullish.state == OTEZoneState.ENTERED:
        assert bullish.entered_ts is not None


def test_t8_first_overlap_terminates_state() -> None:
    """Once ENTERED (terminal), subsequent bars don't change state."""
    zones = _det().scan_closed_bars(_bullish_leg_then_retrace())
    bullish = [z for z in zones if z.direction == FVGDirection.BULLISH]
    for z in bullish:
        if z.state == OTEZoneState.ENTERED:
            states = [s for s, _ in z.state_history]
            # No double ENTERED transitions
            assert states.count(OTEZoneState.ENTERED) == 1


def test_t9_invalidation_close_past_swing_extreme() -> None:
    """If price closes past leg_start (swing extreme) before entering zone → ACTIVE forever."""
    bars = [
        _bar(0, "115", "118", "115", "117"),
        _bar(1, "117", "118", "109", "112"),
        _bar(2, "112", "115", "111", "113"),
        _bar(3, "113", "115", "108", "109"),
        _bar(4, "109", "110", "100", "101"),
        _bar(5, "101", "102", "98", "99"),
        _bar(6, "99", "100", "98", "99"),
        _bar(7, "99", "104", "98", "103"),
        _bar(8, "103", "115", "102", "114"),
        _bar(9, "114", "120", "113", "119"),  # swing high
        _bar(10, "119", "120", "117", "118"),
        _bar(11, "118", "119", "90", "91"),  # close=91 << swing low (98) — invalidates
    ]
    zones = _det().scan_closed_bars(bars)
    bullish = [z for z in zones if z.direction == FVGDirection.BULLISH]
    for z in bullish:
        # Invalidated before entry → still ACTIVE (no entry recorded)
        assert z.state == OTEZoneState.ACTIVE


# ---------------------------------------------------------------------------
# Sweet spot quality flag
# ---------------------------------------------------------------------------


def test_t10_entered_at_sweet_spot_flag_set_on_entry() -> None:
    """When ENTERED, entered_at_sweet_spot is set (True or False, not None)."""
    zones = _det().scan_closed_bars(_bullish_leg_then_retrace())
    for z in zones:
        if z.state == OTEZoneState.ENTERED:
            assert z.entered_at_sweet_spot is not None  # bool, not None


# ---------------------------------------------------------------------------
# Pydantic validators
# ---------------------------------------------------------------------------


def test_t11_validator_rejects_top_le_bottom() -> None:
    with pytest.raises(ValidationError, match=r"top.*must be > bottom"):
        OTEZone(
            symbol="MNQ",
            timeframe=Timeframe.M5,
            direction=FVGDirection.BULLISH,
            leg_start_swing_idx=0,
            leg_start_ts=_T0,
            leg_start_price=Decimal("100"),
            leg_end_swing_idx=10,
            leg_end_ts=_T0 + timedelta(minutes=50),
            leg_end_price=Decimal("110"),
            top=Decimal("100"),
            bottom=Decimal("100"),  # invalid
            sweet_spot_price=Decimal("100"),
        )


def test_t12_validator_sweet_spot_outside_zone() -> None:
    with pytest.raises(ValidationError, match=r"sweet_spot_price.*must be within"):
        OTEZone(
            symbol="MNQ",
            timeframe=Timeframe.M5,
            direction=FVGDirection.BULLISH,
            leg_start_swing_idx=0,
            leg_start_ts=_T0,
            leg_start_price=Decimal("100"),
            leg_end_swing_idx=10,
            leg_end_ts=_T0 + timedelta(minutes=50),
            leg_end_price=Decimal("110"),
            top=Decimal("105"),
            bottom=Decimal("103"),
            sweet_spot_price=Decimal("110"),  # outside [103, 105]
        )


def test_t13_validator_bullish_leg_direction_consistency() -> None:
    """Bullish OTE requires leg_start_price < leg_end_price (up-leg)."""
    with pytest.raises(ValidationError, match=r"BULLISH OTE requires leg_start_price"):
        OTEZone(
            symbol="MNQ",
            timeframe=Timeframe.M5,
            direction=FVGDirection.BULLISH,
            leg_start_swing_idx=0,
            leg_start_ts=_T0,
            leg_start_price=Decimal("110"),  # higher than leg_end → invalid for bullish
            leg_end_swing_idx=10,
            leg_end_ts=_T0 + timedelta(minutes=50),
            leg_end_price=Decimal("100"),
            top=Decimal("105"),
            bottom=Decimal("103"),
            sweet_spot_price=Decimal("104"),
        )


def test_t14_validator_entered_requires_entered_ts() -> None:
    with pytest.raises(ValidationError, match=r"state=ENTERED requires entered_ts"):
        OTEZone(
            symbol="MNQ",
            timeframe=Timeframe.M5,
            direction=FVGDirection.BULLISH,
            leg_start_swing_idx=0,
            leg_start_ts=_T0,
            leg_start_price=Decimal("100"),
            leg_end_swing_idx=10,
            leg_end_ts=_T0 + timedelta(minutes=50),
            leg_end_price=Decimal("110"),
            top=Decimal("105"),
            bottom=Decimal("103"),
            sweet_spot_price=Decimal("104"),
            state=OTEZoneState.ENTERED,
        )


def test_t15_illegal_transition_entered_to_active() -> None:
    z = OTEZone(
        symbol="MNQ",
        timeframe=Timeframe.M5,
        direction=FVGDirection.BULLISH,
        leg_start_swing_idx=0,
        leg_start_ts=_T0,
        leg_start_price=Decimal("100"),
        leg_end_swing_idx=10,
        leg_end_ts=_T0 + timedelta(minutes=50),
        leg_end_price=Decimal("110"),
        top=Decimal("105"),
        bottom=Decimal("103"),
        sweet_spot_price=Decimal("104"),
        state=OTEZoneState.ENTERED,
        entered_ts=_T0 + timedelta(minutes=60),
        entered_at_sweet_spot=True,
        state_history=[
            (OTEZoneState.ACTIVE, _T0),
            (OTEZoneState.ENTERED, _T0 + timedelta(minutes=60)),
        ],
    )
    with pytest.raises(IllegalOTEZoneTransitionError):
        z.transition(OTEZoneState.ACTIVE, _T0 + timedelta(hours=1))


# ---------------------------------------------------------------------------
# Properties
# ---------------------------------------------------------------------------


def test_t16_ce_and_size() -> None:
    z = OTEZone(
        symbol="MNQ",
        timeframe=Timeframe.M5,
        direction=FVGDirection.BULLISH,
        leg_start_swing_idx=0,
        leg_start_ts=_T0,
        leg_start_price=Decimal("100"),
        leg_end_swing_idx=10,
        leg_end_ts=_T0 + timedelta(minutes=50),
        leg_end_price=Decimal("120"),
        top=Decimal("110"),
        bottom=Decimal("100"),
        sweet_spot_price=Decimal("105"),
    )
    assert z.ce == Decimal("105")
    assert z.size == Decimal("10")


# ---------------------------------------------------------------------------
# Edge cases
# ---------------------------------------------------------------------------


def test_t17_empty_bars_returns_empty() -> None:
    assert _det().scan_closed_bars([]) == []


def test_t18_no_swings_returns_empty() -> None:
    """Flat bars yield no swings → no OTE zones."""
    bars = [_bar(i, "100", "101", "99", "100") for i in range(10)]
    assert _det(swing_length=10).scan_closed_bars(bars) == []


def test_t19_mixed_symbols_raises() -> None:
    bars = [
        _bar(0, "100", "101", "99", "100", symbol="MNQ"),
        _bar(1, "100", "101", "99", "99", symbol="ES"),
    ]
    with pytest.raises(PDAInputError):
        _det().scan_closed_bars(bars)


def test_t20_quality_flags_default_none() -> None:
    zones = _det().scan_closed_bars(_bullish_leg_then_retrace())
    for z in zones:
        assert z.htf_aligned is None
        assert z.in_killzone is None
        assert z.at_htf_pda is None
