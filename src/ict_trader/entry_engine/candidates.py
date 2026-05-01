"""TradeCandidate builders for M1 entry flow."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING

from ..core import SetupModel
from ..market_state.models import MarketStateSnapshot
from ..market_structure.models import Direction, EntityRef, MarketStructureEvent, PriceZone
from ..setup_engine.models import SetupDecision, SetupDecisionStatus
from .models import Setup, TradeCandidate

if TYPE_CHECKING:
    from ..planning.models import TradingPlan


@dataclass(frozen=True, slots=True)
class UnicornCandidateConfig:
    tick_size: Decimal = Decimal("0.25")
    sl_buffer_ticks: int = 4
    fallback_rr: Decimal = Decimal("3.0")
    expires_after: timedelta = timedelta(minutes=15)


@dataclass(frozen=True, slots=True)
class OTECandidateConfig:
    tick_size: Decimal = Decimal("0.25")
    sl_buffer_ticks: int = 5
    fallback_rr: Decimal = Decimal("3.0")
    expires_after: timedelta = timedelta(minutes=15)


def build_unicorn_trade_candidate(
    snapshot: MarketStateSnapshot,
    plan: TradingPlan,
    decision: SetupDecision,
    config: UnicornCandidateConfig | None = None,
) -> TradeCandidate:
    """Build a risk-ready Unicorn candidate from a confirmed setup decision."""

    cfg = config or UnicornCandidateConfig()
    if decision.status != SetupDecisionStatus.CONFIRMED:
        raise ValueError("TradeCandidate requires confirmed SetupDecision")
    if decision.plan_id != plan.id:
        raise ValueError("SetupDecision.plan_id must match TradingPlan.id")
    if decision.snapshot_id != snapshot.id:
        raise ValueError("SetupDecision.snapshot_id must match MarketStateSnapshot.id")
    if decision.direction is None:
        raise ValueError("confirmed SetupDecision must carry direction")

    fvg = _event_from_evidence(snapshot, decision.evidence, {"fvg"})
    reaction = _event_from_evidence(snapshot, decision.evidence, {"breaker_block", "order_block"})
    if fvg is None or fvg.price_zone is None:
        raise ValueError("confirmed Unicorn decision requires fvg price_zone evidence")
    if reaction is None or reaction.price_zone is None:
        raise ValueError("confirmed Unicorn decision requires reaction price_zone evidence")

    entry_zone = fvg.price_zone
    entry_price = _zone_entry(entry_zone)
    stop_price = _stop_price(decision.direction, reaction.price_zone, cfg)
    risk = abs(entry_price - stop_price)
    target_price = _target_price(snapshot, plan, decision.direction, entry_price, risk, cfg)

    return TradeCandidate(
        setup_decision_id=decision.id,
        plan_id=plan.id,
        symbol=snapshot.symbol,
        direction=decision.direction,
        entry_zone=entry_zone,
        entry_price=entry_price,
        stop_price=stop_price,
        target_prices=[target_price],
        expires_at=snapshot.as_of + cfg.expires_after,
        confluence_score=Decimal("1.0"),
        evidence=list(decision.evidence),
        created_at=snapshot.as_of,
    )


def build_ote_trade_candidate(
    snapshot: MarketStateSnapshot,
    plan: TradingPlan,
    decision: SetupDecision,
    config: OTECandidateConfig | None = None,
) -> TradeCandidate:
    """Build a risk-ready OTE candidate from a confirmed setup decision."""

    cfg = config or OTECandidateConfig()
    if decision.status != SetupDecisionStatus.CONFIRMED:
        raise ValueError("TradeCandidate requires confirmed SetupDecision")
    if decision.setup_model != SetupModel.OTE:
        raise ValueError("OTE TradeCandidate requires OTE SetupDecision")
    if decision.plan_id != plan.id:
        raise ValueError("SetupDecision.plan_id must match TradingPlan.id")
    if decision.snapshot_id != snapshot.id:
        raise ValueError("SetupDecision.snapshot_id must match MarketStateSnapshot.id")
    if decision.direction is None:
        raise ValueError("confirmed SetupDecision must carry direction")

    ote_zone = _event_from_evidence(snapshot, decision.evidence, {"ote_zone"})
    reaction = _event_from_evidence(snapshot, decision.evidence, {"fvg", "order_block"})
    if ote_zone is None or ote_zone.price_zone is None:
        raise ValueError("confirmed OTE decision requires ote_zone price_zone evidence")
    if reaction is None or reaction.price_zone is None:
        raise ValueError("confirmed OTE decision requires reaction price_zone evidence")

    entry_zone = ote_zone.price_zone
    entry_price = _ote_entry_price(entry_zone, ote_zone)
    stop_price = _ote_stop_price(decision.direction, entry_price, entry_zone, ote_zone, cfg)
    risk = abs(entry_price - stop_price)
    target_price = _target_price(snapshot, plan, decision.direction, entry_price, risk, cfg)

    return TradeCandidate(
        setup_decision_id=decision.id,
        plan_id=plan.id,
        symbol=snapshot.symbol,
        direction=decision.direction,
        entry_zone=entry_zone,
        entry_price=entry_price,
        stop_price=stop_price,
        target_prices=[target_price],
        expires_at=snapshot.as_of + cfg.expires_after,
        confluence_score=Decimal("1.0"),
        evidence=list(decision.evidence),
        created_at=snapshot.as_of,
    )


def project_setup_to_trade_candidate(
    setup: Setup,
    plan: TradingPlan,
    decision: SetupDecision,
    *,
    created_at: datetime | None = None,
    confluence_score: Decimal | None = None,
) -> TradeCandidate:
    """Compatibility projection from legacy ``Setup`` into ``TradeCandidate``.

    This adapter is intentionally gated by ``TradingPlan`` and a confirmed
    ``SetupDecision``. A legacy ``Setup`` is not an executable signal by itself.
    """

    if decision.status != SetupDecisionStatus.CONFIRMED:
        raise ValueError("legacy Setup projection requires confirmed SetupDecision")
    if decision.plan_id != plan.id:
        raise ValueError("SetupDecision.plan_id must match TradingPlan.id")
    if decision.setup_model != setup.model_name:
        raise ValueError("SetupDecision.setup_model must match legacy Setup.model_name")
    if decision.direction != setup.direction:
        raise ValueError("SetupDecision.direction must match legacy Setup.direction")
    if plan.symbol != setup.symbol:
        raise ValueError("TradingPlan.symbol must match legacy Setup.symbol")
    if setup.direction not in plan.allowed_directions:
        raise ValueError("legacy Setup.direction must be allowed by TradingPlan")

    target_prices = [price for price in (setup.tp1_price, setup.tp2_price) if price is not None]
    if not target_prices:
        raise ValueError("legacy Setup projection requires at least one target price")

    return TradeCandidate(
        setup_decision_id=decision.id,
        plan_id=plan.id,
        symbol=setup.symbol,
        direction=setup.direction,
        entry_price=setup.entry_price,
        stop_price=setup.sl_price,
        target_prices=target_prices,
        confluence_score=confluence_score,
        evidence=list(decision.evidence),
        created_at=created_at or setup.formation_ts,
    )


def _event_from_evidence(
    snapshot: MarketStateSnapshot,
    evidence: list[EntityRef],
    kinds: set[str],
) -> MarketStructureEvent | None:
    candidates = [
        event
        for ref in evidence
        if ref.kind in kinds
        for event in [snapshot.resolve_ref(ref)]
        if event is not None
    ]
    if not candidates:
        return None
    return max(candidates, key=lambda event: event.confirmed_at or event.formed_at)


def _zone_entry(zone: PriceZone) -> Decimal:
    return zone.ce if zone.ce is not None else (zone.top + zone.bottom) / Decimal("2")


def _stop_price(
    direction: Direction,
    reaction_zone: PriceZone,
    config: UnicornCandidateConfig,
) -> Decimal:
    buffer = config.tick_size * Decimal(config.sl_buffer_ticks)
    if direction == Direction.BULLISH:
        return reaction_zone.bottom - buffer
    return reaction_zone.top + buffer


def _ote_entry_price(zone: PriceZone, ote_zone: MarketStructureEvent) -> Decimal:
    sweet_spot = _decimal_quality_flag(ote_zone, "sweet_spot_price")
    if sweet_spot is not None and zone.bottom <= sweet_spot <= zone.top:
        return sweet_spot
    return _zone_entry(zone)


def _ote_stop_price(
    direction: Direction,
    entry_price: Decimal,
    entry_zone: PriceZone,
    ote_zone: MarketStructureEvent,
    config: OTECandidateConfig,
) -> Decimal:
    buffer = config.tick_size * Decimal(config.sl_buffer_ticks)
    leg_start = _decimal_quality_flag(ote_zone, "leg_start_price")
    if leg_start is not None:
        if direction == Direction.BULLISH and leg_start < entry_price:
            return leg_start - buffer
        if direction == Direction.BEARISH and leg_start > entry_price:
            return leg_start + buffer

    if direction == Direction.BULLISH:
        return entry_zone.bottom - buffer
    return entry_zone.top + buffer


def _decimal_quality_flag(event: MarketStructureEvent, key: str) -> Decimal | None:
    value = event.quality_flags.get(key)
    return value if isinstance(value, Decimal) else None


def _target_price(
    snapshot: MarketStateSnapshot,
    plan: TradingPlan,
    direction: Direction,
    entry_price: Decimal,
    risk: Decimal,
    config: UnicornCandidateConfig | OTECandidateConfig,
) -> Decimal:
    plan_target = _plan_target(snapshot, plan)
    if plan_target is not None and _target_on_profit_side(plan_target, entry_price, direction):
        return plan_target

    ref = (
        snapshot.liquidity_map.nearest_bsl
        if direction == Direction.BULLISH
        else snapshot.liquidity_map.nearest_ssl
    )
    if ref is not None:
        event = snapshot.resolve_ref(ref)
        if event is not None and event.price_level is not None:
            target = event.price_level
            if _target_on_profit_side(target, entry_price, direction):
                return target

    if direction == Direction.BULLISH:
        return entry_price + config.fallback_rr * risk
    return entry_price - config.fallback_rr * risk


def _plan_target(snapshot: MarketStateSnapshot, plan: TradingPlan) -> Decimal | None:
    target = plan.draw_on_liquidity
    if target is None:
        return None
    if isinstance(target, Decimal):
        return target
    event = snapshot.resolve_ref(target)
    if event is None:
        return None
    if event.price_level is not None:
        return event.price_level
    if event.price_zone is not None:
        return _zone_entry(event.price_zone)
    return None


def _target_on_profit_side(target: Decimal, entry: Decimal, direction: Direction) -> bool:
    if direction == Direction.BULLISH:
        return target > entry
    return target < entry


__all__ = [
    "OTECandidateConfig",
    "UnicornCandidateConfig",
    "build_ote_trade_candidate",
    "build_unicorn_trade_candidate",
    "project_setup_to_trade_candidate",
]
