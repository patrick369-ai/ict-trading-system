"""Planning contract model tests."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from ict_trader.entry_engine import SetupModel
from ict_trader.market_structure import Direction
from ict_trader.planning import RiskBudget, TradingPlan


def test_trading_plan_rejects_neutral_allowed_direction() -> None:
    with pytest.raises(ValueError, match="neutral"):
        TradingPlan(
            symbol="MNQ",
            trading_date=datetime(2026, 5, 1, tzinfo=UTC).date(),
            allowed_directions=[Direction.NEUTRAL],
            allowed_setups=[SetupModel.UNICORN],
            allowed_sessions=["NY"],
            risk_budget=RiskBudget(
                max_risk_pct_per_trade=Decimal("1"),
                max_daily_loss_pct=Decimal("3"),
                max_open_positions=1,
                allow_new_positions=True,
            ),
            created_at=datetime(2026, 5, 1, 13, 30, tzinfo=UTC),
        )


def test_trading_plan_allows_empty_directions_for_fail_closed_no_trade() -> None:
    plan = TradingPlan(
        symbol="MNQ",
        trading_date=datetime(2026, 5, 1, tzinfo=UTC).date(),
        allowed_directions=[],
        allowed_setups=[SetupModel.UNICORN],
        allowed_sessions=["NY"],
        risk_budget=RiskBudget(
            max_risk_pct_per_trade=Decimal("1"),
            max_daily_loss_pct=Decimal("3"),
            max_open_positions=1,
            allow_new_positions=True,
        ),
        created_at=datetime(2026, 5, 1, 13, 30, tzinfo=UTC),
    )

    assert plan.allowed_directions == []
