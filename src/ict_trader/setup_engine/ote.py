"""Deterministic OTE setup decision over M1 contracts."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from ..core import SetupModel
from ..market_state.models import MarketStateSnapshot
from ..market_structure.models import (
    Direction,
    EntityRef,
    EventFamily,
    EventStatus,
    MarketStructureEvent,
    PriceZone,
)
from .models import SetupDecision, SetupDecisionStatus

if TYPE_CHECKING:
    from ..planning.models import TradingPlan


def decide_ote_setup(
    snapshot: MarketStateSnapshot,
    plan: TradingPlan,
    *,
    current_session: str | None = None,
    decided_at: datetime | None = None,
) -> SetupDecision:
    """Return a fail-closed OTE ``SetupDecision`` from public contracts only."""

    missing: list[str] = []
    invalidation: list[str] = []
    explain: list[str] = []

    if plan.symbol != snapshot.symbol:
        invalidation.append("TradingPlan.symbol does not match MarketStateSnapshot.symbol")
    if SetupModel.OTE not in plan.allowed_setups:
        missing.append("TradingPlan.allowed_setups does not include OTE")
    if not plan.allowed_sessions:
        missing.append("TradingPlan.allowed_sessions is empty")
    elif current_session is not None and current_session not in plan.allowed_sessions:
        invalidation.append(
            f"current session {current_session} is not allowed by TradingPlan.allowed_sessions"
        )
    if plan.no_trade_conditions:
        invalidation.extend(
            f"no_trade_condition: {condition}" for condition in plan.no_trade_conditions
        )

    direction = _select_direction(snapshot, plan, missing, invalidation)
    plan_target = _resolve_plan_draw_on_liquidity(snapshot, plan, direction, missing)

    evidence: list[EntityRef] = []
    if direction is not None:
        visible_events = [*snapshot.active_events, *snapshot.recent_events]
        ote_zone = _latest_confirmed_event(
            visible_events,
            event_types={"ote_zone"},
            direction=direction,
        )
        shift = _latest_confirmed_event(
            visible_events,
            event_types={"mss", "bos"},
            direction=direction,
        )
        target_liquidity = _target_liquidity(snapshot, direction)

        _require_event(missing, "confirmed ote_zone", ote_zone)
        _require_event(missing, "confirmed mss or bos", shift)
        _require_event(missing, "confirmed opposing liquidity target", target_liquidity)

        reaction: MarketStructureEvent | None = None
        if ote_zone is not None and ote_zone.price_zone is None:
            missing.append("ote_zone.price_zone is required")
        if ote_zone is not None and ote_zone.price_zone is not None:
            reaction = _latest_overlapping_reaction(
                visible_events,
                ote_zone=ote_zone.price_zone,
                direction=direction,
            )
        _require_event(missing, "confirmed fvg or order_block overlapping ote_zone", reaction)

        if reaction is not None and reaction.price_zone is None:
            missing.append("fvg/order_block.price_zone is required")
        if target_liquidity is not None and target_liquidity.price_level is None:
            missing.append("opposing liquidity target price_level is required")

        evidence = _dedupe_refs(
            event.ref
            for event in (ote_zone, reaction, shift, target_liquidity, plan_target)
            if event is not None
        )

    if missing:
        explain.append("OTE setup failed closed because required contract evidence is missing")
    elif invalidation:
        explain.append("OTE setup invalidated by plan or symbol constraints")
    else:
        explain.append("OTE setup confirmed from MarketStateSnapshot and TradingPlan")

    status = SetupDecisionStatus.CONFIRMED
    if missing:
        status = SetupDecisionStatus.NOT_APPLICABLE
    elif invalidation:
        status = SetupDecisionStatus.INVALIDATED

    return SetupDecision(
        snapshot_id=snapshot.id,
        plan_id=plan.id,
        setup_model=SetupModel.OTE,
        status=status,
        direction=direction,
        decided_at=decided_at or snapshot.as_of,
        evidence=evidence if status == SetupDecisionStatus.CONFIRMED else [],
        missing_requirements=missing,
        invalidation=invalidation,
        explain=explain,
    )


def _select_direction(
    snapshot: MarketStateSnapshot,
    plan: TradingPlan,
    missing: list[str],
    invalidation: list[str],
) -> Direction | None:
    if not plan.allowed_directions:
        missing.append("TradingPlan.allowed_directions is empty")
        return None

    snapshot_direction = snapshot.structure_map.current_direction
    if snapshot_direction is None or snapshot_direction == Direction.NEUTRAL:
        missing.append("MarketStateSnapshot.structure_map.current_direction is not directional")
        return None
    if snapshot_direction not in plan.allowed_directions:
        invalidation.append(
            "snapshot direction "
            f"{snapshot_direction.value} is not allowed by TradingPlan.allowed_directions"
        )
        return snapshot_direction
    return snapshot_direction


def _resolve_plan_draw_on_liquidity(
    snapshot: MarketStateSnapshot,
    plan: TradingPlan,
    direction: Direction | None,
    missing: list[str],
) -> MarketStructureEvent | None:
    target = plan.draw_on_liquidity
    if target is None:
        missing.append("TradingPlan.draw_on_liquidity is required")
        return None

    event: MarketStructureEvent | None
    if isinstance(target, EntityRef):
        event = snapshot.resolve_ref(target)
        if event is None:
            missing.append(
                "TradingPlan.draw_on_liquidity EntityRef cannot be resolved in MarketStateSnapshot"
            )
            return None
    else:
        event = _resolve_decimal_target(snapshot, target)
        if event is None:
            missing.append(
                "TradingPlan.draw_on_liquidity Decimal cannot be traced to MarketStateSnapshot"
            )
            return None

    if event.status != EventStatus.CONFIRMED:
        missing.append("TradingPlan.draw_on_liquidity must reference confirmed liquidity/key_level")
        return None
    if event.family not in {EventFamily.LIQUIDITY, EventFamily.KEY_LEVEL}:
        missing.append("TradingPlan.draw_on_liquidity must reference liquidity/key_level")
        return None
    if direction is not None and event.direction not in {None, direction}:
        missing.append("TradingPlan.draw_on_liquidity direction conflicts with setup direction")
        return None
    return event


def _resolve_decimal_target(
    snapshot: MarketStateSnapshot,
    target: Decimal,
) -> MarketStructureEvent | None:
    matches = [
        event
        for event in [*snapshot.active_events, *snapshot.recent_events]
        if event.family in {EventFamily.LIQUIDITY, EventFamily.KEY_LEVEL}
        and _event_has_price(event, target)
    ]
    if not matches:
        return None
    return max(matches, key=lambda event: event.confirmed_at or event.formed_at)


def _event_has_price(event: MarketStructureEvent, target: Decimal) -> bool:
    if event.price_level == target:
        return True
    zone = event.price_zone
    return zone is not None and target in {zone.top, zone.bottom, zone.ce}


def _latest_confirmed_event(
    events: Iterable[MarketStructureEvent],
    *,
    event_types: set[str],
    direction: Direction,
) -> MarketStructureEvent | None:
    matches = [
        event
        for event in events
        if event.event_type in event_types
        and event.direction == direction
        and event.status == EventStatus.CONFIRMED
    ]
    if not matches:
        return None
    return max(matches, key=lambda event: event.confirmed_at or event.formed_at)


def _latest_overlapping_reaction(
    events: Iterable[MarketStructureEvent],
    *,
    ote_zone: PriceZone,
    direction: Direction,
) -> MarketStructureEvent | None:
    matches = [
        event
        for event in events
        if event.event_type in {"fvg", "order_block"}
        and event.direction == direction
        and event.status == EventStatus.CONFIRMED
        and event.price_zone is not None
        and _zones_overlap(ote_zone, event.price_zone)
    ]
    if not matches:
        return None
    return max(matches, key=lambda event: event.confirmed_at or event.formed_at)


def _zones_overlap(left: PriceZone, right: PriceZone) -> bool:
    return min(left.top, right.top) > max(left.bottom, right.bottom)


def _target_liquidity(
    snapshot: MarketStateSnapshot,
    direction: Direction,
) -> MarketStructureEvent | None:
    ref = (
        snapshot.liquidity_map.nearest_bsl
        if direction == Direction.BULLISH
        else snapshot.liquidity_map.nearest_ssl
    )
    if ref is None:
        return None
    event = snapshot.resolve_ref(ref)
    if (
        event is None
        or event.status != EventStatus.CONFIRMED
        or event.direction != direction
    ):
        return None
    return event


def _require_event(
    missing: list[str],
    requirement: str,
    event: MarketStructureEvent | None,
) -> None:
    if event is None:
        missing.append(requirement)


def _dedupe_refs(refs: Iterable[EntityRef]) -> list[EntityRef]:
    out: list[EntityRef] = []
    seen: set[EntityRef] = set()
    for ref in refs:
        if ref in seen:
            continue
        out.append(ref)
        seen.add(ref)
    return out


__all__ = ["decide_ote_setup"]
