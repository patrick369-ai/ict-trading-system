"""Tests for UnicornEntryDetector v0 (Sprint 3.3.A).

Covers the v0 contract:
    - Trigger geometry: BreakerBlock + FVG overlap ≥ min_overlap_ticks
    - Direction filter: bias.direction → only matching atoms emit
    - Trade arithmetic: entry=overlap_ce / SL=overlap_extreme±buffer /
      TP1=nearest opposing pool / TP2=DOL or fallback RR
    - Quality flags: bias_aligned + htf_narrative_clear + overlap_size_ticks
      + near_dol + had_recent_{sweep,mss,displacement}
    - Confluence atoms (sweep / MSS / displacement) appear in explain + refs
      when present in the lookback window before Breaker.formed_ts
    - Snapshot consistency: symbol/timeframe mismatch raises EntryDetectorError
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from ict_trader.bias_engine.daily import BiasDirection
from ict_trader.entry_engine.base import EntryDetectorError
from ict_trader.entry_engine.models import SetupModel, SetupState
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


def test_neutral_bias_returns_empty() -> None:
    snap = fx.snapshot(
        breakers=[_bull_breaker()],
        fvgs=[_bull_fvg()],
    )
    setups = UnicornEntryDetector().detect(snap, fx.daily_bias(direction=BiasDirection.NEUTRAL))
    assert setups == []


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


def test_direction_mismatch_filtered() -> None:
    """Bullish bias + bearish breaker → no emit (direction-strict)."""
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
    assert q.overlap_size_ticks == 20
    # near_dol depends on DOL set; here DOL=18100, entry=18002.5,
    # threshold = 0.25*20*6 = 30. |18100-18002.5|=97.5 > 30 → False
    assert q.near_dol is False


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
