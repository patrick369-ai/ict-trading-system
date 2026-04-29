"""Tests for OTEEntryDetector v0 (Sprint 3.3.B).

Covers the v0 contract:
    - Trigger geometry: active OTEZone (bias direction) + active FVG OR OB
      overlapping the OTE zone
    - Direction filter: bias.direction → only matching atoms emit
    - Trade arithmetic: entry=sweet_spot (0.705) / SL=leg_start_price ± 5 ticks
      / TP1=opposing pool / TP2=DOL or fallback RR
    - Quality flags: bias_aligned + htf_narrative_clear + dealing_range_clear
      + overlap_size_ticks + had_recent_{mss,sweep}
    - Multiple confluence atoms (FVG + OB) emit separate setups
    - Snapshot consistency: symbol/timeframe mismatch raises EntryDetectorError

Geometry presets (bullish leg 17900 → 18100):
    - leg_size = 200
    - OTE bounds = [17942, 17976], sweet_spot = 17959
    - SL = 17900 - 5*0.25 = 17898.75; entry = 17959; risk = 60.25
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from ict_trader.bias_engine.daily import BiasDirection
from ict_trader.entry_engine.base import EntryDetectorError
from ict_trader.entry_engine.models import SetupModel, SetupState
from ict_trader.entry_engine.ote import OTEEntryConfig, OTEEntryDetector
from ict_trader.pda_engine.models import (
    FVG,
    FVGDirection,
    LiquidityPoolType,
    LiquiditySweepState,
    OBState,
    OrderBlock,
    OTEZone,
    OTEZoneState,
    StructureEventType,
)

from . import _fixtures as fx


# Geometry presets (bullish):
#   leg 17900 → 18100 → OTE [17942, 17976], sweet 17959
def _bull_ote() -> OTEZone:
    return fx.ote_zone(
        direction=FVGDirection.BULLISH,
        leg_start_price=Decimal("17900"),
        leg_end_price=Decimal("18100"),
    )


# Bearish: leg 18100 → 17900 → OTE [18024, 18058], sweet 18041
def _bear_ote() -> OTEZone:
    return fx.ote_zone(
        direction=FVGDirection.BEARISH,
        leg_start_price=Decimal("18100"),
        leg_end_price=Decimal("17900"),
    )


# FVG inside bullish OTE [17942, 17976]
def _bull_fvg_in_zone() -> FVG:
    return fx.fvg(direction=FVGDirection.BULLISH, top=Decimal("17970"), bottom=Decimal("17950"))


# OB inside bullish OTE
def _bull_ob_in_zone() -> OrderBlock:
    return fx.order_block(
        direction=FVGDirection.BULLISH, high=Decimal("17968"), low=Decimal("17945")
    )


# FVG inside bearish OTE [18024, 18058]
def _bear_fvg_in_zone() -> FVG:
    return fx.fvg(direction=FVGDirection.BEARISH, top=Decimal("18055"), bottom=Decimal("18030"))


# ---------------------------------------------------------------------------
# Empty-result cases
# ---------------------------------------------------------------------------


def test_neutral_bias_returns_empty() -> None:
    snap = fx.snapshot(otes=[_bull_ote()], fvgs=[_bull_fvg_in_zone()])
    assert OTEEntryDetector().detect(snap, fx.daily_bias(direction=BiasDirection.NEUTRAL)) == []


def test_no_active_ote_zones_returns_empty() -> None:
    snap = fx.snapshot(fvgs=[_bull_fvg_in_zone()])
    assert OTEEntryDetector().detect(snap, fx.daily_bias()) == []


def test_ote_direction_mismatch_filtered() -> None:
    """Bullish bias but only bearish OTE → no emit."""
    snap = fx.snapshot(otes=[_bear_ote()], fvgs=[_bull_fvg_in_zone()])
    assert OTEEntryDetector().detect(snap, fx.daily_bias()) == []


def test_inactive_ote_zone_filtered() -> None:
    """OTEZone in ENTERED state (already consumed) → no emit."""
    ote = fx.ote_zone(
        direction=FVGDirection.BULLISH,
        leg_start_price=Decimal("17900"),
        leg_end_price=Decimal("18100"),
        state=OTEZoneState.ACTIVE,
    )
    consumed = ote.transition(OTEZoneState.ENTERED, ote.leg_end_ts, entered_at_sweet_spot=True)
    snap = fx.snapshot(otes=[consumed], fvgs=[_bull_fvg_in_zone()])
    assert OTEEntryDetector().detect(snap, fx.daily_bias()) == []


def test_no_fvg_or_ob_in_zone_returns_empty() -> None:
    """Step 4 require_fvg_or_ob_confluence — no FVG/OB in OTE → no emit."""
    snap = fx.snapshot(otes=[_bull_ote()])
    assert OTEEntryDetector().detect(snap, fx.daily_bias()) == []


def test_fvg_outside_zone_does_not_satisfy_step4() -> None:
    """FVG present but geometrically outside [17942, 17976] → no emit."""
    snap = fx.snapshot(
        otes=[_bull_ote()],
        fvgs=[
            fx.fvg(direction=FVGDirection.BULLISH, top=Decimal("18020"), bottom=Decimal("18010"))
        ],
    )
    assert OTEEntryDetector().detect(snap, fx.daily_bias()) == []


def test_wrong_direction_fvg_in_zone_filtered() -> None:
    """Bullish OTE but bearish FVG inside → no emit (direction-strict)."""
    snap = fx.snapshot(
        otes=[_bull_ote()],
        fvgs=[
            fx.fvg(direction=FVGDirection.BEARISH, top=Decimal("17970"), bottom=Decimal("17950"))
        ],
    )
    assert OTEEntryDetector().detect(snap, fx.daily_bias()) == []


# ---------------------------------------------------------------------------
# Happy path — bullish + bearish trade arithmetic
# ---------------------------------------------------------------------------


def test_bullish_ote_with_fvg_arithmetic_correct() -> None:
    snap = fx.snapshot(
        otes=[_bull_ote()],
        fvgs=[_bull_fvg_in_zone()],
        pools=[fx.liquidity_pool(pool_type=LiquidityPoolType.BSL, price=Decimal("18030"))],
    )
    setups = OTEEntryDetector().detect(snap, fx.daily_bias(dol=Decimal("18200")))
    assert len(setups) == 1
    s = setups[0]
    assert s.model_name == SetupModel.OTE
    assert s.direction == FVGDirection.BULLISH
    assert s.state == SetupState.ARMED
    # sweet_spot of leg 17900→18100 = 18100 - 0.705*200 = 17959
    assert s.entry_price == Decimal("17959.000")
    # SL = 17900 - 5*0.25 = 17898.75
    assert s.sl_price == Decimal("17898.75")
    assert s.tp1_price == Decimal("18030")
    assert s.tp2_price == Decimal("18200")


def test_bearish_ote_with_fvg_arithmetic_correct() -> None:
    snap = fx.snapshot(
        otes=[_bear_ote()],
        fvgs=[_bear_fvg_in_zone()],
        pools=[fx.liquidity_pool(pool_type=LiquidityPoolType.SSL, price=Decimal("17970"))],
    )
    setups = OTEEntryDetector().detect(
        snap,
        fx.daily_bias(direction=BiasDirection.BEARISH, dol=Decimal("17800")),
    )
    assert len(setups) == 1
    s = setups[0]
    assert s.direction == FVGDirection.BEARISH
    # sweet_spot = 17900 + 0.705*200 = 18041
    assert s.entry_price == Decimal("18041.000")
    # SL = 18100 + 5*0.25 = 18101.25
    assert s.sl_price == Decimal("18101.25")
    assert s.tp1_price == Decimal("17970")
    assert s.tp2_price == Decimal("17800")


def test_ob_satisfies_step4_when_no_fvg() -> None:
    """OB inside OTE alone is enough (yaml: FVG OR OB OR both)."""
    snap = fx.snapshot(otes=[_bull_ote()], obs=[_bull_ob_in_zone()])
    setups = OTEEntryDetector().detect(snap, fx.daily_bias())
    assert len(setups) == 1
    assert "ob" in setups[0].supporting_atom_refs


def test_both_fvg_and_ob_emit_two_setups() -> None:
    """If both atoms qualify in the same OTE zone, emit one setup per atom."""
    snap = fx.snapshot(
        otes=[_bull_ote()],
        fvgs=[_bull_fvg_in_zone()],
        obs=[_bull_ob_in_zone()],
    )
    setups = OTEEntryDetector().detect(snap, fx.daily_bias())
    assert len(setups) == 2
    confluence_kinds = {("fvg" if "fvg" in s.supporting_atom_refs else "ob") for s in setups}
    assert confluence_kinds == {"fvg", "ob"}


def test_inactive_ob_filtered() -> None:
    """OB in BROKEN state → not eligible."""
    broken_ob = fx.order_block(
        direction=FVGDirection.BULLISH,
        high=Decimal("17968"),
        low=Decimal("17945"),
        state=OBState.BROKEN,
    )
    snap = fx.snapshot(otes=[_bull_ote()], obs=[broken_ob])
    assert OTEEntryDetector().detect(snap, fx.daily_bias()) == []


# ---------------------------------------------------------------------------
# TP1 / TP2 selection
# ---------------------------------------------------------------------------


def test_tp1_none_when_no_opposing_liquidity() -> None:
    snap = fx.snapshot(otes=[_bull_ote()], fvgs=[_bull_fvg_in_zone()])
    setups = OTEEntryDetector().detect(snap, fx.daily_bias())
    assert setups[0].tp1_price is None


def test_tp2_uses_fallback_rr_when_dol_missing() -> None:
    snap = fx.snapshot(otes=[_bull_ote()], fvgs=[_bull_fvg_in_zone()])
    setups = OTEEntryDetector().detect(snap, fx.daily_bias(dol=None))
    s = setups[0]
    expected = s.entry_price + Decimal("3.0") * s.risk_per_unit
    assert s.tp2_price == expected


def test_tp2_uses_fallback_rr_when_dol_wrong_side() -> None:
    snap = fx.snapshot(otes=[_bull_ote()], fvgs=[_bull_fvg_in_zone()])
    setups = OTEEntryDetector().detect(snap, fx.daily_bias(dol=Decimal("17500")))
    s = setups[0]
    assert s.tp2_price is not None
    assert s.tp2_price > s.entry_price


# ---------------------------------------------------------------------------
# Confluence quality flags + supporting refs
# ---------------------------------------------------------------------------


def test_recent_mss_lights_quality_flag_and_ref() -> None:
    snap = fx.snapshot(
        otes=[_bull_ote()],
        fvgs=[_bull_fvg_in_zone()],
        events=[
            fx.structure_event(
                event_type=StructureEventType.MSS,
                direction=FVGDirection.BULLISH,
                swing_price=Decimal("18095"),
                trigger_offset=-25,  # within lookback of OTE leg_end_ts (-30)
            )
        ],
    )
    setups = OTEEntryDetector().detect(snap, fx.daily_bias())
    s = setups[0]
    assert "mss" in s.supporting_atom_refs
    assert any("had_recent_mss=True" in line for line in s.explain)


def test_recent_sweep_lights_quality_flag_and_ref() -> None:
    """ICT canonical: pre-leg stop hunt (opposite-side sweep + reversal) creates
    the swing that becomes OTE leg_start. Window: [leg_start_ts - 60min, leg_start_ts].
    leg_start at ts(-50); sweep at ts(-55) is 5 min before → within window."""
    snap = fx.snapshot(
        otes=[_bull_ote()],
        fvgs=[_bull_fvg_in_zone()],
        sweeps=[
            fx.liquidity_sweep(
                direction=FVGDirection.BEARISH,
                pool_price=Decimal("17880"),
                swept_offset=-55,
                state=LiquiditySweepState.CLASSIFIED,
                had_reversal=True,
            )
        ],
    )
    setups = OTEEntryDetector().detect(snap, fx.daily_bias())
    s = setups[0]
    assert "sweep" in s.supporting_atom_refs
    assert any("had_recent_sweep=True" in line for line in s.explain)


def test_quality_flags_populated() -> None:
    snap = fx.snapshot(otes=[_bull_ote()], fvgs=[_bull_fvg_in_zone()])
    s = OTEEntryDetector().detect(snap, fx.daily_bias(confidence=0.8))[0]
    q = s.quality_flags
    assert q.bias_aligned is True
    assert q.htf_narrative_clear is True
    assert q.dealing_range_clear is True
    # OTE zone size = 17976 - 17942 = 34 → 136 ticks @ 0.25
    assert q.overlap_size_ticks == 136


def test_low_bias_confidence_flips_htf_clear_to_false() -> None:
    snap = fx.snapshot(otes=[_bull_ote()], fvgs=[_bull_fvg_in_zone()])
    s = OTEEntryDetector().detect(snap, fx.daily_bias(confidence=0.4))[0]
    assert s.quality_flags.htf_narrative_clear is False


# ---------------------------------------------------------------------------
# Traceability + edge cases
# ---------------------------------------------------------------------------


def test_explain_trail_mentions_sweet_spot_and_atom_ids() -> None:
    snap = fx.snapshot(otes=[_bull_ote()], fvgs=[_bull_fvg_in_zone()])
    s = OTEEntryDetector().detect(snap, fx.daily_bias())[0]
    joined = "\n".join(s.explain)
    assert "0.705" in joined or "sweet_spot" in joined
    assert str(s.supporting_atom_refs["ote_zone"]) in joined
    assert str(s.supporting_atom_refs["fvg"]) in joined


def test_symbol_mismatch_raises() -> None:
    snap = fx.snapshot(otes=[_bull_ote()], fvgs=[_bull_fvg_in_zone()])
    snap_wrong = snap.model_copy(update={"symbol": "ES"})
    with pytest.raises(EntryDetectorError, match="symbol"):
        OTEEntryDetector().detect(snap_wrong, fx.daily_bias())


def test_custom_min_zone_overlap_filters_marginal_fvg() -> None:
    """FVG just barely inside OTE — config knob lifts threshold to filter."""
    cfg = OTEEntryConfig(min_zone_overlap_ticks=200)  # absurd threshold
    snap = fx.snapshot(otes=[_bull_ote()], fvgs=[_bull_fvg_in_zone()])
    assert OTEEntryDetector(cfg).detect(snap, fx.daily_bias()) == []
