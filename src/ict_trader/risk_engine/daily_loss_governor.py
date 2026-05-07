"""Daily loss governor — soft size scaler (R1, INN-173).

Patrick 弹性原则: realized intra-day loss past the soft threshold reduces
new-position size; it never rejects. The strict reject-on-3% path lives in
the v0 ``evaluator.py`` and is out of scope here.

Inputs are sign-normalized: the caller passes |daily_loss_pct_realized| as
``loss_pct_abs`` (a non-negative Decimal). Direction is the caller's job —
mixing signed pct here would confuse the comparison ``>= soft_threshold``.

Returns a ``GovernorScaleDecision`` so the calling SizingEngine can both
apply the multiplier and write a transparent note describing why scale is
< 1 (Decision #21 transparency: every shrink must be explainable).
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from .r1_config import DailyLossGovernorConfig


class GovernorState(StrEnum):
    OK = "ok"
    SOFT_THROTTLED = "soft_throttled"


@dataclass(frozen=True, slots=True)
class GovernorScaleDecision:
    state: GovernorState
    scale: Decimal
    threshold_pct: Decimal
    loss_pct_abs: Decimal

    @property
    def note(self) -> str:
        if self.state == GovernorState.OK:
            return (
                f"daily_loss_governor=ok loss_pct_abs={self.loss_pct_abs}"
                f" threshold_pct={self.threshold_pct} scale=1"
            )
        return (
            f"daily_loss_governor=soft_throttled loss_pct_abs={self.loss_pct_abs}"
            f" threshold_pct={self.threshold_pct} scale={self.scale}"
        )


def compute_governor_scale(
    loss_pct_abs: Decimal,
    config: DailyLossGovernorConfig,
) -> GovernorScaleDecision:
    """Compute the soft-cap multiplier for a given absolute realized loss pct.

    ``loss_pct_abs`` must be non-negative; negative input violates the caller
    contract (sign normalization is the caller's responsibility) and is
    rejected with ``ValueError`` rather than silently coerced.
    """
    if loss_pct_abs < Decimal("0"):
        raise ValueError(
            f"loss_pct_abs must be >= 0 (caller normalizes sign); got {loss_pct_abs}"
        )
    if loss_pct_abs >= config.soft_threshold_pct:
        return GovernorScaleDecision(
            state=GovernorState.SOFT_THROTTLED,
            scale=config.soft_size_scale,
            threshold_pct=config.soft_threshold_pct,
            loss_pct_abs=loss_pct_abs,
        )
    return GovernorScaleDecision(
        state=GovernorState.OK,
        scale=Decimal("1"),
        threshold_pct=config.soft_threshold_pct,
        loss_pct_abs=loss_pct_abs,
    )


__all__ = [
    "GovernorScaleDecision",
    "GovernorState",
    "compute_governor_scale",
]
