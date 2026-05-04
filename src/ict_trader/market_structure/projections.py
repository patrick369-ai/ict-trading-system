"""Projection from legacy PDA detector objects to M1 market structure events."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from ict_trader.pda_engine import (
    BPR,
    CISD,
    FVG,
    IFVG,
    BPRState,
    BreakerBlock,
    BreakerState,
    CISDState,
    Displacement,
    DisplacementState,
    EqualLevels,
    EqualLevelsState,
    FVGDirection,
    FVGState,
    IFVGState,
    LiquidityPool,
    LiquidityPoolState,
    LiquidityPoolType,
    LiquiditySweep,
    LiquiditySweepState,
    OBState,
    OpeningGap,
    OpeningGapState,
    OrderBlock,
    OTEZone,
    OTEZoneState,
    StructureEvent,
    StructureEventState,
)

from .models import Direction, EntityRef, EventFamily, EventStatus, MarketStructureEvent, PriceZone

_CONTEXT = "market_structure"

_STATE_STATUS: dict[tuple[type[object], object], EventStatus] = {
    (FVGState, FVGState.ACTIVE): EventStatus.CONFIRMED,
    (FVGState, FVGState.TESTED): EventStatus.CONFIRMED,
    (FVGState, FVGState.MITIGATED): EventStatus.CONSUMED,
    (FVGState, FVGState.INVERTED): EventStatus.CONSUMED,
    (IFVGState, IFVGState.FORMED): EventStatus.CONFIRMED,
    (IFVGState, IFVGState.ACTIVE): EventStatus.CONFIRMED,
    (IFVGState, IFVGState.TESTED): EventStatus.CONFIRMED,
    (IFVGState, IFVGState.VALIDATED): EventStatus.CONSUMED,
    (IFVGState, IFVGState.FAILED): EventStatus.INVALIDATED,
    (OBState, OBState.ACTIVE): EventStatus.CONFIRMED,
    (OBState, OBState.TESTED): EventStatus.CONFIRMED,
    (OBState, OBState.VALIDATED): EventStatus.CONFIRMED,
    (OBState, OBState.BROKEN): EventStatus.INVALIDATED,
    (BreakerState, BreakerState.FORMED): EventStatus.CONFIRMED,
    (BreakerState, BreakerState.TESTED): EventStatus.CONFIRMED,
    (BreakerState, BreakerState.VALIDATED): EventStatus.CONFIRMED,
    (BreakerState, BreakerState.INVALIDATED): EventStatus.INVALIDATED,
    (StructureEventState, StructureEventState.DETECTED): EventStatus.CONFIRMED,
    (StructureEventState, StructureEventState.VALIDATED): EventStatus.CONFIRMED,
    (StructureEventState, StructureEventState.FAILED): EventStatus.INVALIDATED,
    (DisplacementState, DisplacementState.DETECTED): EventStatus.CONFIRMED,
    (DisplacementState, DisplacementState.VALIDATED): EventStatus.CONFIRMED,
    (DisplacementState, DisplacementState.FADED): EventStatus.INVALIDATED,
    (LiquidityPoolState, LiquidityPoolState.ACTIVE): EventStatus.CONFIRMED,
    (LiquidityPoolState, LiquidityPoolState.SWEPT): EventStatus.CONSUMED,
    (LiquiditySweepState, LiquiditySweepState.ACTIVE): EventStatus.CONFIRMED,
    (LiquiditySweepState, LiquiditySweepState.CLASSIFIED): EventStatus.CONFIRMED,
    (EqualLevelsState, EqualLevelsState.ACTIVE): EventStatus.CONFIRMED,
    (EqualLevelsState, EqualLevelsState.SWEPT): EventStatus.CONSUMED,
    (OTEZoneState, OTEZoneState.ACTIVE): EventStatus.CONFIRMED,
    (OTEZoneState, OTEZoneState.ENTERED): EventStatus.CONSUMED,
    (BPRState, BPRState.ACTIVE): EventStatus.CONFIRMED,
    (BPRState, BPRState.TESTED): EventStatus.CONSUMED,
    (OpeningGapState, OpeningGapState.ACTIVE): EventStatus.CONFIRMED,
    (OpeningGapState, OpeningGapState.FILLED): EventStatus.CONSUMED,
    (CISDState, CISDState.ACTIVE): EventStatus.CONFIRMED,
    (CISDState, CISDState.CONFIRMED): EventStatus.CONFIRMED,
}


class UnsupportedLegacyProjectionError(ValueError):
    """Raised when a legacy object or state has no M1 contract mapping."""


def project_legacy_event(legacy: object) -> MarketStructureEvent:
    """Project one legacy detector object into ``MarketStructureEvent``."""

    if isinstance(legacy, FVG):
        return project_fvg(legacy)
    if isinstance(legacy, IFVG):
        return project_ifvg(legacy)
    if isinstance(legacy, OrderBlock):
        return project_order_block(legacy)
    if isinstance(legacy, BreakerBlock):
        return project_breaker_block(legacy)
    if isinstance(legacy, StructureEvent):
        return project_structure_event(legacy)
    if isinstance(legacy, Displacement):
        return project_displacement(legacy)
    if isinstance(legacy, LiquidityPool):
        return project_liquidity_pool(legacy)
    if isinstance(legacy, LiquiditySweep):
        return project_liquidity_sweep(legacy)
    if isinstance(legacy, EqualLevels):
        return project_equal_levels(legacy)
    if isinstance(legacy, OTEZone):
        return project_ote_zone(legacy)
    if isinstance(legacy, BPR):
        return project_bpr(legacy)
    if isinstance(legacy, OpeningGap):
        return project_opening_gap(legacy)
    if isinstance(legacy, CISD):
        return project_cisd(legacy)
    raise UnsupportedLegacyProjectionError(f"unsupported legacy object: {type(legacy).__name__}")


def project_legacy_events(legacy_events: Iterable[object]) -> list[MarketStructureEvent]:
    return _drop_unresolved_source_refs([project_legacy_event(event) for event in legacy_events])


def project_fvg(fvg: FVG) -> MarketStructureEvent:
    return _make(
        id=fvg.id,
        symbol=fvg.symbol,
        timeframe=fvg.timeframe,
        family=EventFamily.PDA,
        event_type="fvg",
        direction=_direction(fvg.direction),
        state=fvg.state,
        formed_at=fvg.right_ts,
        state_history=fvg.state_history,
        price_zone=_zone(fvg.top, fvg.bottom, fvg.ce),
        quality_flags={
            "strength": fvg.strength.value,
            "has_displacement": fvg.has_displacement,
            "htf_aligned": fvg.htf_aligned,
            "in_killzone": fvg.in_killzone,
            "size": fvg.size,
        },
    )


def project_ifvg(ifvg: IFVG) -> MarketStructureEvent:
    return _make(
        id=ifvg.id,
        symbol=ifvg.symbol,
        timeframe=ifvg.timeframe,
        family=EventFamily.PDA,
        event_type="ifvg",
        direction=_direction(ifvg.direction),
        state=ifvg.state,
        formed_at=ifvg.formed_ts,
        state_history=ifvg.state_history,
        price_zone=_zone(ifvg.top, ifvg.bottom, ifvg.ce),
        source_refs=[_ref("fvg", ifvg.parent_fvg_id)],
        quality_flags={
            "had_stop_hunt_before": ifvg.had_stop_hunt_before,
            "had_displacement_on_invert": ifvg.had_displacement_on_invert,
            "htf_aligned": ifvg.htf_aligned,
            "in_killzone": ifvg.in_killzone,
        },
    )


def project_order_block(order_block: OrderBlock) -> MarketStructureEvent:
    return _make(
        id=order_block.id,
        symbol=order_block.symbol,
        timeframe=order_block.timeframe,
        family=EventFamily.PDA,
        event_type="order_block",
        direction=_direction(order_block.direction),
        state=order_block.state,
        formed_at=order_block.displacement_bar_ts,
        state_history=order_block.state_history,
        price_zone=_zone(order_block.high, order_block.low, order_block.mt),
        source_refs=[_ref("displacement", order_block.displacement_id)],
        quality_flags={
            "formation_type": order_block.formation_type.value,
            "htf_aligned": order_block.htf_aligned,
            "at_htf_pda": order_block.at_htf_pda,
            "in_killzone": order_block.in_killzone,
            "swept_liquidity_before": order_block.swept_liquidity_before,
            "had_stop_hunt_through_ob": order_block.had_stop_hunt_through_ob,
        },
    )


def project_breaker_block(breaker: BreakerBlock) -> MarketStructureEvent:
    return _make(
        id=breaker.id,
        symbol=breaker.symbol,
        timeframe=breaker.timeframe,
        family=EventFamily.PDA,
        event_type="breaker_block",
        direction=_direction(breaker.direction),
        state=breaker.state,
        formed_at=breaker.formed_ts,
        state_history=breaker.state_history,
        price_zone=_zone(breaker.top, breaker.bottom, breaker.ce),
        source_refs=[
            _ref("order_block", breaker.parent_ob_id),
            _ref("displacement", breaker.parent_ob_displacement_id),
        ],
        quality_flags={
            "mss_confirmed": breaker.mss_confirmed,
            "htf_aligned": breaker.htf_aligned,
            "at_htf_pda": breaker.at_htf_pda,
            "in_killzone": breaker.in_killzone,
            "parent_had_stop_hunt": breaker.parent_had_stop_hunt,
        },
    )


def project_structure_event(event: StructureEvent) -> MarketStructureEvent:
    return _make(
        id=event.id,
        symbol=event.symbol,
        timeframe=event.timeframe,
        family=EventFamily.STRUCTURE,
        event_type=event.event_type.value,
        direction=_direction(event.direction),
        state=event.state,
        formed_at=event.trigger_bar_ts,
        state_history=event.state_history,
        price_level=event.swing_price,
        quality_flags={
            "prior_dir": str(event.prior_dir),
            "new_dir": str(event.new_dir),
            "trigger_bar_close": event.trigger_bar_close,
            "prior_liquidity_swept": event.prior_liquidity_swept,
        },
    )


def project_displacement(displacement: Displacement) -> MarketStructureEvent:
    return _make(
        id=displacement.id,
        symbol=displacement.symbol,
        timeframe=displacement.timeframe,
        family=EventFamily.STRUCTURE,
        event_type="displacement",
        direction=_direction(displacement.direction),
        state=displacement.state,
        formed_at=displacement.displacement_bar_ts,
        state_history=displacement.state_history,
        price_level=displacement.anchor_open,
        quality_flags={
            "displacement_bar_close": displacement.displacement_bar_close,
            "left_fvg": displacement.left_fvg,
            "htf_aligned": displacement.htf_aligned,
            "in_killzone": displacement.in_killzone,
        },
    )


def project_liquidity_pool(pool: LiquidityPool) -> MarketStructureEvent:
    return _make(
        id=pool.id,
        symbol=pool.symbol,
        timeframe=pool.timeframe,
        family=EventFamily.LIQUIDITY,
        event_type=pool.pool_type.value,
        direction=_direction(pool.direction),
        state=pool.state,
        formed_at=pool.swing_ts,
        state_history=pool.state_history,
        price_level=pool.price,
        quality_flags={
            "swept_by_bar_close": pool.swept_by_bar_close,
            "htf_aligned": pool.htf_aligned,
            "in_killzone": pool.in_killzone,
        },
    )


def project_liquidity_sweep(sweep: LiquiditySweep) -> MarketStructureEvent:
    return _make(
        id=sweep.id,
        symbol=sweep.symbol,
        timeframe=sweep.timeframe,
        family=EventFamily.LIQUIDITY,
        event_type="liquidity_sweep",
        direction=_direction(sweep.direction),
        state=sweep.state,
        formed_at=sweep.swept_ts,
        state_history=sweep.state_history,
        price_level=sweep.pool_price,
        source_refs=[_ref(_pool_ref_kind(sweep.direction), sweep.parent_pool_id)],
        quality_flags={
            "had_reversal": sweep.had_reversal,
            "reversal_close_through_level": sweep.reversal_close_through_level,
            "swept_by_bar_close": sweep.swept_by_bar_close,
            "magnitude": sweep.magnitude,
        },
    )


def project_equal_levels(levels: EqualLevels) -> MarketStructureEvent:
    price_zone: PriceZone | None = None
    price_level: Decimal | None = levels.price_avg
    if levels.price_max > levels.price_min:
        price_zone = _zone(levels.price_max, levels.price_min, levels.price_avg)
        price_level = None
    return _make(
        id=levels.id,
        symbol=levels.symbol,
        timeframe=levels.timeframe,
        family=EventFamily.LIQUIDITY,
        event_type=levels.levels_type.value,
        direction=_direction(levels.direction),
        state=levels.state,
        formed_at=levels.formed_ts,
        state_history=levels.state_history,
        price_zone=price_zone,
        price_level=price_level,
        source_refs=[
            _ref(_pool_ref_kind(levels.direction), pool_id)
            for pool_id in levels.constituent_pool_ids
        ],
        quality_flags={
            "is_smooth": levels.is_smooth,
            "constituent_count": str(levels.constituent_count),
            "spread": levels.spread,
        },
    )


def project_ote_zone(ote_zone: OTEZone) -> MarketStructureEvent:
    return _make(
        id=ote_zone.id,
        symbol=ote_zone.symbol,
        timeframe=ote_zone.timeframe,
        family=EventFamily.PDA,
        event_type="ote_zone",
        direction=_direction(ote_zone.direction),
        state=ote_zone.state,
        formed_at=ote_zone.leg_end_ts,
        state_history=ote_zone.state_history,
        price_zone=_zone(ote_zone.top, ote_zone.bottom, ote_zone.sweet_spot_price),
        quality_flags={
            "entered_at_sweet_spot": ote_zone.entered_at_sweet_spot,
            "sweet_spot_price": ote_zone.sweet_spot_price,
        },
    )


def project_bpr(bpr: BPR) -> MarketStructureEvent:
    return _make(
        id=bpr.id,
        symbol=bpr.symbol,
        timeframe=bpr.timeframe,
        family=EventFamily.PDA,
        event_type="bpr",
        direction=None,
        state=bpr.state,
        formed_at=bpr.formed_ts,
        state_history=bpr.state_history,
        price_zone=_zone(bpr.top, bpr.bottom, bpr.ce),
        source_refs=[
            _ref("fvg", bpr.parent_bullish_fvg_id),
            _ref("fvg", bpr.parent_bearish_fvg_id),
        ],
        quality_flags={"test_body_inside": bpr.test_body_inside},
    )


def project_opening_gap(opening_gap: OpeningGap) -> MarketStructureEvent:
    return _make(
        id=opening_gap.id,
        symbol=opening_gap.symbol,
        timeframe=opening_gap.timeframe,
        family=EventFamily.PDA,
        event_type="opening_gap",
        direction=_direction(opening_gap.direction),
        state=opening_gap.state,
        formed_at=opening_gap.next_open_ts,
        state_history=opening_gap.state_history,
        price_zone=_zone(opening_gap.top, opening_gap.bottom, opening_gap.ce),
        quality_flags={
            "gap_type": opening_gap.gap_type.value,
            "filled_by_bar_close": opening_gap.filled_by_bar_close,
        },
    )


def project_cisd(cisd: CISD) -> MarketStructureEvent:
    return _make(
        id=cisd.id,
        symbol=cisd.symbol,
        timeframe=cisd.timeframe,
        family=EventFamily.STRUCTURE,
        event_type="cisd",
        direction=_direction(cisd.direction),
        state=cisd.state,
        formed_at=cisd.trigger_bar_ts,
        state_history=cisd.state_history,
        price_level=cisd.sensitive_price,
        source_refs=[_ref("ifvg", cisd.parent_ifvg_id)],
        quality_flags={
            "had_stop_raid_before": cisd.had_stop_raid_before,
            "at_htf_pda": cisd.at_htf_pda,
            "had_reversal_displacement": cisd.had_reversal_displacement,
        },
    )


def _make(
    *,
    id: UUID,
    symbol: str,
    timeframe: Any,
    family: EventFamily,
    event_type: str,
    direction: Direction | None,
    state: object,
    formed_at: datetime,
    state_history: Iterable[tuple[object, datetime]],
    price_zone: PriceZone | None = None,
    price_level: Decimal | None = None,
    source_refs: list[EntityRef] | None = None,
    quality_flags: dict[str, bool | Decimal | str | None] | None = None,
) -> MarketStructureEvent:
    status = _status(state, event_type)
    state_at = _state_time(state_history, state, formed_at)
    return MarketStructureEvent(
        id=id,
        symbol=symbol,
        timeframe=timeframe,
        family=family,
        event_type=event_type,
        direction=direction,
        status=status,
        formed_at=formed_at,
        confirmed_at=formed_at if status != EventStatus.CANDIDATE else None,
        invalidated_at=state_at if status == EventStatus.INVALIDATED else None,
        price_zone=price_zone,
        price_level=price_level,
        source_refs=source_refs or [],
        quality_flags=quality_flags or {},
        raw_ref=_ref(event_type, id),
    )


def _status(state: object, legacy_type: str) -> EventStatus:
    try:
        return _STATE_STATUS[(type(state), state)]
    except KeyError as exc:
        raise UnsupportedLegacyProjectionError(
            f"unsupported legacy state for {legacy_type}: {state!r}"
        ) from exc


def _state_time(
    state_history: Iterable[tuple[object, datetime]],
    current_state: object,
    fallback: datetime,
) -> datetime:
    for state, ts in reversed(list(state_history)):
        if state == current_state:
            return ts
    return fallback


def _direction(direction: FVGDirection) -> Direction:
    return Direction.BULLISH if direction == FVGDirection.BULLISH else Direction.BEARISH


def _ref(kind: str, id: UUID) -> EntityRef:
    return EntityRef(kind=kind, id=id, context=_CONTEXT)


def _zone(top: Decimal, bottom: Decimal, ce: Decimal | None) -> PriceZone:
    return PriceZone(top=top, bottom=bottom, ce=ce)


def _pool_ref_kind(direction: FVGDirection) -> str:
    return (
        LiquidityPoolType.BSL.value
        if direction == FVGDirection.BULLISH
        else LiquidityPoolType.SSL.value
    )


def _drop_unresolved_source_refs(
    events: list[MarketStructureEvent],
) -> list[MarketStructureEvent]:
    event_refs = {event.ref for event in events}
    out: list[MarketStructureEvent] = []
    for event in events:
        resolved_refs = [ref for ref in event.source_refs if ref in event_refs]
        if len(resolved_refs) == len(event.source_refs):
            out.append(event)
            continue
        out.append(event.model_copy(update={"source_refs": resolved_refs}))
    return out


__all__ = [
    "UnsupportedLegacyProjectionError",
    "project_bpr",
    "project_breaker_block",
    "project_cisd",
    "project_displacement",
    "project_equal_levels",
    "project_fvg",
    "project_ifvg",
    "project_legacy_event",
    "project_legacy_events",
    "project_liquidity_pool",
    "project_liquidity_sweep",
    "project_opening_gap",
    "project_order_block",
    "project_ote_zone",
    "project_structure_event",
]
