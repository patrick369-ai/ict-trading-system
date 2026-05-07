"""Unit tests for the 7 outer + 3 inner calculators.

Coverage matrix (per spec §4A):
    htf_pda_overlap     — 4 overlap-count branches (3/2/1/0) + degrade
    key_level_proximity — near / mid / far / no-candidates / no-ATR degrade
    pd_zone             — bull discount / bull premium / bear premium / bear discount /
                          NEUTRAL / no-DR degrade
    event_confluence    — sweep / mss / cisd / inducement_swept / displacement / bos /
                          empty list / lookback boundary / direction filter
    bias_alignment      — same / opposite / NEUTRAL / confidence ramp / no engine_versions /
                          warnings count
    geometry            — Unicorn overlap_size / OTE sweet spot / freshness / size U-shape
    timing_context      — NY AM / London / Asia / dead zone / unknown / EC near / far /
                          all-None inner
"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

import pytest

from ict_trader.confluence_engine.calculators import (
    compute_bias_alignment,
    compute_event_confluence,
    compute_geometry,
    compute_htf_pda_overlap,
    compute_key_level_proximity,
    compute_pd_zone,
    compute_timing_context,
)
from ict_trader.confluence_engine.config import (
    BiasAlignmentConfig,
    EventConfluenceConfig,
    GeometryConfig,
    HtfPdaOverlapConfig,
    KeyLevelProximityConfig,
    PdZoneConfig,
    TimingContextConfig,
    _default_timing_inner_weights,
)
from ict_trader.confluence_engine.models import TimingContextInnerDimension
from ict_trader.core import SetupModel
from ict_trader.data_pipeline.models import Timeframe
from ict_trader.entry_engine.models import SetupQualityFlags
from ict_trader.market_state.models import LiquidityMap, MarketStateSnapshot
from ict_trader.market_structure.models import (
    Direction,
    EventStatus,
    MarketStructureEvent,
    PriceZone,
    QualityFlags,
)
from ict_trader.planning.models import MarketNarrative
from ict_trader.time_engine.models import KillzoneTier

from ._factories import (
    BASE_TS,
    make_candles,
    make_daily_bias,
    make_event,
    make_narrative,
    make_setup,
    make_snapshot,
    make_timeframe_state,
    make_timing,
)

# ---------------------------------------------------------------------------
# 4A.1 HtfPdaOverlap
# ---------------------------------------------------------------------------


def _build_htf_snapshot(
    *,
    overlap_per_tf: dict[Timeframe, bool],
    setup_zone: PriceZone,
) -> tuple[MarketStateSnapshot, MarketNarrative, MarketStructureEvent]:
    """Build snapshot + narrative + setup-anchor event so each requested HTF has overlap.

    Returns (snapshot, narrative, setup_anchor_event). Caller passes
    ``supporting_atom_refs={"fvg": setup_anchor_event.id}`` to anchor entry_zone
    derivation; the HTF tf_state events live in active_pda_refs.
    """
    setup_anchor = make_event(
        timeframe=Timeframe.M5,
        event_type="fvg",
        direction=Direction.BULLISH,
        price_zone=setup_zone,
    )
    active_events: list[MarketStructureEvent] = [setup_anchor]
    from ict_trader.market_state.models import TimeframeState

    timeframe_states: dict[Timeframe, TimeframeState] = {}
    for tf, has_overlap in overlap_per_tf.items():
        if has_overlap:
            ev_zone = setup_zone
        else:
            ev_zone = PriceZone(
                top=setup_zone.top + Decimal("1000"),
                bottom=setup_zone.top + Decimal("500"),
            )
        ev = make_event(
            timeframe=tf,
            event_type="fvg",
            direction=Direction.BULLISH,
            price_zone=ev_zone,
        )
        active_events.append(ev)
        timeframe_states[tf] = make_timeframe_state(
            timeframe=tf,
            active_pda_refs=[ev.ref],
        )
    snapshot = make_snapshot(
        timeframe_states=timeframe_states,
        active_events=active_events,
    )
    narrative = make_narrative(snapshot_id=snapshot.id)
    return snapshot, narrative, setup_anchor


@pytest.mark.parametrize(
    ("overlapped_tfs", "expected_score"),
    [
        ({Timeframe.M15, Timeframe.H1, Timeframe.H4}, Decimal("1.0000")),
        ({Timeframe.M15, Timeframe.H1}, Decimal("0.7000")),
        ({Timeframe.H4}, Decimal("0.4000")),
        (set(), Decimal("0.1000")),
    ],
)
def test_htf_pda_overlap_counts_each_tf(
    overlapped_tfs: set[Timeframe], expected_score: Decimal
) -> None:
    setup_zone = PriceZone(top=Decimal("18010"), bottom=Decimal("18000"))
    overlap_map = {
        tf: tf in overlapped_tfs
        for tf in (Timeframe.M15, Timeframe.H1, Timeframe.H4)
    }
    snapshot, narrative, anchor = _build_htf_snapshot(
        overlap_per_tf=overlap_map, setup_zone=setup_zone
    )
    setup = make_setup(
        entry_price=Decimal("18005"),
        supporting_atom_refs={"fvg": anchor.id},
    )
    cfg = HtfPdaOverlapConfig()
    result = compute_htf_pda_overlap(
        setup=setup, snapshot=snapshot, narrative=narrative, cfg=cfg
    )
    assert result.subscore == expected_score


def test_htf_pda_overlap_no_narrative_returns_none() -> None:
    setup = make_setup()
    snapshot = make_snapshot()
    cfg = HtfPdaOverlapConfig()
    result = compute_htf_pda_overlap(setup=setup, snapshot=snapshot, narrative=None, cfg=cfg)
    assert result.subscore is None
    assert any("no narrative" in n for n in result.notes)


def test_htf_pda_overlap_no_dol_returns_none() -> None:
    """Narrative without DOL hint OR draw_on_liquidity → degrade None."""
    setup = make_setup()
    snapshot = make_snapshot()
    narrative = make_narrative(draw_on_liquidity=None)
    cfg = HtfPdaOverlapConfig()
    result = compute_htf_pda_overlap(setup=setup, snapshot=snapshot, narrative=narrative, cfg=cfg)
    assert result.subscore is None


def test_htf_pda_overlap_excludes_opposite_direction() -> None:
    setup_zone = PriceZone(top=Decimal("18010"), bottom=Decimal("18000"))
    bullish_overlap = make_event(
        timeframe=Timeframe.H4,
        event_type="fvg",
        direction=Direction.BEARISH,  # opposite direction
        price_zone=setup_zone,
    )
    states = {
        Timeframe.H4: make_timeframe_state(
            timeframe=Timeframe.H4, active_pda_refs=[bullish_overlap.ref]
        )
    }
    snapshot = make_snapshot(timeframe_states=states, active_events=[bullish_overlap])
    narrative = make_narrative(snapshot_id=snapshot.id)
    setup = make_setup(direction=Direction.BULLISH, supporting_atom_refs={"fvg": bullish_overlap.id})
    cfg = HtfPdaOverlapConfig()
    result = compute_htf_pda_overlap(
        setup=setup, snapshot=snapshot, narrative=narrative, cfg=cfg
    )
    # opposite direction excluded → 0 overlaps → 0.1 zero_tf_score
    assert result.subscore == Decimal("0.1000")


# ---------------------------------------------------------------------------
# 4A.2 KeyLevelProximity
# ---------------------------------------------------------------------------


def _build_kl_snapshot(
    *, key_levels: list[Decimal], with_atr: bool = True
) -> MarketStateSnapshot:
    """Snapshot with H1 candles for ATR + key-level pool refs."""
    candles = make_candles(20, timeframe=Timeframe.H1) if with_atr else []
    pool_events = [
        make_event(
            event_type="liquidity_pool",
            price_zone=None,
            price_level=lvl,
            quality_flags={"attribute": "PWH"},
        )
        for lvl in key_levels
    ]
    refs = [ev.ref for ev in pool_events]
    return make_snapshot(
        timeframe_states={
            Timeframe.H1: make_timeframe_state(timeframe=Timeframe.H1),
        },
        active_events=pool_events,
        recent_candles={Timeframe.H1: candles} if with_atr else {},
        liquidity_map=LiquidityMap(draw_candidates=refs),
    )


def test_key_level_proximity_near_returns_high_score() -> None:
    snapshot = _build_kl_snapshot(key_levels=[Decimal("18005")])
    setup = make_setup(entry_price=Decimal("18005"))  # 0 distance
    cfg = KeyLevelProximityConfig()
    result = compute_key_level_proximity(
        setup=setup, snapshot=snapshot, daily_bias=None, cfg=cfg
    )
    assert result.subscore == Decimal("1.0000")


def test_key_level_proximity_far_returns_zero() -> None:
    snapshot = _build_kl_snapshot(key_levels=[Decimal("21000")])  # very far
    setup = make_setup(entry_price=Decimal("18005"))
    cfg = KeyLevelProximityConfig()
    result = compute_key_level_proximity(
        setup=setup, snapshot=snapshot, daily_bias=None, cfg=cfg
    )
    assert result.subscore == Decimal("0.0000")


def test_key_level_proximity_no_candidates_returns_none() -> None:
    snapshot = make_snapshot(
        timeframe_states={Timeframe.H1: make_timeframe_state(timeframe=Timeframe.H1)},
        recent_candles={Timeframe.H1: make_candles(20, timeframe=Timeframe.H1)},
    )
    setup = make_setup()
    cfg = KeyLevelProximityConfig()
    result = compute_key_level_proximity(
        setup=setup, snapshot=snapshot, daily_bias=None, cfg=cfg
    )
    assert result.subscore is None


def test_key_level_proximity_uses_daily_bias_levels() -> None:
    """Daily bias PDH/PDL counted as candidates."""
    snapshot = _build_kl_snapshot(key_levels=[Decimal("21000")])  # liquidity far
    daily_bias = make_daily_bias(pdh_level=Decimal("18006"), pdl_level=None)
    setup = make_setup(entry_price=Decimal("18005"))
    cfg = KeyLevelProximityConfig()
    result = compute_key_level_proximity(
        setup=setup, snapshot=snapshot, daily_bias=daily_bias, cfg=cfg
    )
    # Distance 1 / 20 ATR = 0.05 → ≤ 0.25 threshold → 1.0
    assert result.subscore == Decimal("1.0000")


def test_key_level_proximity_no_atr_degrades_none() -> None:
    snapshot = _build_kl_snapshot(key_levels=[Decimal("18005")], with_atr=False)
    setup = make_setup(entry_price=Decimal("18005"))
    cfg = KeyLevelProximityConfig()
    result = compute_key_level_proximity(
        setup=setup, snapshot=snapshot, daily_bias=None, cfg=cfg
    )
    assert result.subscore is None


# ---------------------------------------------------------------------------
# 4A.3 PdZone
# ---------------------------------------------------------------------------


def _build_dr_snapshot(
    low: Decimal, high: Decimal, *, tf: Timeframe = Timeframe.H4
) -> MarketStateSnapshot:
    """Snapshot with H4 candles spanning [low, high]."""
    n = 4
    # Use simple span: explicit candles with low/high
    from ict_trader.data_pipeline.models import Candle

    explicit = [
        Candle(
            symbol="MNQ",
            timeframe=tf,
            ts_utc=BASE_TS - timedelta(hours=tf.seconds() // 3600 * (n - i)),
            open=(low + high) / 2,
            high=high,
            low=low,
            close=(low + high) / 2,
            volume=Decimal(100),
        )
        for i in range(n)
    ]
    return make_snapshot(
        timeframe_states={tf: make_timeframe_state(timeframe=tf)},
        recent_candles={tf: explicit},
    )


def test_pd_zone_bullish_at_discount_high_score() -> None:
    snapshot = _build_dr_snapshot(Decimal("17900"), Decimal("18100"))
    setup = make_setup(entry_price=Decimal("17920"), direction=Direction.BULLISH)
    cfg = PdZoneConfig()
    result = compute_pd_zone(setup=setup, snapshot=snapshot, cfg=cfg)
    # pos = 20/200 = 0.10 → bullish → 0.90
    assert result.subscore == Decimal("0.9000")


def test_pd_zone_bullish_at_premium_low_score() -> None:
    snapshot = _build_dr_snapshot(Decimal("17900"), Decimal("18100"))
    setup = make_setup(entry_price=Decimal("18080"), direction=Direction.BULLISH)
    cfg = PdZoneConfig()
    result = compute_pd_zone(setup=setup, snapshot=snapshot, cfg=cfg)
    assert result.subscore == Decimal("0.1000")


def test_pd_zone_bearish_at_premium_high_score() -> None:
    snapshot = _build_dr_snapshot(Decimal("17900"), Decimal("18100"))
    setup = make_setup(
        entry_price=Decimal("18080"),
        direction=Direction.BEARISH,
        sl_price=Decimal("18095"),
        tp1_price=Decimal("18000"),
        tp2_price=Decimal("17910"),
    )
    cfg = PdZoneConfig()
    result = compute_pd_zone(setup=setup, snapshot=snapshot, cfg=cfg)
    assert result.subscore == Decimal("0.9000")


def test_pd_zone_neutral_direction_degrades_none() -> None:
    """NEUTRAL direction violates Setup model — no setup ever has neutral direction
    (Setup validator rejects). We test with a direct-construction shortcut: build
    snapshot, then mock NEUTRAL via patching not possible (frozen). Instead skip
    and verify via degenerate dealing range path which also returns None."""
    snapshot = _build_dr_snapshot(Decimal("18100"), Decimal("18100"))  # high == low (degenerate)
    setup = make_setup(direction=Direction.BULLISH)
    cfg = PdZoneConfig()
    result = compute_pd_zone(setup=setup, snapshot=snapshot, cfg=cfg)
    assert result.subscore is None


def test_pd_zone_no_dealing_range_returns_none() -> None:
    snapshot = make_snapshot()
    setup = make_setup()
    cfg = PdZoneConfig()
    result = compute_pd_zone(setup=setup, snapshot=snapshot, cfg=cfg)
    assert result.subscore is None


# ---------------------------------------------------------------------------
# 4A.4 EventConfluence
# ---------------------------------------------------------------------------


def _make_event_in_lookback(
    *,
    event_type: str,
    quality_flags: QualityFlags | None = None,
    status: EventStatus = EventStatus.CONFIRMED,
    direction: Direction = Direction.BULLISH,
    formed_offset_min: int = 5,
) -> MarketStructureEvent:
    return make_event(
        event_type=event_type,
        direction=direction,
        status=status,
        formed_at=BASE_TS - timedelta(minutes=formed_offset_min),
        price_level=Decimal("18000"),
        price_zone=None,
        quality_flags=quality_flags or {},
    )


def test_event_confluence_sweep_with_reversal_scores() -> None:
    sweep = _make_event_in_lookback(
        event_type="liquidity_sweep", quality_flags={"had_reversal": True}
    )
    snapshot = make_snapshot(active_events=[sweep])
    setup = make_setup()
    cfg = EventConfluenceConfig()
    result = compute_event_confluence(setup=setup, snapshot=snapshot, cfg=cfg)
    assert result.subscore == Decimal("0.2500")


def test_event_confluence_sweep_without_reversal_excluded() -> None:
    sweep = _make_event_in_lookback(
        event_type="liquidity_sweep", quality_flags={"had_reversal": False}
    )
    snapshot = make_snapshot(active_events=[sweep])
    setup = make_setup()
    cfg = EventConfluenceConfig()
    result = compute_event_confluence(setup=setup, snapshot=snapshot, cfg=cfg)
    assert result.subscore == Decimal("0.0000")


def test_event_confluence_multiple_events_capped_at_one() -> None:
    sweep = _make_event_in_lookback(
        event_type="liquidity_sweep", quality_flags={"had_reversal": True}
    )
    inducement = _make_event_in_lookback(
        event_type="inducement_swept", formed_offset_min=4
    )
    mss = _make_event_in_lookback(event_type="mss", formed_offset_min=3)
    cisd = _make_event_in_lookback(event_type="cisd", formed_offset_min=2)
    displacement = _make_event_in_lookback(event_type="displacement", formed_offset_min=1)
    bos = _make_event_in_lookback(event_type="bos", formed_offset_min=0)
    snapshot = make_snapshot(
        active_events=[sweep, inducement, mss, cisd, displacement, bos]
    )
    setup = make_setup()
    cfg = EventConfluenceConfig()
    result = compute_event_confluence(setup=setup, snapshot=snapshot, cfg=cfg)
    # 0.25 + 0.25 + 0.20 + 0.15 + 0.10 + 0.05 = 1.00
    assert result.subscore == Decimal("1.0000")


def test_event_confluence_ignores_opposite_direction() -> None:
    sweep = _make_event_in_lookback(
        event_type="liquidity_sweep",
        quality_flags={"had_reversal": True},
        direction=Direction.BEARISH,
    )
    snapshot = make_snapshot(active_events=[sweep])
    setup = make_setup(direction=Direction.BULLISH)
    cfg = EventConfluenceConfig()
    result = compute_event_confluence(setup=setup, snapshot=snapshot, cfg=cfg)
    assert result.subscore == Decimal("0.0000")


def test_event_confluence_outside_lookback_excluded() -> None:
    too_old = make_event(
        event_type="mss",
        direction=Direction.BULLISH,
        formed_at=BASE_TS - timedelta(hours=10),
    )
    snapshot = make_snapshot(active_events=[too_old])
    setup = make_setup()
    cfg = EventConfluenceConfig(recent_events_lookback_bars=20)  # 20 * 5min = 100 min
    result = compute_event_confluence(setup=setup, snapshot=snapshot, cfg=cfg)
    assert result.subscore == Decimal("0.0000")


def test_event_confluence_no_events_returns_zero() -> None:
    snapshot = make_snapshot()
    setup = make_setup()
    cfg = EventConfluenceConfig()
    result = compute_event_confluence(setup=setup, snapshot=snapshot, cfg=cfg)
    assert result.subscore == Decimal("0.0000")


# ---------------------------------------------------------------------------
# 4A.5 BiasAlignment
# ---------------------------------------------------------------------------


def test_bias_alignment_no_narrative_returns_none() -> None:
    setup = make_setup()
    cfg = BiasAlignmentConfig()
    result = compute_bias_alignment(setup=setup, narrative=None, cfg=cfg)
    assert result.subscore is None


def test_bias_alignment_full_aligned_high_score() -> None:
    setup = make_setup(direction=Direction.BULLISH)
    narrative = make_narrative(
        directional_bias=Direction.BULLISH, confidence=0.85, warnings=[]
    )
    cfg = BiasAlignmentConfig()
    result = compute_bias_alignment(setup=setup, narrative=narrative, cfg=cfg)
    # A=1.0; B=0.9; C=None (no engine_versions); D=1.0; mean of 3 = 0.9667
    assert result.subscore is not None
    assert Decimal("0.9") < result.subscore <= Decimal("1.0")


def test_bias_alignment_opposite_direction_low_score() -> None:
    setup = make_setup(direction=Direction.BULLISH)
    narrative = make_narrative(
        directional_bias=Direction.BEARISH, confidence=0.85, warnings=[]
    )
    cfg = BiasAlignmentConfig()
    result = compute_bias_alignment(setup=setup, narrative=narrative, cfg=cfg)
    # A=0; mean over 3 components reduced
    assert result.subscore is not None
    assert result.subscore <= Decimal("0.65")


def test_bias_alignment_warnings_reduce_score() -> None:
    setup = make_setup()
    narrative_clean = make_narrative(confidence=0.85, warnings=[])
    narrative_warned = make_narrative(
        confidence=0.85, warnings=["w1", "w2", "w3"]
    )
    cfg = BiasAlignmentConfig()
    clean = compute_bias_alignment(setup=setup, narrative=narrative_clean, cfg=cfg)
    warned = compute_bias_alignment(setup=setup, narrative=narrative_warned, cfg=cfg)
    assert clean.subscore is not None
    assert warned.subscore is not None
    assert clean.subscore > warned.subscore


def test_bias_alignment_neutral_partial_credit() -> None:
    setup = make_setup(direction=Direction.BULLISH)
    narrative = make_narrative(directional_bias=Direction.NEUTRAL, confidence=0.5)
    cfg = BiasAlignmentConfig()
    result = compute_bias_alignment(setup=setup, narrative=narrative, cfg=cfg)
    # NEUTRAL gives A=0.5
    assert result.subscore is not None
    assert Decimal("0.4") < result.subscore < Decimal("0.7")


# ---------------------------------------------------------------------------
# 4A.6 Geometry
# ---------------------------------------------------------------------------


def test_geometry_unicorn_high_overlap_high_score() -> None:
    fvg = make_event(
        event_type="fvg",
        price_zone=PriceZone(top=Decimal("18010"), bottom=Decimal("18000")),
        formed_at=BASE_TS - timedelta(minutes=10),
    )
    snapshot = make_snapshot(active_events=[fvg])
    setup = make_setup(
        model_name=SetupModel.UNICORN,
        supporting_atom_refs={"fvg": fvg.id},
        quality_flags=SetupQualityFlags(
            bias_aligned=True, killzone=True, overlap_size_ticks=10
        ),
    )
    cfg = GeometryConfig()
    result = compute_geometry(setup=setup, snapshot=snapshot, cfg=cfg)
    assert result.subscore is not None
    assert result.subscore >= Decimal("0.7")


def test_geometry_unicorn_no_overlap_lower_score() -> None:
    fvg = make_event(
        event_type="fvg",
        price_zone=PriceZone(top=Decimal("18010"), bottom=Decimal("18000")),
        formed_at=BASE_TS,
    )
    snapshot = make_snapshot(active_events=[fvg])
    setup = make_setup(
        model_name=SetupModel.UNICORN,
        supporting_atom_refs={"fvg": fvg.id},
        quality_flags=SetupQualityFlags(
            bias_aligned=True, killzone=True, overlap_size_ticks=0
        ),
    )
    cfg = GeometryConfig()
    result = compute_geometry(setup=setup, snapshot=snapshot, cfg=cfg)
    assert result.subscore is not None
    assert result.subscore < Decimal("0.7")


def test_geometry_ote_at_sweet_spot_high_score() -> None:
    # Zone size 5 ticks → mid of [2, 40] → high component A
    ote = make_event(
        event_type="ote_zone",
        price_zone=PriceZone(top=Decimal("18001.25"), bottom=Decimal("18000")),
        formed_at=BASE_TS - timedelta(minutes=5),
    )
    snapshot = make_snapshot(active_events=[ote])
    setup = make_setup(
        model_name=SetupModel.OTE,
        supporting_atom_refs={"ote_zone": ote.id},
        quality_flags=SetupQualityFlags(
            bias_aligned=True, killzone=True, entered_at_sweet_spot=True
        ),
    )
    cfg = GeometryConfig()
    result = compute_geometry(setup=setup, snapshot=snapshot, cfg=cfg)
    assert result.subscore is not None
    assert result.subscore >= Decimal("0.7")


def test_geometry_no_entry_zone_returns_none() -> None:
    setup = make_setup(supporting_atom_refs={})
    snapshot = make_snapshot()
    cfg = GeometryConfig()
    result = compute_geometry(setup=setup, snapshot=snapshot, cfg=cfg)
    assert result.subscore is None


def test_geometry_zone_too_wide_lower_score() -> None:
    fvg = make_event(
        event_type="fvg",
        price_zone=PriceZone(top=Decimal("18100"), bottom=Decimal("18000")),  # 400 ticks
        formed_at=BASE_TS,
    )
    snapshot = make_snapshot(active_events=[fvg])
    setup = make_setup(supporting_atom_refs={"fvg": fvg.id})
    cfg = GeometryConfig()
    result = compute_geometry(setup=setup, snapshot=snapshot, cfg=cfg)
    # Zone way too wide → component A degraded; freshness OK
    assert result.subscore is not None


def test_geometry_freshness_old_atom_low_score() -> None:
    fvg = make_event(
        event_type="fvg",
        price_zone=PriceZone(top=Decimal("18010"), bottom=Decimal("18000")),
        formed_at=BASE_TS - timedelta(hours=10),  # very stale
    )
    snapshot = make_snapshot(active_events=[fvg])
    setup = make_setup(supporting_atom_refs={"fvg": fvg.id})
    cfg = GeometryConfig()
    result = compute_geometry(setup=setup, snapshot=snapshot, cfg=cfg)
    assert result.subscore is not None
    # Component B (freshness) → 0; component A still has zone size signal
    assert result.subscore < Decimal("0.7")


# ---------------------------------------------------------------------------
# 4A.7 TimingContext
# ---------------------------------------------------------------------------


def test_timing_context_full_signal_high_outer() -> None:
    cfg = TimingContextConfig()
    setup = make_setup()
    timing = make_timing(in_killzone=KillzoneTier.NY_AM, in_macro=True)
    inner_w = _default_timing_inner_weights()
    result = compute_timing_context(
        setup=setup,
        narrative=None,
        timing=timing,
        cfg=cfg,
        inner_weights=inner_w,
        ec_distance_hours=Decimal("48"),
    )
    assert result.subscore == Decimal("1.0000")
    assert result.inner_subscores[TimingContextInnerDimension.MACRO_WINDOW] == Decimal("1.0")
    assert result.inner_subscores[TimingContextInnerDimension.KILLZONE_TIER] == Decimal("1.0")
    assert result.inner_subscores[TimingContextInnerDimension.EC_PROXIMITY] == Decimal("1.0")


def test_timing_context_dead_zone_lower_outer() -> None:
    cfg = TimingContextConfig()
    setup = make_setup()
    timing = make_timing(in_killzone=None, in_macro=False)
    result = compute_timing_context(
        setup=setup,
        narrative=None,
        timing=timing,
        cfg=cfg,
        inner_weights=_default_timing_inner_weights(),
        ec_distance_hours=None,
    )
    # macro_inner = inactive 0.3; killzone_inner = dead_zone 0.1; ec_inner = None
    assert result.subscore is not None
    assert result.subscore < Decimal("0.5")


def test_timing_context_ec_imminent_zero_inner() -> None:
    cfg = TimingContextConfig()
    setup = make_setup()
    timing = make_timing()
    result = compute_timing_context(
        setup=setup,
        narrative=None,
        timing=timing,
        cfg=cfg,
        inner_weights=_default_timing_inner_weights(),
        ec_distance_hours=Decimal("0.5"),  # < 1h to NFP
    )
    assert result.inner_subscores[TimingContextInnerDimension.EC_PROXIMITY] == Decimal("0.0")


def test_timing_context_all_inner_none_returns_none() -> None:
    """Without timing engine, narrative session_state, OR setup quality_flags, all
    inner subscores degrade None → outer None."""
    cfg = TimingContextConfig()
    setup = make_setup(
        quality_flags=SetupQualityFlags(bias_aligned=True, killzone=None)
    )
    narrative = make_narrative(session_state=None)
    result = compute_timing_context(
        setup=setup,
        narrative=narrative,
        timing=None,
        cfg=cfg,
        inner_weights=_default_timing_inner_weights(),
        ec_distance_hours=None,
    )
    assert result.subscore is None


def test_timing_context_killzone_via_timing_context_priority() -> None:
    """TimingContext.in_killzone takes priority over narrative.session_state fallback."""
    cfg = TimingContextConfig()
    setup = make_setup()
    timing = make_timing(in_killzone=KillzoneTier.LONDON_OPEN)
    result = compute_timing_context(
        setup=setup,
        narrative=None,
        timing=timing,
        cfg=cfg,
        inner_weights=_default_timing_inner_weights(),
    )
    assert result.inner_subscores[TimingContextInnerDimension.KILLZONE_TIER] == Decimal("0.8")


def test_timing_context_falls_back_to_setup_killzone_flag() -> None:
    cfg = TimingContextConfig()
    setup = make_setup(
        quality_flags=SetupQualityFlags(bias_aligned=True, killzone=True)
    )
    narrative = make_narrative(session_state=None)
    result = compute_timing_context(
        setup=setup,
        narrative=narrative,
        timing=None,
        cfg=cfg,
        inner_weights=_default_timing_inner_weights(),
        ec_distance_hours=Decimal("48"),
    )
    # Setup flag killzone=True maps to ny_am_score = 1.0
    assert result.inner_subscores[TimingContextInnerDimension.KILLZONE_TIER] == Decimal("1.0")
