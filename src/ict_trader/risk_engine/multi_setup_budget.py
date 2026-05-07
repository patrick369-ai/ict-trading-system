"""Multi-setup concurrent risk-budget — soft size scaler (R1, INN-173).

Patrick 弹性原则: when the *projected* concurrent risk exposure (already-open
exposure + this candidate's tentative max-loss) exceeds
``max_concurrent_risk_pct`` of account equity, this layer shrinks the new
candidate's size by ``soft_size_scale`` rather than rejecting.

The orchestrator computes the candidate's tentative max-loss at the *base*
risk pct (``per_trade_risk_pct``) before invoking this scaler — that is what
``candidate_tentative_max_loss`` represents. The function does not round /
floor / size to contracts; it returns only the multiplicative scale.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from .r1_config import MultiSetupBudgetConfig


class MultiSetupBudgetState(StrEnum):
    OK = "ok"
    SOFT_THROTTLED = "soft_throttled"


@dataclass(frozen=True, slots=True)
class MultiSetupBudgetDecision:
    state: MultiSetupBudgetState
    scale: Decimal
    projected_concurrent_risk_pct: Decimal
    max_concurrent_risk_pct: Decimal

    @property
    def note(self) -> str:
        if self.state == MultiSetupBudgetState.OK:
            return (
                f"multi_setup_budget=ok projected_pct={self.projected_concurrent_risk_pct}"
                f" ceiling_pct={self.max_concurrent_risk_pct} scale=1"
            )
        return (
            f"multi_setup_budget=soft_throttled projected_pct={self.projected_concurrent_risk_pct}"
            f" ceiling_pct={self.max_concurrent_risk_pct} scale={self.scale}"
        )


def compute_multi_setup_scale(
    *,
    current_concurrent_risk_amount: Decimal,
    candidate_tentative_max_loss: Decimal,
    account_equity: Decimal,
    config: MultiSetupBudgetConfig,
) -> MultiSetupBudgetDecision:
    """Soft-throttle when projected concurrent risk pct exceeds the ceiling.

    Inputs are dollar amounts (or whatever account-currency units the caller
    uses consistently across equity / max-loss). All three numeric inputs
    must be non-negative; ``account_equity`` must additionally be > 0 to
    avoid division-by-zero — the SizingEngine validates equity earlier, but
    we re-check here so the function is safe to call directly.
    """
    if current_concurrent_risk_amount < Decimal("0"):
        raise ValueError(
            f"current_concurrent_risk_amount must be >= 0;"
            f" got {current_concurrent_risk_amount}"
        )
    if candidate_tentative_max_loss < Decimal("0"):
        raise ValueError(
            f"candidate_tentative_max_loss must be >= 0;"
            f" got {candidate_tentative_max_loss}"
        )
    if account_equity <= Decimal("0"):
        raise ValueError(f"account_equity must be > 0; got {account_equity}")

    projected_amount = current_concurrent_risk_amount + candidate_tentative_max_loss
    projected_pct = projected_amount / account_equity * Decimal("100")

    if projected_pct > config.max_concurrent_risk_pct:
        return MultiSetupBudgetDecision(
            state=MultiSetupBudgetState.SOFT_THROTTLED,
            scale=config.soft_size_scale,
            projected_concurrent_risk_pct=projected_pct,
            max_concurrent_risk_pct=config.max_concurrent_risk_pct,
        )
    return MultiSetupBudgetDecision(
        state=MultiSetupBudgetState.OK,
        scale=Decimal("1"),
        projected_concurrent_risk_pct=projected_pct,
        max_concurrent_risk_pct=config.max_concurrent_risk_pct,
    )


__all__ = [
    "MultiSetupBudgetDecision",
    "MultiSetupBudgetState",
    "compute_multi_setup_scale",
]
