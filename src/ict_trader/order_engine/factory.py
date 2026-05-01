"""OrderIntent factory gated by ``RiskDecision``."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

from ..entry_engine.models import TradeCandidate
from ..market_structure.models import Direction
from ..risk_engine.models import RiskDecision, RiskDecisionStatus
from .models import OrderIntent, OrderIntentStatus, OrderSide, OrderType


def build_order_intent(
    candidate: TradeCandidate,
    risk_decision: RiskDecision,
    *,
    order_type: OrderType = OrderType.LIMIT,
    time_in_force: str = "GTC",
    created_at: datetime | None = None,
) -> OrderIntent:
    """Create an order intent without bypassing the risk gate."""

    if risk_decision.candidate_id != candidate.id:
        raise ValueError("RiskDecision.candidate_id must match TradeCandidate.id")

    approved = risk_decision.status == RiskDecisionStatus.APPROVED
    quantity = risk_decision.position_size if approved else Decimal("0")
    status = OrderIntentStatus.READY if approved else _non_approved_status(risk_decision)
    return OrderIntent(
        candidate_id=candidate.id,
        risk_decision_id=risk_decision.id,
        symbol=candidate.symbol,
        side=OrderSide.BUY if candidate.direction == Direction.BULLISH else OrderSide.SELL,
        order_type=order_type,
        quantity=quantity or Decimal("0"),
        entry_price=candidate.entry_price,
        stop_price=candidate.stop_price,
        target_prices=list(candidate.target_prices),
        time_in_force=time_in_force,
        status=status,
        created_at=created_at or datetime.now(UTC),
    )


def _non_approved_status(risk_decision: RiskDecision) -> OrderIntentStatus:
    if risk_decision.status == RiskDecisionStatus.REJECTED:
        return OrderIntentStatus.REJECTED
    return OrderIntentStatus.DRAFT


__all__ = ["build_order_intent"]
