"""Tests for UnicornEntryDetector v1 (M2 INN-170 wave-3).

Covers the v0 contract verbatim plus the v1 soft-confluence additions:
    - Trigger geometry: BreakerBlock + FVG overlap ≥ min_overlap_ticks
    - Direction filter: bias.direction → only matching atoms emit
    - Trade arithmetic: entry=overlap_ce / SL=overlap_extreme±buffer /
      TP1=nearest opposing pool / TP2=DOL or fallback RR
    - Quality flags: bias_aligned + htf_narrative_clear + near_dol
    - UnicornSpecificFlags: overlap_size_ticks + had_recent_{sweep,mss,
      displacement} + breaker_mss_confirmed + v1 prior_inducement_swept
      + in_killzone_tier + smt_divergence_present + at_htf_pda_overlap
    - Confluence atoms (sweep / MSS / displacement / inducement / SMT /
      HTF PDA overlap) appear in explain + refs when present in the
      lookback window before Breaker.formed_ts
    - v1 soft-confluence is NEVER an emit gate (any KZ tier / no SMT /
      no inducement / no overlap → still ARMED if Breaker∩FVG geom holds)
    - Snapshot consistency: symbol/timeframe mismatch raises EntryDetectorError
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from ict_trader.bias_engine.daily import BiasDirection
from ict_trader.entry_engine.base import EntryDetectorError
from ict_trader.entry_engine.models import (
    SetupModel,
    SetupState,
    UnicornSpecificFlags,
)
from ict_trader.entry_engine.unicorn import (
    UnicornEntryConfig,
    UnicornEntryDetector,
)
from ict_trader.pda_engine.models import (
    FVG,
    BreakerBlock,
    BreakerState,
    FVGDirection,
    FVGState,
    LiquidityPoolType,
    LiquiditySweepState,
    StructureEventType,
)
from ict_trader.time_engine.models import KillzoneTier

from . import _fixtures as fx


# Geometry presets — typed builders (mypy strict can't see through dict-unpack).
# Bullish: Breaker [17995, 18005], FVG [18000, 18010] → overlap [18000, 18005]
# = 5pt = 20 ticks @ 0.25
def _bull_breaker() -> BreakerBlock:
    return fx.breaker(direction=FVGDirection.BULLISH, top=Decimal("18005"), bottom=Decimal("17995"))


def _bull_fvg() -> FVG:
    return fx.fvg(direction=FVGDirection.BULLISH, top=Decimal("18010"), bottom=Decimal("18000"))


# Bearish (mirror): overlap [17995, 18000]
def _bear_breaker() -> BreakerBlock:
    return fx.breaker(direction=FVGDirection.BEARISH, top=Decimal("18005"), bottom=Decimal("17995"))


def _bear_fvg() -> FVG:
    return fx.fvg(direction=FVGDirection.BEARISH, top=Decimal("18000"), bottom=Decimal("17990"))


# ---------------------------------------------------------------------------
# Empty-result cases
# ---------------------------------------------------------------------------


def test_neutral_bias_still_emits_with_bias_aligned_none() -> None:
    """INN-199 弹性原则 (2026-05-08 lock): NEUTRAL bias is no longer a hard
    gate. Setup direction comes from atom geometry; bias becomes a soft
    quality flag (bias_aligned=None per Decision #25 None ≠ False)."""
    snap = fx.snapshot(
        breakers=[_bull_breaker()],
        fvgs=[_bull_fvg()],
    )
    setups = UnicornEntryDetector().detect(snap, fx.daily_bias(direction=BiasDirection.NEUTRAL))
    assert len(setups) == 1
    setup = setups[0]
    assert setup.state == SetupState.ARMED
    assert setup.direction == FVGDirection.BULLISH
    assert setup.quality_flags.bias_aligned is None


def test_no_breakers_returns_empty() -> None:
    snap = fx.snapshot(fvgs=[_bull_fvg()])
    assert UnicornEntryDetector().detect(snap, fx.daily_bias()) == []


def test_no_fvgs_returns_empty() -> None:
    snap = fx.snapshot(breakers=[_bull_breaker()])
    assert UnicornEntryDetector().detect(snap, fx.daily_bias()) == []


def test_breaker_fvg_disjoint_returns_empty() -> None:
    """Breaker [17995, 17999] vs FVG [18001, 18010] — geometric gap."""
    snap = fx.snapshot(
        breakers=[
            fx.breaker(
                direction=FVGDirection.BULLISH, top=Decimal("17999"), bottom=Decimal("17995")
            )
        ],
        fvgs=[
            fx.fvg(direction=FVGDirection.BULLISH, top=Decimal("18010"), bottom=Decimal("18001"))
        ],
    )
    assert UnicornEntryDetector().detect(snap, fx.daily_bias()) == []


def test_overlap_below_min_ticks_returns_empty() -> None:
    """Overlap = 0.25 (1 tick @ 0.25) < min_overlap_ticks=2 → no emit."""
    snap = fx.snapshot(
        breakers=[
            fx.breaker(
                direction=FVGDirection.BULLISH, top=Decimal("18000.25"), bottom=Decimal("17995")
            )
        ],
        fvgs=[
            fx.fvg(direction=FVGDirection.BULLISH, top=Decimal("18010"), bottom=Decimal("18000"))
        ],
    )
    assert UnicornEntryDetector().detect(snap, fx.daily_bias()) == []


def test_breaker_fvg_direction_mismatch_filtered() -> None:
    """INN-199 弹性原则: setup direction comes from atom geometry, so
    Breaker direction must equal FVG direction. Bearish breaker + bullish
    FVG → no overlap iteration matches at either direction → no emit."""
    snap = fx.snapshot(
        breakers=[_bear_breaker()],
        fvgs=[_bull_fvg()],
    )
    assert UnicornEntryDetector().detect(snap, fx.daily_bias()) == []


def test_inactive_breaker_filtered() -> None:
    """Breaker in INVALIDATED state → no emit."""
    snap = fx.snapshot(
        breakers=[
            fx.breaker(
                direction=FVGDirection.BULLISH,
                top=Decimal("18005"),
                bottom=Decimal("17995"),
                state=BreakerState.INVALIDATED,
            )
        ],
        fvgs=[_bull_fvg()],
    )
    assert UnicornEntryDetector().detect(snap, fx.daily_bias()) == []


def test_inverted_fvg_filtered() -> None:
    """FVG in INVERTED state (no longer trade-eligible) → no emit."""
    snap = fx.snapshot(
        breakers=[_bull_breaker()],
        fvgs=[
            fx.fvg(
                direction=FVGDirection.BULLISH,
                top=Decimal("18010"),
                bottom=Decimal("18000"),
                state=FVGState.INVERTED,
            )
        ],
    )
    assert UnicornEntryDetector().detect(snap, fx.daily_bias()) == []


# ---------------------------------------------------------------------------
# Happy path — bullish + bearish trade arithmetic
# ---------------------------------------------------------------------------


def test_bullish_setup_arithmetic_correct() -> None:
    """Overlap [18000, 18005]; entry = 18002.5; SL = 18000 - 4*0.25 = 17999;
    TP1 = nearest BSL above entry; TP2 = DOL when set."""
    snap = fx.snapshot(
        breakers=[_bull_breaker()],
        fvgs=[_bull_fvg()],
        pools=[
            fx.liquidity_pool(pool_type=LiquidityPoolType.BSL, price=Decimal("18030")),
            fx.liquidity_pool(pool_type=LiquidityPoolType.BSL, price=Decimal("18080")),
        ],
    )
    setups = UnicornEntryDetector().detect(snap, fx.daily_bias(dol=Decimal("18100")))
    assert len(setups) == 1
    s = setups[0]
    assert s.model_name == SetupModel.UNICORN
    assert s.direction == FVGDirection.BULLISH
    assert s.state == SetupState.ARMED
    assert s.entry_price == Decimal("18002.5")
    assert s.sl_price == Decimal("17999.0")  # 18000 - 1.0
    assert s.tp1_price == Decimal("18030")  # nearest BSL above
    assert s.tp2_price == Decimal("18100")  # DOL


def test_bearish_setup_arithmetic_correct() -> None:
    """Overlap [17995, 18000]; entry = 17997.5; SL = 18000 + 1.0 = 18001;
    TP1 = nearest SSL below entry; TP2 = DOL."""
    snap = fx.snapshot(
        breakers=[_bear_breaker()],
        fvgs=[_bear_fvg()],
        pools=[
            fx.liquidity_pool(pool_type=LiquidityPoolType.SSL, price=Decimal("17970")),
            fx.liquidity_pool(pool_type=LiquidityPoolType.SSL, price=Decimal("17920")),
        ],
    )
    setups = UnicornEntryDetector().detect(
        snap,
        fx.daily_bias(direction=BiasDirection.BEARISH, dol=Decimal("17900")),
    )
    assert len(setups) == 1
    s = setups[0]
    assert s.direction == FVGDirection.BEARISH
    assert s.entry_price == Decimal("17997.5")
    assert s.sl_price == Decimal("18001.0")
    assert s.tp1_price == Decimal("17970")  # nearest SSL below
    assert s.tp2_price == Decimal("17900")  # DOL


# ---------------------------------------------------------------------------
# TP1 / TP2 selection
# ---------------------------------------------------------------------------


def test_tp1_picks_nearest_pool_when_multiple_present() -> None:
    snap = fx.snapshot(
        breakers=[_bull_breaker()],
        fvgs=[_bull_fvg()],
        pools=[
            fx.liquidity_pool(pool_type=LiquidityPoolType.BSL, price=Decimal("18100")),
            fx.liquidity_pool(pool_type=LiquidityPoolType.BSL, price=Decimal("18020")),
            fx.liquidity_pool(pool_type=LiquidityPoolType.BSL, price=Decimal("18050")),
        ],
    )
    setups = UnicornEntryDetector().detect(snap, fx.daily_bias())
    assert setups[0].tp1_price == Decimal("18020")


def test_tp1_includes_eql_above_entry() -> None:
    """EQH cluster above entry should be considered alongside BSL pools."""
    snap = fx.snapshot(
        breakers=[_bull_breaker()],
        fvgs=[_bull_fvg()],
        eqls=[
            fx.equal_levels(
                levels_type=fx.EqualLevelsType.EQH,
                price_min=Decimal("18014"),
                price_max=Decimal("18016"),
            )
        ],
        pools=[fx.liquidity_pool(pool_type=LiquidityPoolType.BSL, price=Decimal("18100"))],
    )
    setups = UnicornEntryDetector().detect(snap, fx.daily_bias(dol=Decimal("18200")))
    # EQH avg = 18015; BSL=18100 → nearer is EQH
    assert setups[0].tp1_price == Decimal("18015")


def test_tp1_none_when_no_opposing_liquidity() -> None:
    snap = fx.snapshot(
        breakers=[_bull_breaker()],
        fvgs=[_bull_fvg()],
    )
    setups = UnicornEntryDetector().detect(snap, fx.daily_bias())
    assert setups[0].tp1_price is None


def test_tp2_uses_fallback_rr_when_dol_missing() -> None:
    """No DOL → tp2 = entry + 3 * risk = 18002.5 + 3 * 3.5 = 18013."""
    snap = fx.snapshot(
        breakers=[_bull_breaker()],
        fvgs=[_bull_fvg()],
    )
    setups = UnicornEntryDetector().detect(snap, fx.daily_bias(dol=None))
    s = setups[0]
    expected = s.entry_price + Decimal("3.0") * s.risk_per_unit
    assert s.tp2_price == expected


def test_tp2_uses_fallback_rr_when_dol_wrong_side() -> None:
    """Bullish setup but DOL below entry → fallback applies."""
    snap = fx.snapshot(
        breakers=[_bull_breaker()],
        fvgs=[_bull_fvg()],
    )
    setups = UnicornEntryDetector().detect(snap, fx.daily_bias(dol=Decimal("17900")))
    s = setups[0]
    assert s.tp2_price is not None
    assert s.tp2_price > s.entry_price  # not DOL (which is below)


# ---------------------------------------------------------------------------
# Confluence quality flags + supporting refs
# ---------------------------------------------------------------------------


def test_recent_sweep_with_reversal_lights_quality_flag_and_ref() -> None:
    snap = fx.snapshot(
        breakers=[
            fx.breaker(
                direction=FVGDirection.BULLISH,
                top=Decimal("18005"),
                bottom=Decimal("17995"),
                formed_offset=-5,
            )
        ],
        fvgs=[_bull_fvg()],
        sweeps=[
            fx.liquidity_sweep(
                direction=FVGDirection.BEARISH,  # opposite-side sweep before bullish reversal
                pool_price=Decimal("17990"),
                swept_offset=-20,
                state=LiquiditySweepState.CLASSIFIED,
                had_reversal=True,
            )
        ],
    )
    setups = UnicornEntryDetector().detect(snap, fx.daily_bias())
    assert "sweep" in setups[0].supporting_atom_refs
    assert any("had_recent_sweep=True" in line for line in setups[0].explain)


def test_recent_mss_lights_quality_flag_and_ref() -> None:
    snap = fx.snapshot(
        breakers=[
            fx.breaker(
                direction=FVGDirection.BULLISH,
                top=Decimal("18005"),
                bottom=Decimal("17995"),
                formed_offset=-5,
            )
        ],
        fvgs=[_bull_fvg()],
        events=[
            fx.structure_event(
                event_type=StructureEventType.MSS,
                direction=FVGDirection.BULLISH,
                swing_price=Decimal("17990"),
                trigger_offset=-20,
            )
        ],
    )
    setups = UnicornEntryDetector().detect(snap, fx.daily_bias())
    assert "mss" in setups[0].supporting_atom_refs
    assert any("had_recent_mss=True" in line for line in setups[0].explain)


def test_quality_flags_populated_minimal_path() -> None:
    snap = fx.snapshot(
        breakers=[_bull_breaker()],
        fvgs=[_bull_fvg()],
    )
    s = UnicornEntryDetector().detect(snap, fx.daily_bias(confidence=0.8))[0]
    q = s.quality_flags
    assert q.bias_aligned is True
    assert q.htf_narrative_clear is True
    # v1: overlap_size_ticks moved to UnicornSpecificFlags (W1-01 directive)
    assert q.overlap_size_ticks is None
    # near_dol depends on DOL set; here DOL=18100, entry=18002.5,
    # threshold = 0.25*20*6 = 30. |18100-18002.5|=97.5 > 30 → False
    assert q.near_dol is False
    assert isinstance(s.specific_flags, UnicornSpecificFlags)
    assert s.specific_flags.model_name == SetupModel.UNICORN
    assert s.specific_flags.overlap_size_ticks == 20


def test_low_bias_confidence_flips_htf_clear_to_false() -> None:
    snap = fx.snapshot(
        breakers=[_bull_breaker()],
        fvgs=[_bull_fvg()],
    )
    s = UnicornEntryDetector().detect(snap, fx.daily_bias(confidence=0.4))[0]
    assert s.quality_flags.htf_narrative_clear is False


# ---------------------------------------------------------------------------
# Multiple emit + traceability
# ---------------------------------------------------------------------------


def test_multiple_breaker_fvg_pairs_each_emit() -> None:
    """2 active breakers + 2 active FVGs all overlapping → 4 setups."""
    snap = fx.snapshot(
        breakers=[
            _bull_breaker(),
            fx.breaker(
                direction=FVGDirection.BULLISH, top=Decimal("18007"), bottom=Decimal("17997")
            ),
        ],
        fvgs=[
            _bull_fvg(),
            fx.fvg(direction=FVGDirection.BULLISH, top=Decimal("18012"), bottom=Decimal("18002")),
        ],
    )
    setups = UnicornEntryDetector().detect(snap, fx.daily_bias())
    assert len(setups) == 4


def test_explain_trail_is_non_empty_and_contains_atom_ids() -> None:
    snap = fx.snapshot(
        breakers=[_bull_breaker()],
        fvgs=[_bull_fvg()],
    )
    s = UnicornEntryDetector().detect(snap, fx.daily_bias())[0]
    breaker_id = str(s.supporting_atom_refs["breaker"])
    fvg_id = str(s.supporting_atom_refs["fvg"])
    joined = "\n".join(s.explain)
    assert breaker_id in joined
    assert fvg_id in joined


# ---------------------------------------------------------------------------
# Snapshot consistency
# ---------------------------------------------------------------------------


def test_symbol_mismatch_raises() -> None:
    bad_breaker = _bull_breaker()
    snap = fx.snapshot(breakers=[bad_breaker], fvgs=[_bull_fvg()])
    # Force mismatch by constructing a snapshot with wrong symbol
    snap_wrong = snap.model_copy(update={"symbol": "ES"})
    with pytest.raises(EntryDetectorError, match="symbol"):
        UnicornEntryDetector().detect(snap_wrong, fx.daily_bias())


# ---------------------------------------------------------------------------
# Config knobs
# ---------------------------------------------------------------------------


def test_custom_min_overlap_ticks_filters_marginal() -> None:
    cfg = UnicornEntryConfig(min_overlap_ticks=25)  # 5+ ticks not enough
    snap = fx.snapshot(
        breakers=[_bull_breaker()],
        fvgs=[_bull_fvg()],
    )
    assert UnicornEntryDetector(cfg).detect(snap, fx.daily_bias()) == []


# ---------------------------------------------------------------------------
# v1 (INN-170) — UnicornSpecificFlags shape
# ---------------------------------------------------------------------------


def test_specific_flags_default_all_none_matches_minimal_v0_path() -> None:
    """v1 minimal path: no Inducement / TimingContext / SMT / HTF overlap fed
    → all four new flags are None (per Decision #21 None convention)."""
    snap = fx.snapshot(breakers=[_bull_breaker()], fvgs=[_bull_fvg()])
    s = UnicornEntryDetector().detect(snap, fx.daily_bias())[0]
    sf = s.specific_flags
    assert isinstance(sf, UnicornSpecificFlags)
    assert sf.prior_inducement_swept is None
    assert sf.in_killzone_tier is None
    assert sf.smt_divergence_present is None
    assert sf.at_htf_pda_overlap is None
    assert sf.had_recent_sweep is None  # no sweep layer fed at all
    assert sf.had_recent_mss is None
    assert sf.had_recent_displacement is None
    assert sf.breaker_mss_confirmed is None  # fixture default


def test_v0_unicorn_specific_flags_carry_legacy_v0_helpers() -> None:
    """had_recent_{sweep,mss,displacement} populated via existing v0 helpers
    when their respective atoms are present in the lookback."""
    snap = fx.snapshot(
        breakers=[
            fx.breaker(
                direction=FVGDirection.BULLISH,
                top=Decimal("18005"),
                bottom=Decimal("17995"),
                formed_offset=-5,
            )
        ],
        fvgs=[_bull_fvg()],
        sweeps=[
            fx.liquidity_sweep(
                direction=FVGDirection.BEARISH,
                pool_price=Decimal("17990"),
                swept_offset=-20,
                state=LiquiditySweepState.CLASSIFIED,
                had_reversal=True,
            )
        ],
        events=[
            fx.structure_event(
                event_type=StructureEventType.MSS,
                direction=FVGDirection.BULLISH,
                swing_price=Decimal("17990"),
                trigger_offset=-22,
            )
        ],
        disps=[fx.displacement(direction=FVGDirection.BULLISH, anchor_price=Decimal("17985"))],
    )
    s = UnicornEntryDetector().detect(snap, fx.daily_bias())[0]
    sf = s.specific_flags
    assert isinstance(sf, UnicornSpecificFlags)
    assert sf.had_recent_sweep is True
    assert sf.had_recent_mss is True
    assert sf.had_recent_displacement is True
    assert sf.overlap_size_ticks == 20


def test_breaker_mss_confirmed_passthrough_into_specific_flags() -> None:
    snap = fx.snapshot(
        breakers=[
            fx.breaker(
                direction=FVGDirection.BULLISH,
                top=Decimal("18005"),
                bottom=Decimal("17995"),
                mss_confirmed=True,
            )
        ],
        fvgs=[_bull_fvg()],
    )
    s = UnicornEntryDetector().detect(snap, fx.daily_bias())[0]
    sf = s.specific_flags
    assert isinstance(sf, UnicornSpecificFlags)
    assert sf.breaker_mss_confirmed is True


# ---------------------------------------------------------------------------
# v1 — prior_inducement_swept
# ---------------------------------------------------------------------------


def test_prior_inducement_swept_true_for_directional_swept_inside_lookback() -> None:
    """SWEPT bullish Inducement, swept inside the 60min window before Breaker
    (Breaker formed at -5min, sweep at -22min) → flag True + ref captured."""
    snap = fx.snapshot(
        breakers=[
            fx.breaker(
                direction=FVGDirection.BULLISH,
                top=Decimal("18005"),
                bottom=Decimal("17995"),
                formed_offset=-5,
            )
        ],
        fvgs=[_bull_fvg()],
        inducements=[
            fx.inducement(
                direction=FVGDirection.BULLISH,
                minor_swing_price=Decimal("17970"),
                key_level_price=Decimal("17980"),
                minor_swing_offset=-25,
                key_level_offset=-40,
                state=fx.InducementState.SWEPT,
                swept_offset=-22,
            )
        ],
    )
    s = UnicornEntryDetector().detect(snap, fx.daily_bias())[0]
    sf = s.specific_flags
    assert isinstance(sf, UnicornSpecificFlags)
    assert sf.prior_inducement_swept is True
    assert "inducement" in s.supporting_atom_refs
    assert any("prior_inducement_swept=True" in line for line in s.explain)


def test_prior_inducement_swept_false_when_only_pending_inducement() -> None:
    """A PENDING inducement (not yet swept) does not light the flag — but
    its presence flips None → False per the three-valued contract."""
    snap = fx.snapshot(
        breakers=[
            fx.breaker(
                direction=FVGDirection.BULLISH,
                top=Decimal("18005"),
                bottom=Decimal("17995"),
                formed_offset=-5,
            )
        ],
        fvgs=[_bull_fvg()],
        inducements=[
            fx.inducement(
                direction=FVGDirection.BULLISH,
                minor_swing_price=Decimal("17970"),
                key_level_price=Decimal("17980"),
                minor_swing_offset=-25,
                key_level_offset=-40,
                state=fx.InducementState.PENDING,
                swept_offset=None,
            )
        ],
    )
    s = UnicornEntryDetector().detect(snap, fx.daily_bias())[0]
    sf = s.specific_flags
    assert isinstance(sf, UnicornSpecificFlags)
    assert sf.prior_inducement_swept is False
    assert "inducement" not in s.supporting_atom_refs


def test_prior_inducement_swept_false_when_direction_mismatch() -> None:
    """Bearish-direction SWEPT inducement on a bullish setup → flag False."""
    snap = fx.snapshot(
        breakers=[_bull_breaker()],
        fvgs=[_bull_fvg()],
        inducements=[
            fx.inducement(
                direction=FVGDirection.BEARISH,
                minor_swing_price=Decimal("18030"),
                key_level_price=Decimal("18020"),
                state=fx.InducementState.SWEPT,
            )
        ],
    )
    s = UnicornEntryDetector().detect(snap, fx.daily_bias())[0]
    sf = s.specific_flags
    assert isinstance(sf, UnicornSpecificFlags)
    assert sf.prior_inducement_swept is False


def test_prior_inducement_swept_false_when_outside_lookback_window() -> None:
    """SWEPT bullish inducement but Breaker formed > 60min later → outside
    confluence window → flag False."""
    snap = fx.snapshot(
        breakers=[
            fx.breaker(
                direction=FVGDirection.BULLISH,
                top=Decimal("18005"),
                bottom=Decimal("17995"),
                formed_offset=10,  # later
            )
        ],
        fvgs=[_bull_fvg()],
        inducements=[
            fx.inducement(
                direction=FVGDirection.BULLISH,
                minor_swing_price=Decimal("17970"),
                key_level_price=Decimal("17980"),
                minor_swing_offset=-200,
                key_level_offset=-220,
                state=fx.InducementState.SWEPT,
                swept_offset=-180,
            )
        ],
    )
    s = UnicornEntryDetector().detect(snap, fx.daily_bias())[0]
    sf = s.specific_flags
    assert isinstance(sf, UnicornSpecificFlags)
    assert sf.prior_inducement_swept is False


# ---------------------------------------------------------------------------
# v1 — in_killzone_tier
# ---------------------------------------------------------------------------


def test_in_killzone_tier_passthrough_when_timing_context_provided() -> None:
    snap = fx.snapshot(
        breakers=[_bull_breaker()],
        fvgs=[_bull_fvg()],
        timing_ctx=fx.timing_context(in_killzone=KillzoneTier.NY_AM),
    )
    s = UnicornEntryDetector().detect(snap, fx.daily_bias())[0]
    sf = s.specific_flags
    assert isinstance(sf, UnicornSpecificFlags)
    assert sf.in_killzone_tier == KillzoneTier.NY_AM
    assert any("in_killzone_tier=ny_am" in line for line in s.explain)


def test_in_killzone_tier_none_when_dead_zone_passthrough() -> None:
    """Dead-zone snapshot (in_killzone=None) → flag None (None == data fed
    but tier inactive — same shape as no engine fed since both yield None)."""
    snap = fx.snapshot(
        breakers=[_bull_breaker()],
        fvgs=[_bull_fvg()],
        timing_ctx=fx.timing_context(in_killzone=None, active_killzone_id=None),
    )
    s = UnicornEntryDetector().detect(snap, fx.daily_bias())[0]
    sf = s.specific_flags
    assert isinstance(sf, UnicornSpecificFlags)
    assert sf.in_killzone_tier is None


def test_in_killzone_tier_does_not_gate_setup_emit_outside_killzone() -> None:
    """Patrick lock: any KZ tier or no tier → still ARMED (soft confluence)."""
    snap = fx.snapshot(
        breakers=[_bull_breaker()],
        fvgs=[_bull_fvg()],
        timing_ctx=fx.timing_context(in_killzone=None, active_killzone_id=None),
    )
    setups = UnicornEntryDetector().detect(snap, fx.daily_bias())
    assert len(setups) == 1
    assert setups[0].state == SetupState.ARMED


# ---------------------------------------------------------------------------
# v1 — smt_divergence_present
# ---------------------------------------------------------------------------


def test_smt_divergence_present_true_for_matching_direction_and_lookback() -> None:
    """Bullish SMT (primary new LL unconfirmed by secondary) + matching
    bullish setup → flag True + ref captured."""
    snap = fx.snapshot(
        breakers=[
            fx.breaker(
                direction=FVGDirection.BULLISH,
                top=Decimal("18005"),
                bottom=Decimal("17995"),
                formed_offset=-5,
            )
        ],
        fvgs=[_bull_fvg()],
        smt_divergences=[
            fx.smt_divergence(
                direction=FVGDirection.BULLISH,
                primary_a_price=Decimal("17970"),
                primary_b_price=Decimal("17960"),
                primary_opposing_price=Decimal("17985"),
                secondary_a_price=Decimal("17970"),
                secondary_b_price=Decimal("17970"),
                primary_a_offset=-45,
                primary_b_offset=-25,
                primary_opposing_offset=-35,
                state=fx.SMTDivergenceState.CONFIRMED,
                confirmed_offset=-20,
            )
        ],
    )
    s = UnicornEntryDetector().detect(snap, fx.daily_bias())[0]
    sf = s.specific_flags
    assert isinstance(sf, UnicornSpecificFlags)
    assert sf.smt_divergence_present is True
    assert "smt_divergence" in s.supporting_atom_refs
    assert any("smt_divergence_present=True" in line for line in s.explain)


def test_smt_divergence_present_false_when_direction_mismatch() -> None:
    """Bearish SMT against a bullish setup → flag False (data fed, but
    inverse signal)."""
    snap = fx.snapshot(
        breakers=[_bull_breaker()],
        fvgs=[_bull_fvg()],
        smt_divergences=[
            fx.smt_divergence(
                direction=FVGDirection.BEARISH,
                primary_a_price=Decimal("18020"),
                primary_b_price=Decimal("18030"),
                primary_opposing_price=Decimal("18000"),
                secondary_a_price=Decimal("18020"),
                secondary_b_price=Decimal("18020"),
            )
        ],
    )
    s = UnicornEntryDetector().detect(snap, fx.daily_bias())[0]
    sf = s.specific_flags
    assert isinstance(sf, UnicornSpecificFlags)
    assert sf.smt_divergence_present is False


def test_smt_divergence_pending_state_still_lights_flag() -> None:
    """A PENDING SMT (intermarket asymmetry detected, primary not yet closed
    through opposing) is still soft confluence — still flips True."""
    snap = fx.snapshot(
        breakers=[
            fx.breaker(
                direction=FVGDirection.BULLISH,
                top=Decimal("18005"),
                bottom=Decimal("17995"),
                formed_offset=-5,
            )
        ],
        fvgs=[_bull_fvg()],
        smt_divergences=[
            fx.smt_divergence(
                direction=FVGDirection.BULLISH,
                primary_a_price=Decimal("17970"),
                primary_b_price=Decimal("17960"),
                primary_opposing_price=Decimal("17985"),
                secondary_a_price=Decimal("17970"),
                secondary_b_price=Decimal("17970"),
                primary_b_offset=-25,
                state=fx.SMTDivergenceState.PENDING,
                confirmed_offset=None,
            )
        ],
    )
    s = UnicornEntryDetector().detect(snap, fx.daily_bias())[0]
    sf = s.specific_flags
    assert isinstance(sf, UnicornSpecificFlags)
    assert sf.smt_divergence_present is True


# ---------------------------------------------------------------------------
# v1 — at_htf_pda_overlap
# ---------------------------------------------------------------------------


def test_at_htf_pda_overlap_true_when_active_overlap_covers_entry() -> None:
    """Active HTF overlap zone [18001, 18004] covers entry 18002.5 → flag True."""
    snap = fx.snapshot(
        breakers=[_bull_breaker()],
        fvgs=[_bull_fvg()],
        htf_pda_overlaps=[fx.htf_pda_overlap(top=Decimal("18004"), bottom=Decimal("18001"))],
    )
    s = UnicornEntryDetector().detect(snap, fx.daily_bias())[0]
    sf = s.specific_flags
    assert isinstance(sf, UnicornSpecificFlags)
    assert sf.at_htf_pda_overlap is True
    assert "htf_pda_overlap" in s.supporting_atom_refs
    assert any("at_htf_pda_overlap=True" in line for line in s.explain)


def test_at_htf_pda_overlap_false_when_overlap_does_not_cover_entry() -> None:
    """Active HTF overlap zone [18020, 18030] doesn't cover entry 18002.5 →
    flag False (data fed, but geometry mismatch)."""
    snap = fx.snapshot(
        breakers=[_bull_breaker()],
        fvgs=[_bull_fvg()],
        htf_pda_overlaps=[fx.htf_pda_overlap(top=Decimal("18030"), bottom=Decimal("18020"))],
    )
    s = UnicornEntryDetector().detect(snap, fx.daily_bias())[0]
    sf = s.specific_flags
    assert isinstance(sf, UnicornSpecificFlags)
    assert sf.at_htf_pda_overlap is False
    assert "htf_pda_overlap" not in s.supporting_atom_refs


def test_at_htf_pda_overlap_false_when_overlap_consumed() -> None:
    """CONSUMED overlap is ignored — even though it covers entry geometrically.
    Flag False because at least one overlap exists but none active+covering."""
    snap = fx.snapshot(
        breakers=[_bull_breaker()],
        fvgs=[_bull_fvg()],
        htf_pda_overlaps=[
            fx.htf_pda_overlap(
                top=Decimal("18004"),
                bottom=Decimal("18001"),
                state=fx.HTFPDAOverlapState.CONSUMED,
                consumed_offset=-1,
            )
        ],
    )
    s = UnicornEntryDetector().detect(snap, fx.daily_bias())[0]
    sf = s.specific_flags
    assert isinstance(sf, UnicornSpecificFlags)
    assert sf.at_htf_pda_overlap is False


# ---------------------------------------------------------------------------
# v1 — soft confluence does not gate ARMED (Patrick 弹性原则)
# ---------------------------------------------------------------------------


def test_no_v1_inputs_still_arms_setup() -> None:
    """Empty inducements / SMT / overlap / timing → still ARMED (soft only)."""
    snap = fx.snapshot(breakers=[_bull_breaker()], fvgs=[_bull_fvg()])
    setups = UnicornEntryDetector().detect(snap, fx.daily_bias())
    assert len(setups) == 1
    assert setups[0].state == SetupState.ARMED


def test_negative_v1_signals_still_arm_setup() -> None:
    """All four v1 flags False (or None) → still ARMED — flags do not gate."""
    snap = fx.snapshot(
        breakers=[_bull_breaker()],
        fvgs=[_bull_fvg()],
        inducements=[
            fx.inducement(
                direction=FVGDirection.BEARISH,  # wrong direction
                minor_swing_price=Decimal("18030"),
                key_level_price=Decimal("18020"),
                state=fx.InducementState.SWEPT,
            )
        ],
        smt_divergences=[
            fx.smt_divergence(
                direction=FVGDirection.BEARISH,  # wrong direction
                primary_a_price=Decimal("18020"),
                primary_b_price=Decimal("18030"),
                primary_opposing_price=Decimal("18000"),
                secondary_a_price=Decimal("18020"),
                secondary_b_price=Decimal("18020"),
            )
        ],
        htf_pda_overlaps=[fx.htf_pda_overlap(top=Decimal("18030"), bottom=Decimal("18020"))],
        timing_ctx=fx.timing_context(in_killzone=None, active_killzone_id=None),
    )
    setups = UnicornEntryDetector().detect(snap, fx.daily_bias())
    assert len(setups) == 1
    assert setups[0].state == SetupState.ARMED
    sf = setups[0].specific_flags
    assert isinstance(sf, UnicornSpecificFlags)
    assert sf.prior_inducement_swept is False
    assert sf.smt_divergence_present is False
    assert sf.at_htf_pda_overlap is False
    assert sf.in_killzone_tier is None


def test_all_v1_flags_combined_emit_full_quality_picture() -> None:
    """All four v1 flags True simultaneously — exercise the combined path."""
    snap = fx.snapshot(
        breakers=[
            fx.breaker(
                direction=FVGDirection.BULLISH,
                top=Decimal("18005"),
                bottom=Decimal("17995"),
                formed_offset=-5,
            )
        ],
        fvgs=[_bull_fvg()],
        inducements=[
            fx.inducement(
                direction=FVGDirection.BULLISH,
                minor_swing_price=Decimal("17970"),
                key_level_price=Decimal("17980"),
                state=fx.InducementState.SWEPT,
                swept_offset=-22,
            )
        ],
        smt_divergences=[
            fx.smt_divergence(
                direction=FVGDirection.BULLISH,
                primary_a_price=Decimal("17970"),
                primary_b_price=Decimal("17960"),
                primary_opposing_price=Decimal("17985"),
                secondary_a_price=Decimal("17970"),
                secondary_b_price=Decimal("17970"),
                primary_b_offset=-25,
                state=fx.SMTDivergenceState.CONFIRMED,
                confirmed_offset=-20,
            )
        ],
        htf_pda_overlaps=[fx.htf_pda_overlap(top=Decimal("18004"), bottom=Decimal("18001"))],
        timing_ctx=fx.timing_context(in_killzone=KillzoneTier.NY_AM),
    )
    s = UnicornEntryDetector().detect(snap, fx.daily_bias())[0]
    sf = s.specific_flags
    assert isinstance(sf, UnicornSpecificFlags)
    assert sf.prior_inducement_swept is True
    assert sf.smt_divergence_present is True
    assert sf.at_htf_pda_overlap is True
    assert sf.in_killzone_tier == KillzoneTier.NY_AM
    assert {"inducement", "smt_divergence", "htf_pda_overlap"} <= set(s.supporting_atom_refs)


# ---------------------------------------------------------------------------
# v1 — Setup discriminator validation
# ---------------------------------------------------------------------------


def test_setup_specific_flags_discriminator_rejects_wrong_model_name() -> None:
    """Layer 3 fail-closed: Setup(model_name=OTE, specific_flags=UnicornSpecificFlags)
    raises (cross-model leakage cannot land in frozen ledger)."""
    from datetime import UTC, datetime
    from uuid import uuid4

    from ict_trader.entry_engine import Setup, SetupQualityFlags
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
            supporting_atom_refs={"breaker": uuid4()},
            quality_flags=SetupQualityFlags(bias_aligned=True),
            specific_flags=UnicornSpecificFlags(overlap_size_ticks=10),
            explain=["test"],
        )


# ---------------------------------------------------------------------------
# INN-199 — bias soft confluence (NEUTRAL no-hard-gate + three-valued)
# ---------------------------------------------------------------------------


def test_neutral_bias_emits_short_setup_with_bias_aligned_none() -> None:
    """NEUTRAL bias + bearish atom geometry → still emits ARMED bearish
    setup with bias_aligned=None. Atom-driven direction; bias is soft."""
    snap = fx.snapshot(breakers=[_bear_breaker()], fvgs=[_bear_fvg()])
    setups = UnicornEntryDetector().detect(
        snap, fx.daily_bias(direction=BiasDirection.NEUTRAL, dol=Decimal("17900"))
    )
    assert len(setups) == 1
    s = setups[0]
    assert s.direction == FVGDirection.BEARISH
    assert s.state == SetupState.ARMED
    assert s.quality_flags.bias_aligned is None


def test_opposing_bias_still_emits_with_bias_aligned_false() -> None:
    """Bearish bias + bullish atom geometry → emits ARMED bullish setup with
    bias_aligned=False (still a setup; bias is a soft confluence flag, not
    a reject — ConfluenceEngine bias_alignment subscore down-weighs it)."""
    snap = fx.snapshot(breakers=[_bull_breaker()], fvgs=[_bull_fvg()])
    setups = UnicornEntryDetector().detect(
        snap, fx.daily_bias(direction=BiasDirection.BEARISH, dol=None)
    )
    assert len(setups) == 1
    s = setups[0]
    assert s.direction == FVGDirection.BULLISH
    assert s.state == SetupState.ARMED
    assert s.quality_flags.bias_aligned is False
    assert any("opposes setup direction" in line for line in s.explain)


def test_matching_bias_emits_with_bias_aligned_true() -> None:
    """Bullish bias + bullish atom geometry → bias_aligned=True (regression
    coverage for the matching path which is the v0 happy path)."""
    snap = fx.snapshot(breakers=[_bull_breaker()], fvgs=[_bull_fvg()])
    setups = UnicornEntryDetector().detect(
        snap, fx.daily_bias(direction=BiasDirection.BULLISH)
    )
    assert len(setups) == 1
    s = setups[0]
    assert s.quality_flags.bias_aligned is True
    assert any("matches setup direction" in line for line in s.explain)


def test_neutral_bias_emits_both_directions_when_atoms_in_both_directions() -> None:
    """Snapshot carries both bullish and bearish breaker∩FVG geometry; NEUTRAL
    bias emits one setup per direction (each with bias_aligned=None)."""
    snap = fx.snapshot(
        breakers=[_bull_breaker(), _bear_breaker()],
        fvgs=[_bull_fvg(), _bear_fvg()],
        pools=[
            fx.liquidity_pool(pool_type=LiquidityPoolType.BSL, price=Decimal("18030")),
            fx.liquidity_pool(pool_type=LiquidityPoolType.SSL, price=Decimal("17970")),
        ],
    )
    setups = UnicornEntryDetector().detect(
        snap, fx.daily_bias(direction=BiasDirection.NEUTRAL, dol=None)
    )
    directions = {s.direction for s in setups}
    assert directions == {FVGDirection.BULLISH, FVGDirection.BEARISH}
    for s in setups:
        assert s.state == SetupState.ARMED
        assert s.quality_flags.bias_aligned is None


def test_setup_specific_flags_default_none_keeps_v0_compat() -> None:
    """v0 fixture path: specific_flags omitted → None (back-compat)."""
    from datetime import UTC, datetime
    from uuid import uuid4

    from ict_trader.entry_engine import Setup, SetupQualityFlags
    from ict_trader.market_structure.models import Direction

    setup = Setup(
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
        explain=["v0 fixture"],
    )
    assert setup.specific_flags is None
