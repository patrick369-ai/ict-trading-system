"""M1 contract-facing trading flow orchestration."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from ..entry_engine.candidates import build_ote_trade_candidate, build_unicorn_trade_candidate
from ..entry_engine.models import TradeCandidate
from ..market_state.models import MarketStateSnapshot
from ..order_engine.factory import build_order_intent
from ..order_engine.models import OrderIntent
from ..risk_engine.evaluator import evaluate_trade_candidate
from ..risk_engine.models import RiskDecision
from ..setup_engine.models import SetupDecision, SetupDecisionStatus
from ..setup_engine.ote import decide_ote_setup
from ..setup_engine.unicorn import decide_unicorn_setup
from .models import TradingPlan


class UnicornTradingFlowResult(BaseModel):
    """Result envelope for the deterministic M1 Unicorn flow."""

    model_config = ConfigDict(frozen=True)

    setup_decision: SetupDecision | None = None
    trade_candidate: TradeCandidate | None = None
    risk_decision: RiskDecision | None = None
    order_intent: OrderIntent | None = None
    rejection_reasons: list[str] = Field(default_factory=list)


class OTETradingFlowResult(BaseModel):
    """Result envelope for the deterministic M1 OTE flow."""

    model_config = ConfigDict(frozen=True)

    setup_decision: SetupDecision | None = None
    trade_candidate: TradeCandidate | None = None
    risk_decision: RiskDecision | None = None
    order_intent: OrderIntent | None = None
    rejection_reasons: list[str] = Field(default_factory=list)


def run_unicorn_trading_flow(
    snapshot: MarketStateSnapshot,
    plan: TradingPlan | None,
    *,
    account_equity: Decimal | None = Decimal("100000"),
    point_value: Decimal | None = None,
    open_positions: int = 0,
    current_daily_loss_pct: Decimal = Decimal("0"),
    current_session: str | None = None,
    decided_at: datetime | None = None,
) -> UnicornTradingFlowResult:
    """Run ``snapshot + plan -> setup -> candidate -> risk -> order``."""

    if plan is None:
        return UnicornTradingFlowResult(rejection_reasons=["TradingPlan is required"])

    setup_decision = decide_unicorn_setup(
        snapshot,
        plan,
        current_session=current_session,
        decided_at=decided_at,
    )
    if setup_decision.status != SetupDecisionStatus.CONFIRMED:
        return UnicornTradingFlowResult(
            setup_decision=setup_decision,
            rejection_reasons=[
                *setup_decision.missing_requirements,
                *setup_decision.invalidation,
            ],
        )

    trade_candidate = build_unicorn_trade_candidate(snapshot, plan, setup_decision)
    risk_decision = evaluate_trade_candidate(
        trade_candidate,
        plan.risk_budget,
        account_equity=account_equity,
        point_value=point_value,
        open_positions=open_positions,
        current_daily_loss_pct=current_daily_loss_pct,
        decided_at=decided_at,
    )
    order_intent = build_order_intent(trade_candidate, risk_decision, created_at=decided_at)

    return UnicornTradingFlowResult(
        setup_decision=setup_decision,
        trade_candidate=trade_candidate,
        risk_decision=risk_decision,
        order_intent=order_intent,
        rejection_reasons=list(risk_decision.rejection_reasons),
    )


def run_ote_trading_flow(
    snapshot: MarketStateSnapshot,
    plan: TradingPlan | None,
    *,
    account_equity: Decimal | None = Decimal("100000"),
    point_value: Decimal | None = None,
    open_positions: int = 0,
    current_daily_loss_pct: Decimal = Decimal("0"),
    current_session: str | None = None,
    decided_at: datetime | None = None,
) -> OTETradingFlowResult:
    """Run ``snapshot + plan -> OTE setup -> candidate -> risk -> order``."""

    if plan is None:
        return OTETradingFlowResult(rejection_reasons=["TradingPlan is required"])

    setup_decision = decide_ote_setup(
        snapshot,
        plan,
        current_session=current_session,
        decided_at=decided_at,
    )
    if setup_decision.status != SetupDecisionStatus.CONFIRMED:
        return OTETradingFlowResult(
            setup_decision=setup_decision,
            rejection_reasons=[
                *setup_decision.missing_requirements,
                *setup_decision.invalidation,
            ],
        )

    trade_candidate = build_ote_trade_candidate(snapshot, plan, setup_decision)
    risk_decision = evaluate_trade_candidate(
        trade_candidate,
        plan.risk_budget,
        account_equity=account_equity,
        point_value=point_value,
        open_positions=open_positions,
        current_daily_loss_pct=current_daily_loss_pct,
        decided_at=decided_at,
    )
    order_intent = build_order_intent(trade_candidate, risk_decision, created_at=decided_at)

    return OTETradingFlowResult(
        setup_decision=setup_decision,
        trade_candidate=trade_candidate,
        risk_decision=risk_decision,
        order_intent=order_intent,
        rejection_reasons=list(risk_decision.rejection_reasons),
    )


__all__ = [
    "OTETradingFlowResult",
    "UnicornTradingFlowResult",
    "run_ote_trading_flow",
    "run_unicorn_trading_flow",
]
