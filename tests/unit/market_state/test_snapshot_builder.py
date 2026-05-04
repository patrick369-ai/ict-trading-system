"""MarketStateSnapshot builder tests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest

from ict_trader.data_pipeline.models import Timeframe
from ict_trader.market_state import (
    LiquidityMap,
    MarketStateSnapshot,
    SnapshotRefResolutionError,
    StructureMap,
    TimeframeState,
    assert_snapshot_refs_resolve,
    build_market_state_snapshot,
    find_unresolved_snapshot_refs,
)
from ict_trader.market_structure import (
    Direction,
    EntityRef,
    EventFamily,
    EventStatus,
    MarketStructureEvent,
    PriceZone,
)

_T0 = datetime(2026, 5, 1, 13, 0, tzinfo=UTC)


def _event(
    event_type: str,
    family: EventFamily,
    offset: int,
    *,
    status: EventStatus = EventStatus.CONFIRMED,
    direction: Direction | None = Direction.BULLISH,
    price_level: Decimal | None = None,
    price_zone: PriceZone | None = None,
) -> MarketStructureEvent:
    formed_at = _T0 + timedelta(minutes=offset)
    return MarketStructureEvent(
        symbol="MNQ",
        timeframe=Timeframe.M1,
        family=family,
        event_type=event_type,
        direction=direction,
        status=status,
        formed_at=formed_at,
        confirmed_at=formed_at if status != EventStatus.CANDIDATE else None,
        price_level=price_level,
        price_zone=price_zone,
    )


def test_builder_creates_resolvable_snapshot_refs() -> None:
    events = [
        _event("mss", EventFamily.STRUCTURE, 1, price_level=Decimal("100")),
        _event("bos", EventFamily.STRUCTURE, 2, price_level=Decimal("102")),
        _event("displacement", EventFamily.STRUCTURE, 3, price_level=Decimal("101")),
        _event(
            "fvg",
            EventFamily.PDA,
            4,
            price_zone=PriceZone(top=Decimal("101"), bottom=Decimal("99"), ce=Decimal("100")),
        ),
        _event(
            "breaker_block",
            EventFamily.PDA,
            5,
            direction=Direction.BEARISH,
            price_zone=PriceZone(top=Decimal("103"), bottom=Decimal("101"), ce=Decimal("102")),
        ),
        _event(
            "order_block",
            EventFamily.PDA,
            6,
            price_zone=PriceZone(top=Decimal("98"), bottom=Decimal("96"), ce=Decimal("97")),
        ),
        _event("bsl", EventFamily.LIQUIDITY, 7, price_level=Decimal("105")),
        _event(
            "ssl",
            EventFamily.LIQUIDITY,
            8,
            direction=Direction.BEARISH,
            price_level=Decimal("95"),
        ),
        _event("liquidity_sweep", EventFamily.LIQUIDITY, 9, price_level=Decimal("105")),
        _event(
            "bsl",
            EventFamily.LIQUIDITY,
            10,
            status=EventStatus.CONSUMED,
            price_level=Decimal("106"),
        ),
    ]

    snapshot = build_market_state_snapshot(
        symbol="MNQ",
        as_of=_T0 + timedelta(minutes=11),
        base_timeframe=Timeframe.M1,
        data_watermark=_T0 + timedelta(minutes=11),
        events=events,
        latest_price=Decimal("101"),
    )

    assert find_unresolved_snapshot_refs(snapshot) == []
    assert snapshot.structure_map.current_direction == Direction.BULLISH
    assert snapshot.structure_map.last_shift == events[0].ref
    assert snapshot.structure_map.last_continuation == events[1].ref
    assert snapshot.timeframe_states[Timeframe.M1].active_displacement == events[2].ref
    assert snapshot.structure_map.active_fvgs == [events[3].ref]
    assert snapshot.structure_map.active_breakers == [events[4].ref]
    assert snapshot.structure_map.active_order_blocks == [events[5].ref]
    assert snapshot.liquidity_map.nearest_bsl == events[6].ref
    assert snapshot.liquidity_map.nearest_ssl == events[7].ref
    assert events[8].ref in snapshot.liquidity_map.recently_swept
    assert events[9] in snapshot.recent_events


def test_unresolved_visible_refs_fail_invariant() -> None:
    missing_ref = EntityRef(kind="fvg", id=uuid4(), context="market_structure")
    snapshot = MarketStateSnapshot(
        symbol="MNQ",
        as_of=_T0,
        base_timeframe=Timeframe.M1,
        data_watermark=_T0,
        timeframe_states={
            Timeframe.M1: TimeframeState(
                timeframe=Timeframe.M1,
                last_closed_candle_at=_T0,
                active_pda_refs=[missing_ref],
            )
        },
        active_events=[],
        recent_events=[],
        liquidity_map=LiquidityMap(),
        structure_map=StructureMap(primary_timeframe=Timeframe.M1, active_fvgs=[missing_ref]),
    )

    unresolved = find_unresolved_snapshot_refs(snapshot)
    assert len(unresolved) == 2
    assert "timeframe_states[1m].active_pda_refs[0]" in unresolved[0]
    with pytest.raises(SnapshotRefResolutionError):
        assert_snapshot_refs_resolve(snapshot)


def test_builder_does_not_derive_direction_from_displacement_only() -> None:
    events = [
        _event(
            "displacement",
            EventFamily.STRUCTURE,
            1,
            direction=Direction.BEARISH,
            price_level=Decimal("99"),
        )
    ]

    snapshot = build_market_state_snapshot(
        symbol="MNQ",
        as_of=_T0 + timedelta(minutes=2),
        base_timeframe=Timeframe.M1,
        data_watermark=_T0 + timedelta(minutes=2),
        events=events,
        latest_price=Decimal("100"),
    )

    assert snapshot.structure_map.current_direction is None
    assert snapshot.structure_map.last_shift is None
    assert snapshot.structure_map.last_continuation is None
    assert snapshot.timeframe_states[Timeframe.M1].orderflow_direction is None
