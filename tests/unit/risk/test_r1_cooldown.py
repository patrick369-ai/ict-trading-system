"""Unit tests — cooldown soft cap (R1, INN-173).

Patrick 弹性原则: consecutive_loss_streak >= 5 -> size *= 0.7.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from ict_trader.risk_engine.cooldown import CooldownState, compute_cooldown_scale
from ict_trader.risk_engine.r1_config import CooldownConfig

_DEFAULT = CooldownConfig(streak_threshold=5, soft_size_scale=Decimal("0.7"))


def test_cooldown_below_threshold_returns_one() -> None:
    decision = compute_cooldown_scale(4, _DEFAULT)
    assert decision.state == CooldownState.OK
    assert decision.scale == Decimal("1")
    assert "scale=1" in decision.note


def test_cooldown_at_threshold_triggers_soft_throttle() -> None:
    decision = compute_cooldown_scale(5, _DEFAULT)
    assert decision.state == CooldownState.SOFT_THROTTLED
    assert decision.scale == Decimal("0.7")
    assert "soft_throttled" in decision.note


def test_cooldown_above_threshold_triggers_soft_throttle() -> None:
    decision = compute_cooldown_scale(8, _DEFAULT)
    assert decision.state == CooldownState.SOFT_THROTTLED
    assert decision.scale == Decimal("0.7")
    assert decision.streak == 8


def test_cooldown_zero_streak_returns_one() -> None:
    decision = compute_cooldown_scale(0, _DEFAULT)
    assert decision.state == CooldownState.OK
    assert decision.scale == Decimal("1")


def test_cooldown_negative_streak_raises() -> None:
    with pytest.raises(ValueError, match="streak must be >= 0"):
        compute_cooldown_scale(-1, _DEFAULT)


def test_cooldown_custom_threshold_and_scale() -> None:
    custom = CooldownConfig(streak_threshold=3, soft_size_scale=Decimal("0.5"))
    decision = compute_cooldown_scale(3, custom)
    assert decision.state == CooldownState.SOFT_THROTTLED
    assert decision.scale == Decimal("0.5")
    assert decision.streak_threshold == 3
