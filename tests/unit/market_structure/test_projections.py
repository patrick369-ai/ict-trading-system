"""Contract-focused tests for market_structure legacy projections."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

from ict_trader.data_pipeline.models import Timeframe
from ict_trader.market_structure import (
    Direction,
    EventFamily,
    EventStatus,
    project_displacement,
    project_fvg,
    project_legacy_events,
    project_liquidity_pool,
    project_liquidity_sweep,
    project_order_block,
    project_ote_zone,
)
from ict_trader.pda_engine import (
    FVG,
    BreakerBlock,
    BreakerState,
    Displacement,
    DisplacementState,
    FVGDirection,
    FVGState,
    FVGStrength,
    LiquidityPool,
    LiquidityPoolState,
    LiquidityPoolType,
    LiquiditySweep,
    LiquiditySweepState,
    OBFormationType,
    OBState,
    OrderBlock,
    OTEZone,
    OTEZoneState,
    StructureEvent,
    StructureEventState,
    StructureEventType,
)

_T0 = datetime(2026, 5, 1, 13, 0, tzinfo=UTC)


def _fvg(state: FVGState = FVGState.ACTIVE) -> FVG:
    return FVG(
        symbol="MNQ",
        timeframe=Timeframe.M1,
        direction=FVGDirection.BULLISH,
        left_ts=_T0,
        mid_ts=_T0 + timedelta(minutes=1),
        right_ts=_T0 + timedelta(minutes=2),
        top=Decimal("100"),
        bottom=Decimal("98"),
        state=state,
        strength=FVGStrength.QUIETLY_STRONG,
        has_displacement=True,
    )


def _displacement(state: DisplacementState = DisplacementState.DETECTED) -> Displacement:
    return Displacement(
        symbol="MNQ",
        timeframe=Timeframe.M1,
        direction=FVGDirection.BULLISH,
        anchor_ts=_T0,
        anchor_open=Decimal("99"),
        displacement_bar_ts=_T0 + timedelta(minutes=1),
        displacement_bar_close=Decimal("102"),
        state=state,
        state_history=[(state, _T0 + timedelta(minutes=3))],
    )


def _pool(state: LiquidityPoolState = LiquidityPoolState.ACTIVE) -> LiquidityPool:
    swept_ts = _T0 + timedelta(minutes=5) if state == LiquidityPoolState.SWEPT else None
    swept_by_bar_close = False if state == LiquidityPoolState.SWEPT else None
    return LiquidityPool(
        symbol="MNQ",
        timeframe=Timeframe.M1,
        pool_type=LiquidityPoolType.BSL,
        direction=FVGDirection.BULLISH,
        swing_idx=1,
        swing_ts=_T0 + timedelta(minutes=1),
        price=Decimal("105"),
        state=state,
        state_history=[(state, swept_ts or _T0 + timedelta(minutes=1))],
        swept_ts=swept_ts,
        swept_by_bar_close=swept_by_bar_close,
    )


def _breaker(state: BreakerState = BreakerState.FORMED) -> BreakerBlock:
    return BreakerBlock(
        parent_ob_id=uuid4(),
        symbol="MNQ",
        timeframe=Timeframe.M1,
        direction=FVGDirection.BEARISH,
        top=Decimal("101"),
        bottom=Decimal("99"),
        formed_ts=_T0 + timedelta(minutes=4),
        parent_ob_displacement_id=uuid4(),
        state=state,
    )


def _structure_event() -> StructureEvent:
    return StructureEvent(
        symbol="MNQ",
        timeframe=Timeframe.M1,
        event_type=StructureEventType.MSS,
        direction=FVGDirection.BULLISH,
        swing_idx=3,
        swing_price=Decimal("104"),
        swing_ts=_T0 + timedelta(minutes=3),
        trigger_bar_ts=_T0 + timedelta(minutes=6),
        trigger_bar_close=Decimal("105"),
        prior_dir=0,
        new_dir=1,
        state=StructureEventState.DETECTED,
    )


def _sweep(pool_id: UUID) -> LiquiditySweep:
    return LiquiditySweep(
        parent_pool_id=pool_id,
        symbol="MNQ",
        timeframe=Timeframe.M1,
        direction=FVGDirection.BULLISH,
        pool_price=Decimal("105"),
        swept_ts=_T0 + timedelta(minutes=5),
        swept_bar_high=Decimal("106"),
        swept_bar_low=Decimal("100"),
        swept_by_bar_close=False,
        state=LiquiditySweepState.ACTIVE,
    )


def _order_block(state: OBState = OBState.ACTIVE) -> OrderBlock:
    return OrderBlock(
        symbol="MNQ",
        timeframe=Timeframe.M1,
        direction=FVGDirection.BEARISH,
        formation_type=OBFormationType.REVERSAL,
        cluster_first_ts=_T0 + timedelta(minutes=3),
        cluster_last_ts=_T0 + timedelta(minutes=3),
        cluster_size=1,
        high=Decimal("101"),
        low=Decimal("99"),
        cluster_last_open=Decimal("100"),
        displacement_id=uuid4(),
        displacement_bar_ts=_T0 + timedelta(minutes=5),
        displacement_bar_close=Decimal("98"),
        state=state,
        state_history=[(state, _T0 + timedelta(minutes=5))],
    )


def _ote_zone(state: OTEZoneState = OTEZoneState.ACTIVE) -> OTEZone:
    return OTEZone(
        symbol="MNQ",
        timeframe=Timeframe.M1,
        direction=FVGDirection.BEARISH,
        leg_start_swing_idx=2,
        leg_start_ts=_T0 + timedelta(minutes=2),
        leg_start_price=Decimal("110"),
        leg_end_swing_idx=8,
        leg_end_ts=_T0 + timedelta(minutes=8),
        leg_end_price=Decimal("90"),
        top=Decimal("105.8"),
        bottom=Decimal("102.4"),
        sweet_spot_price=Decimal("104.1"),
        state=state,
        state_history=[(state, _T0 + timedelta(minutes=8))],
    )


def test_legacy_state_mapping_covers_confirmed_consumed_invalidated() -> None:
    assert project_fvg(_fvg(FVGState.TESTED)).status == EventStatus.CONFIRMED
    assert project_fvg(_fvg(FVGState.MITIGATED)).status == EventStatus.CONSUMED

    event = project_displacement(_displacement(DisplacementState.FADED))
    assert event.status == EventStatus.INVALIDATED
    assert event.invalidated_at == _T0 + timedelta(minutes=3)


def test_fvg_projection_preserves_contract_shape() -> None:
    event = project_fvg(_fvg(FVGState.ACTIVE))

    assert event.family == EventFamily.PDA
    assert event.event_type == "fvg"
    assert event.direction == Direction.BULLISH
    assert event.price_zone is not None
    assert event.price_zone.top == Decimal("100")
    assert event.price_zone.bottom == Decimal("98")
    assert event.price_zone.ce == Decimal("99")
    assert event.raw_ref == event.ref
    assert event.quality_flags["has_displacement"] is True


def test_liquidity_pool_projection_maps_swept_to_recent_consumed_event() -> None:
    event = project_liquidity_pool(_pool(LiquidityPoolState.SWEPT))

    assert event.family == EventFamily.LIQUIDITY
    assert event.event_type == "bsl"
    assert event.status == EventStatus.CONSUMED
    assert event.price_level == Decimal("105")


def test_setup_evidence_projection_preserves_snapshot_visible_shape() -> None:
    pool = _pool()
    sweep = _sweep(pool.id).transition(
        LiquiditySweepState.CLASSIFIED,
        _T0 + timedelta(minutes=8),
        classified_ts=_T0 + timedelta(minutes=8),
        had_reversal=True,
        reversal_close_through_level=True,
        reversal_bar_ts=_T0 + timedelta(minutes=7),
    )

    sweep_event = project_liquidity_sweep(sweep)
    order_block_event = project_order_block(_order_block())
    ote_event = project_ote_zone(_ote_zone())

    assert sweep_event.family == EventFamily.LIQUIDITY
    assert sweep_event.event_type == "liquidity_sweep"
    assert sweep_event.status == EventStatus.CONFIRMED
    assert len(sweep_event.source_refs) == 1
    assert sweep_event.source_refs[0].kind == "bsl"
    assert sweep_event.source_refs[0].id == pool.id
    assert sweep_event.quality_flags["had_reversal"] is True
    assert sweep_event.price_level == Decimal("105")

    assert order_block_event.family == EventFamily.PDA
    assert order_block_event.event_type == "order_block"
    assert order_block_event.status == EventStatus.CONFIRMED
    assert order_block_event.direction == Direction.BEARISH
    assert order_block_event.price_zone is not None
    assert order_block_event.price_zone.top == Decimal("101")
    assert order_block_event.price_zone.bottom == Decimal("99")
    assert order_block_event.quality_flags["formation_type"] == "reversal"

    assert ote_event.family == EventFamily.PDA
    assert ote_event.event_type == "ote_zone"
    assert ote_event.status == EventStatus.CONFIRMED
    assert ote_event.direction == Direction.BEARISH
    assert ote_event.price_zone is not None
    assert ote_event.price_zone.top == Decimal("105.8")
    assert ote_event.price_zone.bottom == Decimal("102.4")
    assert ote_event.price_zone.ce == Decimal("104.1")


def test_required_m1_event_set_can_be_projected() -> None:
    pool = _pool()
    events = project_legacy_events(
        [
            _fvg(),
            _breaker(),
            _structure_event(),
            _displacement(),
            pool,
            _sweep(pool.id),
        ]
    )

    by_type = {event.event_type: event for event in events}
    assert {"fvg", "breaker_block", "mss", "displacement", "bsl", "liquidity_sweep"} <= set(by_type)
    assert by_type["breaker_block"].family == EventFamily.PDA
    assert by_type["breaker_block"].status == EventStatus.CONFIRMED


def test_bulk_projection_keeps_only_resolvable_source_refs() -> None:
    pool = _pool()
    events = project_legacy_events([pool, _sweep(pool.id), _order_block()])

    by_type = {event.event_type: event for event in events}
    assert by_type["liquidity_sweep"].source_refs == [by_type["bsl"].ref]
    assert by_type["order_block"].source_refs == []
