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
    find_unresolved_event_source_refs,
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
    source_refs: list[EntityRef] | None = None,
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
        source_refs=source_refs or [],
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


def test_builder_exposes_setup_evidence_events_through_public_snapshot_boundary() -> None:
    fvg = _event(
        "fvg",
        EventFamily.PDA,
        1,
        direction=Direction.BEARISH,
        price_zone=PriceZone(top=Decimal("105"), bottom=Decimal("103"), ce=Decimal("104")),
    )
    order_block = _event(
        "order_block",
        EventFamily.PDA,
        2,
        direction=Direction.BEARISH,
        price_zone=PriceZone(top=Decimal("106"), bottom=Decimal("102"), ce=Decimal("104")),
    )
    active_ote = _event(
        "ote_zone",
        EventFamily.PDA,
        3,
        direction=Direction.BEARISH,
        price_zone=PriceZone(top=Decimal("106"), bottom=Decimal("102"), ce=Decimal("104")),
    )
    consumed_ote = _event(
        "ote_zone",
        EventFamily.PDA,
        4,
        status=EventStatus.CONSUMED,
        direction=Direction.BEARISH,
        price_zone=PriceZone(top=Decimal("108"), bottom=Decimal("104"), ce=Decimal("106")),
    )
    sweep = _event(
        "liquidity_sweep",
        EventFamily.LIQUIDITY,
        5,
        direction=Direction.BULLISH,
        price_level=Decimal("110"),
    )

    snapshot = build_market_state_snapshot(
        symbol="MNQ",
        as_of=_T0 + timedelta(minutes=6),
        base_timeframe=Timeframe.M1,
        data_watermark=_T0 + timedelta(minutes=6),
        events=[fvg, order_block, active_ote, consumed_ote, sweep],
        latest_price=Decimal("104"),
    )

    visible_events = [*snapshot.active_events, *snapshot.recent_events]
    assert {event.event_type for event in visible_events} == {
        "fvg",
        "liquidity_sweep",
        "order_block",
        "ote_zone",
    }
    assert snapshot.resolve_ref(fvg.ref) == fvg
    assert snapshot.resolve_ref(order_block.ref) == order_block
    assert snapshot.resolve_ref(active_ote.ref) == active_ote
    assert snapshot.resolve_ref(consumed_ote.ref) == consumed_ote
    assert snapshot.resolve_ref(sweep.ref) == sweep

    assert snapshot.structure_map.active_fvgs == [fvg.ref]
    assert snapshot.structure_map.active_order_blocks == [order_block.ref]
    assert active_ote.ref in snapshot.timeframe_states[Timeframe.M1].active_pda_refs
    assert consumed_ote in snapshot.recent_events
    assert sweep.ref in snapshot.timeframe_states[Timeframe.M1].active_liquidity_refs
    assert sweep.ref in snapshot.liquidity_map.recently_swept
    assert find_unresolved_snapshot_refs(snapshot) == []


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


def test_event_source_ref_audit_reports_unresolved_refs() -> None:
    missing_ref = EntityRef(kind="displacement", id=uuid4(), context="market_structure")
    event = _event(
        "order_block",
        EventFamily.PDA,
        1,
        price_zone=PriceZone(top=Decimal("105"), bottom=Decimal("100"), ce=Decimal("102.5")),
        source_refs=[missing_ref],
    )

    unresolved = find_unresolved_event_source_refs([event])
    assert len(unresolved) == 1
    assert "order_block.source_refs[0] unresolved" in unresolved[0]


def test_builder_allows_resolved_event_source_refs() -> None:
    displacement = _event(
        "displacement",
        EventFamily.STRUCTURE,
        1,
        price_level=Decimal("101"),
    )
    order_block = _event(
        "order_block",
        EventFamily.PDA,
        2,
        price_zone=PriceZone(top=Decimal("105"), bottom=Decimal("100"), ce=Decimal("102.5")),
        source_refs=[displacement.ref],
    )

    snapshot = build_market_state_snapshot(
        symbol="MNQ",
        as_of=_T0 + timedelta(minutes=3),
        base_timeframe=Timeframe.M1,
        data_watermark=_T0 + timedelta(minutes=3),
        events=[displacement, order_block],
        latest_price=Decimal("101"),
    )

    assert find_unresolved_snapshot_refs(snapshot) == []
    assert snapshot.resolve_ref(order_block.source_refs[0]) == displacement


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
