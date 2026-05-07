"""Unit tests — multi_setup_budget soft cap (R1, INN-173).

Patrick 弹性原则: projected concurrent risk pct > max_concurrent_risk_pct (8%) -> size *= 0.5.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from ict_trader.risk_engine.multi_setup_budget import (
    MultiSetupBudgetState,
    compute_multi_setup_scale,
)
from ict_trader.risk_engine.r1_config import MultiSetupBudgetConfig

_DEFAULT = MultiSetupBudgetConfig(
    max_concurrent_risk_pct=Decimal("8.0"),
    soft_size_scale=Decimal("0.5"),
)


def test_multi_setup_below_ceiling_returns_one() -> None:
    # current=$5000 (5%), candidate=$1500 (1.5%); projected=6.5% < 8% -> ok
    decision = compute_multi_setup_scale(
        current_concurrent_risk_amount=Decimal("5000"),
        candidate_tentative_max_loss=Decimal("1500"),
        account_equity=Decimal("100000"),
        config=_DEFAULT,
    )
    assert decision.state == MultiSetupBudgetState.OK
    assert decision.scale == Decimal("1")
    assert decision.projected_concurrent_risk_pct == Decimal("6.5")


def test_multi_setup_at_ceiling_does_not_throttle() -> None:
    # projected = exactly 8.0% — not > ceiling, so no throttle (strict >)
    decision = compute_multi_setup_scale(
        current_concurrent_risk_amount=Decimal("6500"),
        candidate_tentative_max_loss=Decimal("1500"),
        account_equity=Decimal("100000"),
        config=_DEFAULT,
    )
    assert decision.state == MultiSetupBudgetState.OK
    assert decision.scale == Decimal("1")
    assert decision.projected_concurrent_risk_pct == Decimal("8.0")


def test_multi_setup_above_ceiling_triggers_soft_throttle() -> None:
    # current=$7000 (7%), candidate=$1500 (1.5%); projected=8.5% > 8% -> 0.5
    decision = compute_multi_setup_scale(
        current_concurrent_risk_amount=Decimal("7000"),
        candidate_tentative_max_loss=Decimal("1500"),
        account_equity=Decimal("100000"),
        config=_DEFAULT,
    )
    assert decision.state == MultiSetupBudgetState.SOFT_THROTTLED
    assert decision.scale == Decimal("0.5")
    assert "soft_throttled" in decision.note


def test_multi_setup_no_open_positions_no_throttle() -> None:
    decision = compute_multi_setup_scale(
        current_concurrent_risk_amount=Decimal("0"),
        candidate_tentative_max_loss=Decimal("1500"),
        account_equity=Decimal("100000"),
        config=_DEFAULT,
    )
    assert decision.state == MultiSetupBudgetState.OK
    assert decision.scale == Decimal("1")
    assert decision.projected_concurrent_risk_pct == Decimal("1.5")


def test_multi_setup_negative_current_amount_raises() -> None:
    with pytest.raises(ValueError, match="current_concurrent_risk_amount"):
        compute_multi_setup_scale(
            current_concurrent_risk_amount=Decimal("-1"),
            candidate_tentative_max_loss=Decimal("100"),
            account_equity=Decimal("100000"),
            config=_DEFAULT,
        )


def test_multi_setup_zero_account_equity_raises() -> None:
    with pytest.raises(ValueError, match="account_equity must be > 0"):
        compute_multi_setup_scale(
            current_concurrent_risk_amount=Decimal("0"),
            candidate_tentative_max_loss=Decimal("100"),
            account_equity=Decimal("0"),
            config=_DEFAULT,
        )
