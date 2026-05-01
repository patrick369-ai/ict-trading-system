"""Contract-focused tests for market_structure legacy projections."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

from ict_trader.data_pipeline.models import Timeframe
from ict_trader.market_structure import (
    Direction,
    EventFamily,
    EventStatus,
    project_displacement,
    project_fvg,
    project_legacy_events,
    project_liquidity_pool,
)
from ict_trader.pda_engine import (
    BreakerBlock,
    BreakerState,
    Displacement,
    DisplacementState,
    FVG,
    FVGDirection,
    FVGState,
    FVGStrength,
    LiquidityPool,
    LiquidityPoolState,
    LiquidityPoolType,
    LiquiditySweep,
    LiquiditySweepState,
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


def _sweep(pool_id) -> LiquiditySweep:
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
    assert {"fvg", "breaker_block", "mss", "displacement", "bsl", "liquidity_sweep"} <= set(
        by_type
    )
    assert by_type["breaker_block"].family == EventFamily.PDA
    assert by_type["breaker_block"].status == EventStatus.CONFIRMED
