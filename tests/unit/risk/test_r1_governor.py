"""Unit tests — daily_loss_governor soft cap (R1, INN-173).

Patrick 弹性原则 lock 2026-05-07: realized loss pct >= soft_threshold (5%) -> size *= 0.5.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from ict_trader.risk_engine.daily_loss_governor import (
    GovernorState,
    compute_governor_scale,
)
from ict_trader.risk_engine.r1_config import DailyLossGovernorConfig

_DEFAULT = DailyLossGovernorConfig(
    soft_threshold_pct=Decimal("5.0"),
    soft_size_scale=Decimal("0.5"),
)


def test_governor_below_threshold_returns_scale_one() -> None:
    decision = compute_governor_scale(Decimal("4.99"), _DEFAULT)
    assert decision.state == GovernorState.OK
    assert decision.scale == Decimal("1")
    assert decision.threshold_pct == Decimal("5.0")
    assert "scale=1" in decision.note


def test_governor_at_threshold_triggers_soft_throttle() -> None:
    decision = compute_governor_scale(Decimal("5.0"), _DEFAULT)
    assert decision.state == GovernorState.SOFT_THROTTLED
    assert decision.scale == Decimal("0.5")
    assert "soft_throttled" in decision.note


def test_governor_above_threshold_triggers_soft_throttle() -> None:
    decision = compute_governor_scale(Decimal("12.5"), _DEFAULT)
    assert decision.state == GovernorState.SOFT_THROTTLED
    assert decision.scale == Decimal("0.5")
    assert decision.loss_pct_abs == Decimal("12.5")


def test_governor_zero_loss_returns_scale_one() -> None:
    decision = compute_governor_scale(Decimal("0"), _DEFAULT)
    assert decision.state == GovernorState.OK
    assert decision.scale == Decimal("1")


def test_governor_negative_loss_pct_raises() -> None:
    with pytest.raises(ValueError, match="must be >= 0"):
        compute_governor_scale(Decimal("-1.0"), _DEFAULT)


def test_governor_custom_threshold_and_scale() -> None:
    custom = DailyLossGovernorConfig(
        soft_threshold_pct=Decimal("2.0"),
        soft_size_scale=Decimal("0.25"),
    )
    decision = compute_governor_scale(Decimal("2.5"), custom)
    assert decision.state == GovernorState.SOFT_THROTTLED
    assert decision.scale == Decimal("0.25")
    assert decision.threshold_pct == Decimal("2.0")
