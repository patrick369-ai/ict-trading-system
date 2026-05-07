"""Unit tests for ConfluenceEngine.evaluate — aggregation + tier + determinism."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from ict_trader.bias_engine.daily import DailyBiasOutput
from ict_trader.confluence_engine import ConfluenceEngine, ConfluenceEngineConfig
from ict_trader.confluence_engine.models import (
    ConfluenceDimension,
    ConfluenceScoreOutcome,
    SetupQualityTier,
)
from ict_trader.data_pipeline.models import Timeframe
from ict_trader.entry_engine.models import Setup, SetupQualityFlags
from ict_trader.market_state.models import LiquidityMap, MarketStateSnapshot
from ict_trader.market_structure.models import (
    Direction,
    PriceZone,
)
from ict_trader.planning.models import MarketNarrative
from ict_trader.time_engine.models import KillzoneTier, TimingContext

from ._factories import (
    BASE_TS,
    make_candles,
    make_daily_bias,
    make_decision,
    make_event,
    make_narrative,
    make_setup,
    make_snapshot,
    make_timeframe_state,
    make_timing,
)


@pytest.fixture()
def default_config() -> ConfluenceEngineConfig:
    return ConfluenceEngineConfig()


@pytest.fixture()
def yaml_config() -> ConfluenceEngineConfig:
    path = Path(__file__).resolve().parents[3] / "config" / "confluence_weights.yaml"
    return ConfluenceEngineConfig.from_yaml(path)


def _build_a_plus_setup_fixture() -> tuple[
    Setup, MarketStateSnapshot, MarketNarrative, TimingContext, DailyBiasOutput
]:
    """High-quality fixture: HTF overlap, near key level, discount entry,
    confluent events, aligned bias, fresh tight zone, NY AM macro.

    Returns (setup, snapshot, narrative, timing, daily_bias).
    """
    setup_zone = PriceZone(top=Decimal("18001.25"), bottom=Decimal("18000"))
    setup_anchor_fvg = make_event(
        event_type="fvg",
        direction=Direction.BULLISH,
        price_zone=setup_zone,
        formed_at=BASE_TS - timedelta(minutes=5),
    )
    htf_events = [
        make_event(timeframe=tf, event_type="fvg", direction=Direction.BULLISH, price_zone=setup_zone)
        for tf in (Timeframe.M15, Timeframe.H1, Timeframe.H4)
    ]
    sweep = make_event(
        event_type="liquidity_sweep",
        direction=Direction.BULLISH,
        formed_at=BASE_TS - timedelta(minutes=10),
        price_level=Decimal("17995"),
        price_zone=None,
        quality_flags={"had_reversal": True},
    )
    mss = make_event(
        event_type="mss",
        direction=Direction.BULLISH,
        formed_at=BASE_TS - timedelta(minutes=8),
        price_level=Decimal("18000"),
        price_zone=None,
    )
    pwh_pool = make_event(
        event_type="liquidity_pool",
        direction=Direction.BULLISH,
        price_level=Decimal("18006"),
        price_zone=None,
        quality_flags={"attribute": "PWH"},
    )

    timeframe_states = {
        Timeframe.M5: make_timeframe_state(timeframe=Timeframe.M5),
        Timeframe.M15: make_timeframe_state(
            timeframe=Timeframe.M15, active_pda_refs=[htf_events[0].ref]
        ),
        Timeframe.H1: make_timeframe_state(
            timeframe=Timeframe.H1, active_pda_refs=[htf_events[1].ref]
        ),
        Timeframe.H4: make_timeframe_state(
            timeframe=Timeframe.H4, active_pda_refs=[htf_events[2].ref]
        ),
    }

    snapshot = make_snapshot(
        timeframe_states=timeframe_states,
        active_events=[setup_anchor_fvg, *htf_events, sweep, mss, pwh_pool],
        liquidity_map=LiquidityMap(draw_candidates=[pwh_pool.ref]),
        recent_candles={
            Timeframe.H1: make_candles(20, timeframe=Timeframe.H1),
            Timeframe.H4: make_candles(
                10,
                timeframe=Timeframe.H4,
                base_price=Decimal("18000"),
                range_size=Decimal("100"),
            ),
        },
    )
    narrative = make_narrative(
        snapshot_id=snapshot.id,
        directional_bias=Direction.BULLISH,
        confidence=0.85,
    )
    setup = make_setup(
        entry_price=Decimal("18005"),
        supporting_atom_refs={"fvg": setup_anchor_fvg.id},
        quality_flags=SetupQualityFlags(
            bias_aligned=True, killzone=True, overlap_size_ticks=10
        ),
    )
    timing = make_timing(in_killzone=KillzoneTier.NY_AM, in_macro=True)
    daily_bias = make_daily_bias(pdh_level=Decimal("18006"), pdl_level=Decimal("17985"))
    return setup, snapshot, narrative, timing, daily_bias


def test_evaluate_returns_valid_score_for_a_plus_setup(default_config: ConfluenceEngineConfig) -> None:
    setup, snapshot, narrative, timing, daily_bias = _build_a_plus_setup_fixture()
    engine = ConfluenceEngine(default_config)
    score = engine.evaluate(
        setup, snapshot, narrative, timing, daily_bias=daily_bias,
        ec_distance_hours=Decimal("48"),
    )
    assert score.engine_version == "v0.2"
    assert score.outcome in (ConfluenceScoreOutcome.SUCCESS, ConfluenceScoreOutcome.DEGRADED)
    assert score.total_score is not None
    assert score.total_score >= Decimal("0.7")  # high score expected
    assert score.tier in (SetupQualityTier.S, SetupQualityTier.A)
    assert score.snapshot_id == snapshot.id


def test_evaluate_determinism_same_input_same_output(default_config: ConfluenceEngineConfig) -> None:
    setup, snapshot, narrative, timing, daily_bias = _build_a_plus_setup_fixture()
    engine = ConfluenceEngine(default_config)
    score1 = engine.evaluate(
        setup, snapshot, narrative, timing, daily_bias=daily_bias,
        ec_distance_hours=Decimal("48"),
    )
    score2 = engine.evaluate(
        setup, snapshot, narrative, timing, daily_bias=daily_bias,
        ec_distance_hours=Decimal("48"),
    )
    assert score1.total_score == score2.total_score
    assert score1.tier == score2.tier
    assert score1.subscores == score2.subscores
    assert score1.timing_inner_subscores == score2.timing_inner_subscores


def test_evaluate_no_narrative_no_timing_failed_outcome(default_config: ConfluenceEngineConfig) -> None:
    """No narrative + no daily_bias + no timing → most dims degrade → FAILED."""
    setup = make_setup()
    snapshot = make_snapshot()
    engine = ConfluenceEngine(default_config)
    score = engine.evaluate(setup, snapshot, narrative=None, timing=None)
    assert score.outcome == ConfluenceScoreOutcome.FAILED
    assert score.total_score is None
    assert score.tier == SetupQualityTier.REJECT
    assert score.tier_size_multiplier == Decimal("0")


def test_evaluate_passes_decision_to_ledger() -> None:
    setup, snapshot, narrative, timing, daily_bias = _build_a_plus_setup_fixture()
    decision = make_decision(snapshot_id=snapshot.id)
    engine = ConfluenceEngine()
    score = engine.evaluate(
        setup, snapshot, narrative, timing, decision=decision, daily_bias=daily_bias,
        ec_distance_hours=Decimal("48"),
    )
    assert score.setup_decision_id == decision.id
    assert score.plan_id == decision.plan_id


def test_evaluate_tier_thresholds_consistent_with_total() -> None:
    setup, snapshot, narrative, timing, daily_bias = _build_a_plus_setup_fixture()
    engine = ConfluenceEngine()
    score = engine.evaluate(
        setup, snapshot, narrative, timing, daily_bias=daily_bias,
        ec_distance_hours=Decimal("48"),
    )
    cfg = engine.config
    if score.total_score is None:
        assert score.tier == SetupQualityTier.REJECT
    elif score.total_score >= cfg.tier_thresholds[SetupQualityTier.S]:
        assert score.tier == SetupQualityTier.S
        assert score.tier_size_multiplier == Decimal("1.0")
    elif score.total_score >= cfg.tier_thresholds[SetupQualityTier.A]:
        assert score.tier == SetupQualityTier.A
        assert score.tier_size_multiplier == Decimal("0.7")


def test_evaluate_weighted_aggregation_renormalizes_across_valid() -> None:
    """When some dims are degraded, total_score = weighted_sum_valid / valid_weight_sum."""
    setup = make_setup()
    snapshot = make_snapshot()  # most dims will degrade
    narrative = make_narrative(confidence=0.8, draw_on_liquidity=Decimal("18100"))
    engine = ConfluenceEngine()
    score = engine.evaluate(setup, snapshot, narrative, timing=None)
    if score.outcome != ConfluenceScoreOutcome.FAILED:
        # Manually verify aggregation
        total_check = Decimal("0")
        weight_check = Decimal("0")
        for dim, val in score.subscores.items():
            if val is not None:
                total_check += score.weights_used[dim] * val
                weight_check += score.weights_used[dim]
        if weight_check > 0:
            recomputed = (total_check / weight_check).quantize(Decimal("0.0001"))
            assert recomputed == score.total_score


def test_evaluate_uses_yaml_config(yaml_config: ConfluenceEngineConfig) -> None:
    setup, snapshot, narrative, timing, daily_bias = _build_a_plus_setup_fixture()
    engine = ConfluenceEngine(yaml_config)
    score = engine.evaluate(
        setup, snapshot, narrative, timing, daily_bias=daily_bias,
        ec_distance_hours=Decimal("48"),
    )
    assert score.engine_version == "v0.2"
    # weights_used reflects yaml config
    assert score.weights_used[ConfluenceDimension.HTF_PDA_OVERLAP] == Decimal("0.10")


def test_evaluate_evidence_includes_snapshot_ref() -> None:
    setup, snapshot, narrative, timing, daily_bias = _build_a_plus_setup_fixture()
    engine = ConfluenceEngine()
    score = engine.evaluate(
        setup, snapshot, narrative, timing, daily_bias=daily_bias,
        ec_distance_hours=Decimal("48"),
    )
    assert score.evidence
    snapshot_refs = [
        ref for ref in score.evidence if ref.kind == "market_state_snapshot"
    ]
    assert len(snapshot_refs) == 1
    assert snapshot_refs[0].id == snapshot.id


def test_evaluate_htf_authority_evidence_records_location_chain() -> None:
    setup, snapshot, narrative, timing, daily_bias = _build_a_plus_setup_fixture()
    engine = ConfluenceEngine()
    score = engine.evaluate(
        setup, snapshot, narrative, timing, daily_bias=daily_bias,
        ec_distance_hours=Decimal("48"),
    )
    # Expect at least HTF_PDA_OVERLAP evidence with narrative + per-tf atoms
    htf_chain = score.htf_authority_evidence.get(ConfluenceDimension.HTF_PDA_OVERLAP)
    assert htf_chain is not None
    assert any(ref.kind == "market_narrative" for ref in htf_chain)


def test_evaluate_fail_soft_on_calculator_exception() -> None:
    """If a calculator raises, engine catches + degrades; never propagates."""

    class FaultyConfig(ConfluenceEngineConfig):
        pass

    cfg = FaultyConfig()
    engine = ConfluenceEngine(cfg)
    setup, snapshot, narrative, timing, daily_bias = _build_a_plus_setup_fixture()

    # Inject a faulty htf_pda_overlap by patching cfg field; calculator raises
    # AttributeError when iterating broken htf_timeframes.
    object.__setattr__(cfg, "htf_pda_overlap", "broken-non-config")
    score = engine.evaluate(
        setup, snapshot, narrative, timing, daily_bias=daily_bias,
        ec_distance_hours=Decimal("48"),
    )
    assert ConfluenceDimension.HTF_PDA_OVERLAP in score.degraded_dimensions
    assert any("htf_pda_overlap" in r for r in score.fail_reasons)


def test_evaluate_engine_version_pin_immutable_in_score() -> None:
    setup, snapshot, narrative, timing, daily_bias = _build_a_plus_setup_fixture()
    engine = ConfluenceEngine()
    score = engine.evaluate(setup, snapshot, narrative, timing, daily_bias=daily_bias)
    assert score.engine_version == engine.engine_version == "v0.2"


def test_evaluate_min_dims_required_threshold_enforced(default_config: ConfluenceEngineConfig) -> None:
    """When < 4 dims valid, outcome=FAILED + total=None even if some sub were valid."""
    # Empty inputs: most dims degrade
    setup = make_setup(supporting_atom_refs={})
    snapshot = make_snapshot()
    engine = ConfluenceEngine(default_config)
    score = engine.evaluate(setup, snapshot, narrative=None, timing=None)
    assert score.outcome == ConfluenceScoreOutcome.FAILED
    assert len(score.degraded_dimensions) >= 4
