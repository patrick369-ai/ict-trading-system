"""Tests for OTEEntryDetector v1 (M2 INN-171 wave-3).

Covers the v0 contract verbatim plus the v1 soft-confluence additions:
    - Trigger geometry: active OTEZone (bias direction) + active FVG OR OB
      overlapping the OTE zone (≥ ``min_zone_overlap_ticks``)
    - Direction filter: bias.direction → only matching atoms emit
    - Trade arithmetic: entry=sweet_spot (0.705) / SL=leg_start_price ± 5 ticks
      / TP1=opposing pool / TP2=DOL or fallback RR
    - Quality flags: bias_aligned + htf_narrative_clear + near_dol
    - OTESpecificFlags: overlap_size_ticks + dealing_range_clear +
      entered_at_sweet_spot + had_recent_{sweep,mss} + v1
      prior_inducement_swept + in_killzone_tier + smt_divergence_present +
      at_htf_pda_overlap
    - Confluence atoms (sweep / MSS / inducement / SMT / HTF PDA overlap)
      appear in explain + supporting_atom_refs when present in the lookback
      window before OTEZone formation
    - v1 soft-confluence is NEVER an emit gate (any KZ tier / no SMT / no
      inducement / no overlap → still ARMED if OTEZone ∩ FVG/OB geometry holds)
    - Snapshot consistency: symbol/timeframe mismatch raises EntryDetectorError

Geometry presets (bullish leg 17900 → 18100):
    - leg_size = 200
    - OTE bounds = [17942, 17976], sweet_spot = 17959
    - SL = 17900 - 5*0.25 = 17898.75; entry = 17959; risk = 60.25
    - leg_start_ts = ts(-50); leg_end_ts = ts(-30) — anchors for v1 confluence
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from ict_trader.bias_engine.daily import BiasDirection
from ict_trader.entry_engine.base import EntryDetectorError
from ict_trader.entry_engine.models import (
    OTESpecificFlags,
    SetupModel,
    SetupState,
)
from ict_trader.entry_engine.ote import OTEEntryConfig, OTEEntryDetector
from ict_trader.pda_engine.models import (
    FVG,
    FVGDirection,
    HTFPDAOverlapState,
    InducementState,
    LiquidityPoolType,
    LiquiditySweepState,
    OBState,
    OrderBlock,
    OTEZone,
    OTEZoneState,
    SMTDivergenceState,
    StructureEventType,
)
from ict_trader.time_engine.models import KillzoneTier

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


def test_neutral_bias_still_emits_with_bias_aligned_none() -> None:
    """INN-199 弹性原则 (2026-05-08 lock): NEUTRAL bias is no longer a hard
    gate. Setup direction comes from OTEZone.direction; bias becomes a soft
    quality flag (bias_aligned=None per Decision #25 None ≠ False)."""
    snap = fx.snapshot(otes=[_bull_ote()], fvgs=[_bull_fvg_in_zone()])
    setups = OTEEntryDetector().detect(snap, fx.daily_bias(direction=BiasDirection.NEUTRAL))
    assert len(setups) == 1
    setup = setups[0]
    assert setup.state == SetupState.ARMED
    assert setup.direction == FVGDirection.BULLISH
    assert setup.quality_flags.bias_aligned is None


def test_no_active_ote_zones_returns_empty() -> None:
    snap = fx.snapshot(fvgs=[_bull_fvg_in_zone()])
    assert OTEEntryDetector().detect(snap, fx.daily_bias()) == []


def test_ote_atom_direction_mismatch_filtered() -> None:
    """INN-199 弹性原则: setup direction comes from OTEZone.direction; the
    confluence FVG/OB must match that direction. Bearish OTE + bullish FVG
    → step-4 confluence list empty → no emit (regardless of bias)."""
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
    # v1: OTE-specific fields moved to OTESpecificFlags (W1-01 directive).
    assert q.dealing_range_clear is None
    assert q.overlap_size_ticks is None
    assert q.entered_at_sweet_spot is None
    sf = s.specific_flags
    assert isinstance(sf, OTESpecificFlags)
    assert sf.model_name == SetupModel.OTE
    assert sf.dealing_range_clear is True
    # OTE zone size = 17976 - 17942 = 34 → 136 ticks @ 0.25
    assert sf.overlap_size_ticks == 136
    assert sf.entered_at_sweet_spot is None  # backfilled at fill time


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


# ---------------------------------------------------------------------------
# v1 (INN-171) — OTESpecificFlags shape
# ---------------------------------------------------------------------------


def test_specific_flags_default_all_none_matches_minimal_v0_path() -> None:
    """v1 minimal path: no Inducement / TimingContext / SMT / HTF overlap fed
    → all four new flags are None (per Decision #21 None convention)."""
    snap = fx.snapshot(otes=[_bull_ote()], fvgs=[_bull_fvg_in_zone()])
    s = OTEEntryDetector().detect(snap, fx.daily_bias())[0]
    sf = s.specific_flags
    assert isinstance(sf, OTESpecificFlags)
    assert sf.prior_inducement_swept is None
    assert sf.in_killzone_tier is None
    assert sf.smt_divergence_present is None
    assert sf.at_htf_pda_overlap is None
    # Legacy v0 helpers — None when the upstream layer is missing entirely
    assert sf.had_recent_sweep is None  # no sweeps fed
    assert sf.had_recent_mss is None  # no structure events fed


def test_specific_flags_carry_legacy_v0_helpers_when_atoms_present() -> None:
    """had_recent_{sweep,mss} flip True via existing v0 helpers when their
    respective atoms are present in the lookback."""
    snap = fx.snapshot(
        otes=[_bull_ote()],
        fvgs=[_bull_fvg_in_zone()],
        sweeps=[
            fx.liquidity_sweep(
                direction=FVGDirection.BEARISH,  # opposite-side stop hunt
                pool_price=Decimal("17880"),
                swept_offset=-55,
                state=LiquiditySweepState.CLASSIFIED,
                had_reversal=True,
            )
        ],
        events=[
            fx.structure_event(
                event_type=StructureEventType.MSS,
                direction=FVGDirection.BULLISH,
                swing_price=Decimal("18095"),
                trigger_offset=-25,
            )
        ],
    )
    s = OTEEntryDetector().detect(snap, fx.daily_bias())[0]
    sf = s.specific_flags
    assert isinstance(sf, OTESpecificFlags)
    assert sf.had_recent_sweep is True
    assert sf.had_recent_mss is True
    assert sf.overlap_size_ticks == 136
    assert sf.dealing_range_clear is True


def test_specific_flags_dealing_range_clear_always_true_when_zone_active() -> None:
    """OTEZone presence implies a complete swing-leg pair → dealing_range_clear=True."""
    snap = fx.snapshot(otes=[_bull_ote()], fvgs=[_bull_fvg_in_zone()])
    s = OTEEntryDetector().detect(snap, fx.daily_bias())[0]
    sf = s.specific_flags
    assert isinstance(sf, OTESpecificFlags)
    assert sf.dealing_range_clear is True


def test_specific_flags_entered_at_sweet_spot_is_none_at_armed() -> None:
    """ARMED-only emit: actual fill price is unknown, so entered_at_sweet_spot
    stays None (v1+ Order Engine backfills True/False at fill time)."""
    snap = fx.snapshot(otes=[_bull_ote()], fvgs=[_bull_fvg_in_zone()])
    s = OTEEntryDetector().detect(snap, fx.daily_bias())[0]
    sf = s.specific_flags
    assert isinstance(sf, OTESpecificFlags)
    assert sf.entered_at_sweet_spot is None


def test_quality_flags_no_longer_carry_ote_specific_legacy_fields() -> None:
    """W1-01 isolation: OTE detector stops populating overlap_size_ticks /
    dealing_range_clear / entered_at_sweet_spot on SetupQualityFlags. Those
    fields stay on SetupQualityFlags only for ConfluenceEngine calculator
    back-compat (W3-01 wave-3+ migration)."""
    snap = fx.snapshot(otes=[_bull_ote()], fvgs=[_bull_fvg_in_zone()])
    s = OTEEntryDetector().detect(snap, fx.daily_bias())[0]
    q = s.quality_flags
    assert q.overlap_size_ticks is None
    assert q.dealing_range_clear is None
    assert q.entered_at_sweet_spot is None


# ---------------------------------------------------------------------------
# v1 — prior_inducement_swept
# ---------------------------------------------------------------------------


def test_prior_inducement_swept_true_for_directional_swept_inside_lookback() -> None:
    """SWEPT bullish Inducement, swept inside the 60min window before
    OTEZone leg_end_ts (leg_end_ts=-30; sweep at -32) → flag True + ref captured."""
    snap = fx.snapshot(
        otes=[_bull_ote()],
        fvgs=[_bull_fvg_in_zone()],
        inducements=[
            fx.inducement(
                direction=FVGDirection.BULLISH,
                minor_swing_price=Decimal("17870"),
                key_level_price=Decimal("17880"),
                minor_swing_offset=-35,
                key_level_offset=-45,
                state=InducementState.SWEPT,
                swept_offset=-32,
            )
        ],
    )
    s = OTEEntryDetector().detect(snap, fx.daily_bias())[0]
    sf = s.specific_flags
    assert isinstance(sf, OTESpecificFlags)
    assert sf.prior_inducement_swept is True
    assert "inducement" in s.supporting_atom_refs
    assert any("prior_inducement_swept=True" in line for line in s.explain)


def test_prior_inducement_swept_false_when_only_pending_inducement() -> None:
    """A PENDING inducement (not yet swept) does not light the flag — but
    its presence flips None → False per the three-valued contract."""
    snap = fx.snapshot(
        otes=[_bull_ote()],
        fvgs=[_bull_fvg_in_zone()],
        inducements=[
            fx.inducement(
                direction=FVGDirection.BULLISH,
                minor_swing_price=Decimal("17870"),
                key_level_price=Decimal("17880"),
                minor_swing_offset=-35,
                key_level_offset=-45,
                state=InducementState.PENDING,
                swept_offset=None,
            )
        ],
    )
    s = OTEEntryDetector().detect(snap, fx.daily_bias())[0]
    sf = s.specific_flags
    assert isinstance(sf, OTESpecificFlags)
    assert sf.prior_inducement_swept is False
    assert "inducement" not in s.supporting_atom_refs


def test_prior_inducement_swept_false_when_direction_mismatch() -> None:
    """Bearish-direction SWEPT inducement on a bullish setup → flag False."""
    snap = fx.snapshot(
        otes=[_bull_ote()],
        fvgs=[_bull_fvg_in_zone()],
        inducements=[
            fx.inducement(
                direction=FVGDirection.BEARISH,
                minor_swing_price=Decimal("18130"),
                key_level_price=Decimal("18120"),
                minor_swing_offset=-35,
                key_level_offset=-45,
                state=InducementState.SWEPT,
                swept_offset=-32,
            )
        ],
    )
    s = OTEEntryDetector().detect(snap, fx.daily_bias())[0]
    sf = s.specific_flags
    assert isinstance(sf, OTESpecificFlags)
    assert sf.prior_inducement_swept is False


def test_prior_inducement_swept_false_when_outside_lookback_window() -> None:
    """SWEPT bullish inducement but sweep happened > 60min before leg_end_ts
    → outside confluence window → flag False."""
    snap = fx.snapshot(
        otes=[_bull_ote()],
        fvgs=[_bull_fvg_in_zone()],
        inducements=[
            fx.inducement(
                direction=FVGDirection.BULLISH,
                minor_swing_price=Decimal("17870"),
                key_level_price=Decimal("17880"),
                minor_swing_offset=-200,
                key_level_offset=-220,
                state=InducementState.SWEPT,
                swept_offset=-180,
            )
        ],
    )
    s = OTEEntryDetector().detect(snap, fx.daily_bias())[0]
    sf = s.specific_flags
    assert isinstance(sf, OTESpecificFlags)
    assert sf.prior_inducement_swept is False


def test_prior_inducement_swept_none_when_no_inducement_layer_fed() -> None:
    """No inducement atoms in snapshot → flag None (layer not provided)."""
    snap = fx.snapshot(otes=[_bull_ote()], fvgs=[_bull_fvg_in_zone()])
    s = OTEEntryDetector().detect(snap, fx.daily_bias())[0]
    sf = s.specific_flags
    assert isinstance(sf, OTESpecificFlags)
    assert sf.prior_inducement_swept is None


# ---------------------------------------------------------------------------
# v1 — in_killzone_tier
# ---------------------------------------------------------------------------


def test_in_killzone_tier_passthrough_when_timing_context_provided() -> None:
    snap = fx.snapshot(
        otes=[_bull_ote()],
        fvgs=[_bull_fvg_in_zone()],
        timing_ctx=fx.timing_context(in_killzone=KillzoneTier.NY_AM),
    )
    s = OTEEntryDetector().detect(snap, fx.daily_bias())[0]
    sf = s.specific_flags
    assert isinstance(sf, OTESpecificFlags)
    assert sf.in_killzone_tier == KillzoneTier.NY_AM
    assert any("in_killzone_tier=ny_am" in line for line in s.explain)


def test_in_killzone_tier_none_when_dead_zone_passthrough() -> None:
    """Dead-zone snapshot (in_killzone=None) → flag None (None == data fed
    but tier inactive — same shape as no engine fed since both yield None)."""
    snap = fx.snapshot(
        otes=[_bull_ote()],
        fvgs=[_bull_fvg_in_zone()],
        timing_ctx=fx.timing_context(in_killzone=None, active_killzone_id=None),
    )
    s = OTEEntryDetector().detect(snap, fx.daily_bias())[0]
    sf = s.specific_flags
    assert isinstance(sf, OTESpecificFlags)
    assert sf.in_killzone_tier is None


def test_in_killzone_tier_does_not_gate_setup_emit_outside_killzone() -> None:
    """Patrick lock: any KZ tier or no tier → still ARMED (soft confluence)."""
    snap = fx.snapshot(
        otes=[_bull_ote()],
        fvgs=[_bull_fvg_in_zone()],
        timing_ctx=fx.timing_context(in_killzone=None, active_killzone_id=None),
    )
    setups = OTEEntryDetector().detect(snap, fx.daily_bias())
    assert len(setups) == 1
    assert setups[0].state == SetupState.ARMED


# ---------------------------------------------------------------------------
# v1 — smt_divergence_present
# ---------------------------------------------------------------------------


def test_smt_divergence_present_true_for_matching_direction_and_lookback() -> None:
    """CONFIRMED bullish SMT anchored before leg_end_ts (-30) → flag True + ref."""
    snap = fx.snapshot(
        otes=[_bull_ote()],
        fvgs=[_bull_fvg_in_zone()],
        smt_divergences=[
            fx.smt_divergence(
                direction=FVGDirection.BULLISH,
                primary_a_price=Decimal("17870"),
                primary_b_price=Decimal("17860"),
                primary_opposing_price=Decimal("17890"),
                secondary_a_price=Decimal("17870"),
                secondary_b_price=Decimal("17870"),
                primary_a_offset=-50,
                primary_b_offset=-35,
                primary_opposing_offset=-45,
                state=SMTDivergenceState.CONFIRMED,
                confirmed_offset=-32,
            )
        ],
    )
    s = OTEEntryDetector().detect(snap, fx.daily_bias())[0]
    sf = s.specific_flags
    assert isinstance(sf, OTESpecificFlags)
    assert sf.smt_divergence_present is True
    assert "smt_divergence" in s.supporting_atom_refs
    assert any("smt_divergence_present=True" in line for line in s.explain)


def test_smt_divergence_present_false_when_direction_mismatch() -> None:
    """Bearish SMT against a bullish setup → flag False (data fed, inverse signal)."""
    snap = fx.snapshot(
        otes=[_bull_ote()],
        fvgs=[_bull_fvg_in_zone()],
        smt_divergences=[
            fx.smt_divergence(
                direction=FVGDirection.BEARISH,
                primary_a_price=Decimal("18130"),
                primary_b_price=Decimal("18140"),
                primary_opposing_price=Decimal("18110"),
                secondary_a_price=Decimal("18130"),
                secondary_b_price=Decimal("18130"),
                primary_a_offset=-50,
                primary_b_offset=-35,
                primary_opposing_offset=-45,
                state=SMTDivergenceState.CONFIRMED,
                confirmed_offset=-32,
            )
        ],
    )
    s = OTEEntryDetector().detect(snap, fx.daily_bias())[0]
    sf = s.specific_flags
    assert isinstance(sf, OTESpecificFlags)
    assert sf.smt_divergence_present is False


def test_smt_divergence_pending_state_still_lights_flag() -> None:
    """A PENDING SMT (intermarket asymmetry detected, primary not yet closed
    through opposing) is still soft confluence — still flips True."""
    snap = fx.snapshot(
        otes=[_bull_ote()],
        fvgs=[_bull_fvg_in_zone()],
        smt_divergences=[
            fx.smt_divergence(
                direction=FVGDirection.BULLISH,
                primary_a_price=Decimal("17870"),
                primary_b_price=Decimal("17860"),
                primary_opposing_price=Decimal("17890"),
                secondary_a_price=Decimal("17870"),
                secondary_b_price=Decimal("17870"),
                primary_a_offset=-50,
                primary_b_offset=-35,
                primary_opposing_offset=-45,
                state=SMTDivergenceState.PENDING,
                confirmed_offset=None,
            )
        ],
    )
    s = OTEEntryDetector().detect(snap, fx.daily_bias())[0]
    sf = s.specific_flags
    assert isinstance(sf, OTESpecificFlags)
    assert sf.smt_divergence_present is True


def test_smt_divergence_present_false_when_outside_lookback() -> None:
    """SMT confirmed > 60min before leg_end_ts → outside window → flag False."""
    snap = fx.snapshot(
        otes=[_bull_ote()],
        fvgs=[_bull_fvg_in_zone()],
        smt_divergences=[
            fx.smt_divergence(
                direction=FVGDirection.BULLISH,
                primary_a_price=Decimal("17870"),
                primary_b_price=Decimal("17860"),
                primary_opposing_price=Decimal("17890"),
                secondary_a_price=Decimal("17870"),
                secondary_b_price=Decimal("17870"),
                primary_a_offset=-200,
                primary_b_offset=-180,
                primary_opposing_offset=-190,
                state=SMTDivergenceState.CONFIRMED,
                confirmed_offset=-170,
            )
        ],
    )
    s = OTEEntryDetector().detect(snap, fx.daily_bias())[0]
    sf = s.specific_flags
    assert isinstance(sf, OTESpecificFlags)
    assert sf.smt_divergence_present is False


def test_smt_divergence_present_none_when_no_smt_layer_fed() -> None:
    """No SMT atoms in snapshot → flag None (layer not provided)."""
    snap = fx.snapshot(otes=[_bull_ote()], fvgs=[_bull_fvg_in_zone()])
    s = OTEEntryDetector().detect(snap, fx.daily_bias())[0]
    sf = s.specific_flags
    assert isinstance(sf, OTESpecificFlags)
    assert sf.smt_divergence_present is None


# ---------------------------------------------------------------------------
# v1 — at_htf_pda_overlap
# ---------------------------------------------------------------------------


def test_at_htf_pda_overlap_true_when_active_overlap_covers_entry() -> None:
    """Active HTF overlap zone [17955, 17965] covers entry 17959 → flag True."""
    snap = fx.snapshot(
        otes=[_bull_ote()],
        fvgs=[_bull_fvg_in_zone()],
        htf_pda_overlaps=[fx.htf_pda_overlap(top=Decimal("17965"), bottom=Decimal("17955"))],
    )
    s = OTEEntryDetector().detect(snap, fx.daily_bias())[0]
    sf = s.specific_flags
    assert isinstance(sf, OTESpecificFlags)
    assert sf.at_htf_pda_overlap is True
    assert "htf_pda_overlap" in s.supporting_atom_refs
    assert any("at_htf_pda_overlap=True" in line for line in s.explain)


def test_at_htf_pda_overlap_false_when_overlap_does_not_cover_entry() -> None:
    """Active HTF overlap [18020, 18030] doesn't cover entry 17959 → flag False
    (data fed, but geometry mismatch)."""
    snap = fx.snapshot(
        otes=[_bull_ote()],
        fvgs=[_bull_fvg_in_zone()],
        htf_pda_overlaps=[fx.htf_pda_overlap(top=Decimal("18030"), bottom=Decimal("18020"))],
    )
    s = OTEEntryDetector().detect(snap, fx.daily_bias())[0]
    sf = s.specific_flags
    assert isinstance(sf, OTESpecificFlags)
    assert sf.at_htf_pda_overlap is False
    assert "htf_pda_overlap" not in s.supporting_atom_refs


def test_at_htf_pda_overlap_false_when_overlap_consumed() -> None:
    """CONSUMED overlap is ignored — even though it covers entry geometrically."""
    snap = fx.snapshot(
        otes=[_bull_ote()],
        fvgs=[_bull_fvg_in_zone()],
        htf_pda_overlaps=[
            fx.htf_pda_overlap(
                top=Decimal("17965"),
                bottom=Decimal("17955"),
                state=HTFPDAOverlapState.CONSUMED,
                consumed_offset=-1,
            )
        ],
    )
    s = OTEEntryDetector().detect(snap, fx.daily_bias())[0]
    sf = s.specific_flags
    assert isinstance(sf, OTESpecificFlags)
    assert sf.at_htf_pda_overlap is False


def test_at_htf_pda_overlap_none_when_no_overlap_layer_fed() -> None:
    """No HTF PDA overlaps in snapshot → flag None (layer not provided)."""
    snap = fx.snapshot(otes=[_bull_ote()], fvgs=[_bull_fvg_in_zone()])
    s = OTEEntryDetector().detect(snap, fx.daily_bias())[0]
    sf = s.specific_flags
    assert isinstance(sf, OTESpecificFlags)
    assert sf.at_htf_pda_overlap is None


# ---------------------------------------------------------------------------
# v1 — soft confluence does not gate ARMED (Patrick 弹性原则)
# ---------------------------------------------------------------------------


def test_no_v1_inputs_still_arms_setup() -> None:
    """Empty inducements / SMT / overlap / timing → still ARMED (soft only)."""
    snap = fx.snapshot(otes=[_bull_ote()], fvgs=[_bull_fvg_in_zone()])
    setups = OTEEntryDetector().detect(snap, fx.daily_bias())
    assert len(setups) == 1
    assert setups[0].state == SetupState.ARMED


def test_negative_v1_signals_still_arm_setup() -> None:
    """All four v1 flags negative (False or None) → still ARMED — flags do not gate."""
    snap = fx.snapshot(
        otes=[_bull_ote()],
        fvgs=[_bull_fvg_in_zone()],
        inducements=[
            fx.inducement(
                direction=FVGDirection.BEARISH,  # wrong direction
                minor_swing_price=Decimal("18130"),
                key_level_price=Decimal("18120"),
                state=InducementState.SWEPT,
            )
        ],
        smt_divergences=[
            fx.smt_divergence(
                direction=FVGDirection.BEARISH,  # wrong direction
                primary_a_price=Decimal("18130"),
                primary_b_price=Decimal("18140"),
                primary_opposing_price=Decimal("18110"),
                secondary_a_price=Decimal("18130"),
                secondary_b_price=Decimal("18130"),
            )
        ],
        htf_pda_overlaps=[fx.htf_pda_overlap(top=Decimal("18030"), bottom=Decimal("18020"))],
        timing_ctx=fx.timing_context(in_killzone=None, active_killzone_id=None),
    )
    setups = OTEEntryDetector().detect(snap, fx.daily_bias())
    assert len(setups) == 1
    assert setups[0].state == SetupState.ARMED
    sf = setups[0].specific_flags
    assert isinstance(sf, OTESpecificFlags)
    assert sf.prior_inducement_swept is False
    assert sf.smt_divergence_present is False
    assert sf.at_htf_pda_overlap is False
    assert sf.in_killzone_tier is None


def test_all_v1_flags_combined_emit_full_quality_picture() -> None:
    """All four v1 flags True simultaneously — exercise the combined path."""
    snap = fx.snapshot(
        otes=[_bull_ote()],
        fvgs=[_bull_fvg_in_zone()],
        inducements=[
            fx.inducement(
                direction=FVGDirection.BULLISH,
                minor_swing_price=Decimal("17870"),
                key_level_price=Decimal("17880"),
                minor_swing_offset=-35,
                key_level_offset=-45,
                state=InducementState.SWEPT,
                swept_offset=-32,
            )
        ],
        smt_divergences=[
            fx.smt_divergence(
                direction=FVGDirection.BULLISH,
                primary_a_price=Decimal("17870"),
                primary_b_price=Decimal("17860"),
                primary_opposing_price=Decimal("17890"),
                secondary_a_price=Decimal("17870"),
                secondary_b_price=Decimal("17870"),
                primary_a_offset=-50,
                primary_b_offset=-35,
                primary_opposing_offset=-45,
                state=SMTDivergenceState.CONFIRMED,
                confirmed_offset=-32,
            )
        ],
        htf_pda_overlaps=[fx.htf_pda_overlap(top=Decimal("17965"), bottom=Decimal("17955"))],
        timing_ctx=fx.timing_context(in_killzone=KillzoneTier.NY_AM),
    )
    s = OTEEntryDetector().detect(snap, fx.daily_bias())[0]
    sf = s.specific_flags
    assert isinstance(sf, OTESpecificFlags)
    assert sf.prior_inducement_swept is True
    assert sf.smt_divergence_present is True
    assert sf.at_htf_pda_overlap is True
    assert sf.in_killzone_tier == KillzoneTier.NY_AM
    assert {"inducement", "smt_divergence", "htf_pda_overlap"} <= set(s.supporting_atom_refs)


# ---------------------------------------------------------------------------
# v1 — Setup discriminator validation (OTE arm)
# ---------------------------------------------------------------------------


def test_setup_specific_flags_discriminator_rejects_unicorn_on_ote_setup() -> None:
    """Layer 3 fail-closed: Setup(model_name=OTE, specific_flags=UnicornSpecificFlags)
    raises (cross-model leakage cannot land in the frozen ledger)."""
    from datetime import UTC, datetime
    from uuid import uuid4

    from ict_trader.entry_engine import (
        Setup,
        SetupQualityFlags,
        UnicornSpecificFlags,
    )
    from ict_trader.market_structure.models import Direction

    with pytest.raises(ValueError, match="discriminator mismatch"):
        Setup(
            model_name=SetupModel.OTE,
            symbol="MNQ",
            timeframe=fx.TF,
            direction=Direction.BULLISH,
            formation_ts=datetime(2026, 5, 7, tzinfo=UTC),
            entry_price=Decimal("18000"),
            sl_price=Decimal("17995"),
            tp1_price=Decimal("18010"),
            tp2_price=Decimal("18020"),
            supporting_atom_refs={"ote_zone": uuid4()},
            quality_flags=SetupQualityFlags(bias_aligned=True),
            specific_flags=UnicornSpecificFlags(overlap_size_ticks=10),
            explain=["test"],
        )


def test_setup_specific_flags_discriminator_rejects_ote_on_unicorn_setup() -> None:
    """Mirror direction: OTESpecificFlags on Unicorn setup also rejected."""
    from datetime import UTC, datetime
    from uuid import uuid4

    from ict_trader.entry_engine import Setup, SetupQualityFlags
    from ict_trader.market_structure.models import Direction

    with pytest.raises(ValueError, match="discriminator mismatch"):
        Setup(
            model_name=SetupModel.UNICORN,
            symbol="MNQ",
            timeframe=fx.TF,
            direction=Direction.BULLISH,
            formation_ts=datetime(2026, 5, 7, tzinfo=UTC),
            entry_price=Decimal("18000"),
            sl_price=Decimal("17995"),
            tp1_price=Decimal("18010"),
            tp2_price=Decimal("18020"),
            supporting_atom_refs={"breaker": uuid4()},
            quality_flags=SetupQualityFlags(bias_aligned=True),
            specific_flags=OTESpecificFlags(overlap_size_ticks=10),
            explain=["test"],
        )


def test_setup_specific_flags_default_none_keeps_v0_compat_for_ote() -> None:
    """v0 fixture path: specific_flags omitted → None (back-compat)."""
    from datetime import UTC, datetime
    from uuid import uuid4

    from ict_trader.entry_engine import Setup, SetupQualityFlags
    from ict_trader.market_structure.models import Direction

    setup = Setup(
        model_name=SetupModel.OTE,
        symbol="MNQ",
        timeframe=fx.TF,
        direction=Direction.BULLISH,
        formation_ts=datetime(2026, 5, 7, tzinfo=UTC),
        entry_price=Decimal("18000"),
        sl_price=Decimal("17995"),
        tp1_price=Decimal("18010"),
        tp2_price=Decimal("18020"),
        supporting_atom_refs={"ote_zone": uuid4()},
        quality_flags=SetupQualityFlags(bias_aligned=True),
        explain=["v0 fixture"],
    )
    assert setup.specific_flags is None


def test_specific_flags_bearish_setup_carries_correct_zone_size() -> None:
    """Bearish OTE [18024, 18058] → 34pt → 136 ticks @ 0.25 — same as bullish."""
    snap = fx.snapshot(
        otes=[_bear_ote()],
        fvgs=[_bear_fvg_in_zone()],
    )
    s = OTEEntryDetector().detect(snap, fx.daily_bias(direction=BiasDirection.BEARISH))[0]
    sf = s.specific_flags
    assert isinstance(sf, OTESpecificFlags)
    assert sf.overlap_size_ticks == 136
    assert sf.dealing_range_clear is True


def test_explain_does_not_mention_v1_flags_when_negative() -> None:
    """When v1 flags are False/None, explain trail does NOT echo them — only
    True flags (positive confluence) appear, mirroring v0 had_recent_* style."""
    snap = fx.snapshot(otes=[_bull_ote()], fvgs=[_bull_fvg_in_zone()])
    s = OTEEntryDetector().detect(snap, fx.daily_bias())[0]
    joined = "\n".join(s.explain)
    assert "prior_inducement_swept" not in joined
    assert "smt_divergence_present" not in joined
    assert "at_htf_pda_overlap" not in joined
    assert "in_killzone_tier" not in joined


# ---------------------------------------------------------------------------
# INN-199 — bias soft confluence (NEUTRAL no-hard-gate + three-valued)
# ---------------------------------------------------------------------------


def test_neutral_bias_emits_short_setup_with_bias_aligned_none() -> None:
    """NEUTRAL bias + bearish OTE geometry → still emits ARMED bearish
    setup with bias_aligned=None (atom-driven direction; bias is soft)."""
    snap = fx.snapshot(otes=[_bear_ote()], fvgs=[_bear_fvg_in_zone()])
    setups = OTEEntryDetector().detect(
        snap, fx.daily_bias(direction=BiasDirection.NEUTRAL, dol=Decimal("17800"))
    )
    assert len(setups) == 1
    s = setups[0]
    assert s.direction == FVGDirection.BEARISH
    assert s.state == SetupState.ARMED
    assert s.quality_flags.bias_aligned is None


def test_opposing_bias_still_emits_with_bias_aligned_false() -> None:
    """Bearish bias + bullish OTE geometry → emits ARMED bullish setup with
    bias_aligned=False (still a setup; bias is a soft confluence flag, not
    a reject — ConfluenceEngine bias_alignment subscore down-weighs it)."""
    snap = fx.snapshot(otes=[_bull_ote()], fvgs=[_bull_fvg_in_zone()])
    setups = OTEEntryDetector().detect(
        snap, fx.daily_bias(direction=BiasDirection.BEARISH, dol=None)
    )
    assert len(setups) == 1
    s = setups[0]
    assert s.direction == FVGDirection.BULLISH
    assert s.state == SetupState.ARMED
    assert s.quality_flags.bias_aligned is False
    assert any("opposes OTE direction" in line for line in s.explain)


def test_matching_bias_emits_with_bias_aligned_true() -> None:
    """Bullish bias + bullish OTE geometry → bias_aligned=True (regression
    coverage for the matching path which is the v0 happy path)."""
    snap = fx.snapshot(otes=[_bull_ote()], fvgs=[_bull_fvg_in_zone()])
    setups = OTEEntryDetector().detect(
        snap, fx.daily_bias(direction=BiasDirection.BULLISH)
    )
    assert len(setups) == 1
    s = setups[0]
    assert s.quality_flags.bias_aligned is True
    assert any("matches OTE direction" in line for line in s.explain)


def test_neutral_bias_emits_both_directions_when_otes_in_both_directions() -> None:
    """Snapshot carries both bullish and bearish OTE+FVG geometry; NEUTRAL
    bias emits one setup per direction (each with bias_aligned=None)."""
    snap = fx.snapshot(
        otes=[_bull_ote(), _bear_ote()],
        fvgs=[_bull_fvg_in_zone(), _bear_fvg_in_zone()],
    )
    setups = OTEEntryDetector().detect(
        snap, fx.daily_bias(direction=BiasDirection.NEUTRAL, dol=None)
    )
    directions = {s.direction for s in setups}
    assert directions == {FVGDirection.BULLISH, FVGDirection.BEARISH}
    for s in setups:
        assert s.state == SetupState.ARMED
        assert s.quality_flags.bias_aligned is None
