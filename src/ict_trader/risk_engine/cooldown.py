"""Consecutive-loss cooldown — soft size scaler (R1, INN-173).

Patrick 弹性原则: when ``consecutive_loss_streak >= streak_threshold`` (5 by
default in INN-173), shrink dynamic size by the soft-scale (0.7 default)
rather than rejecting outright. The hard time-window cooldown that gates
candidates entirely is a v0/legacy construct; in R1 we only shrink size.

Returns ``CooldownScaleDecision`` so the SizingEngine can both apply the
multiplier and emit a transparent note explaining the shrink.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from .r1_config import CooldownConfig


class CooldownState(StrEnum):
    OK = "ok"
    SOFT_THROTTLED = "soft_throttled"


@dataclass(frozen=True, slots=True)
class CooldownScaleDecision:
    state: CooldownState
    scale: Decimal
    streak: int
    streak_threshold: int

    @property
    def note(self) -> str:
        if self.state == CooldownState.OK:
            return (
                f"cooldown=ok streak={self.streak}"
                f" threshold={self.streak_threshold} scale=1"
            )
        return (
            f"cooldown=soft_throttled streak={self.streak}"
            f" threshold={self.streak_threshold} scale={self.scale}"
        )


def compute_cooldown_scale(
    streak: int,
    config: CooldownConfig,
) -> CooldownScaleDecision:
    """Compute the streak-based soft-cap multiplier.

    ``streak`` is the count of consecutive realized losses (uninterrupted by a
    win) at evaluation time; it must be non-negative. Negative input violates
    the caller contract and raises ``ValueError`` rather than coercing to 0.
    """
    if streak < 0:
        raise ValueError(f"streak must be >= 0; got {streak}")
    if streak >= config.streak_threshold:
        return CooldownScaleDecision(
            state=CooldownState.SOFT_THROTTLED,
            scale=config.soft_size_scale,
            streak=streak,
            streak_threshold=config.streak_threshold,
        )
    return CooldownScaleDecision(
        state=CooldownState.OK,
        scale=Decimal("1"),
        streak=streak,
        streak_threshold=config.streak_threshold,
    )


__all__ = [
    "CooldownScaleDecision",
    "CooldownState",
    "compute_cooldown_scale",
]
