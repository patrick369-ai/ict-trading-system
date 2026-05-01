"""Deterministic M1 risk evaluator."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

from ..entry_engine.models import TradeCandidate
from ..planning.models import RiskBudget
from .models import RiskDecision, RiskDecisionStatus


def evaluate_trade_candidate(
    candidate: TradeCandidate,
    risk_budget: RiskBudget,
    *,
    account_equity: Decimal | None = Decimal("100000"),
    open_positions: int = 0,
    current_daily_loss_pct: Decimal = Decimal("0"),
    decided_at: datetime | None = None,
) -> RiskDecision:
    """Evaluate a candidate with the minimal M1 risk policy."""

    rejection_reasons: list[str] = []
    notes: list[str] = []

    if not risk_budget.allow_new_positions:
        rejection_reasons.append("risk_budget.allow_new_positions is false")
    if risk_budget.max_open_positions <= 0:
        rejection_reasons.append("risk_budget.max_open_positions is zero")
    elif open_positions >= risk_budget.max_open_positions:
        rejection_reasons.append("max_open_positions reached")
    if risk_budget.max_risk_pct_per_trade <= 0:
        rejection_reasons.append("max_risk_pct_per_trade must be positive")
    if (
        risk_budget.max_daily_loss_pct is not None
        and current_daily_loss_pct >= risk_budget.max_daily_loss_pct
    ):
        rejection_reasons.append("max_daily_loss_pct reached")
    if candidate.risk_per_unit <= 0:
        rejection_reasons.append("candidate stop distance must be positive")

    ts = decided_at or datetime.now(UTC)
    if rejection_reasons:
        return RiskDecision(
            candidate_id=candidate.id,
            status=RiskDecisionStatus.REJECTED,
            decided_at=ts,
            rejection_reasons=rejection_reasons,
            account_risk_pct=risk_budget.max_risk_pct_per_trade,
            notes=notes,
        )

    if account_equity is None or account_equity <= 0:
        return RiskDecision(
            candidate_id=candidate.id,
            status=RiskDecisionStatus.NEEDS_REVIEW,
            decided_at=ts,
            rejection_reasons=["account_equity missing or non-positive"],
            account_risk_pct=risk_budget.max_risk_pct_per_trade,
            notes=notes,
        )

    max_loss = account_equity * risk_budget.max_risk_pct_per_trade / Decimal("100")
    position_size = max_loss / candidate.risk_per_unit
    return RiskDecision(
        candidate_id=candidate.id,
        status=RiskDecisionStatus.APPROVED,
        decided_at=ts,
        account_risk_pct=risk_budget.max_risk_pct_per_trade,
        position_size=position_size,
        max_loss_amount=max_loss,
        notes=notes,
    )


__all__ = ["evaluate_trade_candidate"]
