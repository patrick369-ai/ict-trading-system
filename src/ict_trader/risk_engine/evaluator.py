"""Deterministic M1 risk evaluator.

Sizing algorithm — see contracts.md §6.3.1 for the spec.

position_size = floor(max_loss_amount / (risk_per_unit * point_value))

`risk_per_unit` is price-point distance from `TradeCandidate`. Multiplying it by
`point_value` (account currency per point per contract) yields the dollar amount
at risk per 1 contract. Dividing the dollar `max_loss_amount` by that and flooring
yields integer contracts.

`point_value` default is MNQ micro futures ($2/point/contract) — the standard
paper / small-live ICT instrument. Big-NQ traders pass `point_value=Decimal("20")`.
Multi-symbol registry is `CCR-0004` scope; until accepted, callers must pass
`point_value` explicitly for non-MNQ instruments.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import ROUND_FLOOR, Decimal

from ..entry_engine.models import TradeCandidate
from ..planning.models import RiskBudget
from .models import RiskDecision, RiskDecisionStatus

# MNQ micro futures default: $2 per point per contract. CCR-0004 will replace
# this with InstrumentMetadata.point_value lookup for multi-symbol routing.
_DEFAULT_POINT_VALUE_MNQ = Decimal("2")


def evaluate_trade_candidate(
    candidate: TradeCandidate,
    risk_budget: RiskBudget,
    *,
    account_equity: Decimal | None = Decimal("100000"),
    point_value: Decimal | None = None,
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

    effective_point_value = point_value if point_value is not None else _DEFAULT_POINT_VALUE_MNQ
    if effective_point_value <= 0:
        return RiskDecision(
            candidate_id=candidate.id,
            status=RiskDecisionStatus.NEEDS_REVIEW,
            decided_at=ts,
            rejection_reasons=["point_value must be positive"],
            account_risk_pct=risk_budget.max_risk_pct_per_trade,
            notes=notes,
        )
    if point_value is None:
        notes.append(
            f"point_value defaulted to MNQ {_DEFAULT_POINT_VALUE_MNQ}; "
            "pass explicit value for non-MNQ instruments (CCR-0004 pending)"
        )

    max_loss = account_equity * risk_budget.max_risk_pct_per_trade / Decimal("100")
    sl_dollar_per_contract = candidate.risk_per_unit * effective_point_value
    raw_size = max_loss / sl_dollar_per_contract
    position_size = raw_size.quantize(Decimal("1"), rounding=ROUND_FLOOR)

    if position_size <= 0:
        return RiskDecision(
            candidate_id=candidate.id,
            status=RiskDecisionStatus.REJECTED,
            decided_at=ts,
            rejection_reasons=[
                "position_size floored to 0 — risk budget too small for this SL distance",
            ],
            account_risk_pct=risk_budget.max_risk_pct_per_trade,
            notes=notes,
        )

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
