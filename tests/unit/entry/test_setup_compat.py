"""Legacy ``Setup`` compatibility boundary tests."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import pytest

from ict_trader.data_pipeline.models import Timeframe
from ict_trader.entry_engine import Setup, SetupModel, SetupQualityFlags
from ict_trader.entry_engine.candidates import project_setup_to_trade_candidate
from ict_trader.market_structure import Direction, EntityRef
from ict_trader.pda_engine.models import FVGDirection
from ict_trader.planning import RiskBudget, TradingPlan
from ict_trader.setup_engine import SetupDecision, SetupDecisionStatus


def test_legacy_setup_can_only_project_to_candidate_with_plan_and_decision() -> None:
    setup = _setup()
    plan = _plan(setup)
    decision = _decision(setup, plan, status=SetupDecisionStatus.CONFIRMED)

    candidate = project_setup_to_trade_candidate(setup, plan, decision)

    assert candidate.setup_decision_id == decision.id
    assert candidate.plan_id == plan.id
    assert candidate.symbol == setup.symbol
    assert candidate.direction == Direction.BULLISH
    assert candidate.entry_price == setup.entry_price
    assert candidate.stop_price == setup.sl_price
    assert candidate.target_prices == [setup.tp1_price, setup.tp2_price]
    assert candidate.evidence == decision.evidence


def test_legacy_setup_projection_rejects_unconfirmed_decision() -> None:
    setup = _setup()
    plan = _plan(setup)
    decision = _decision(setup, plan, status=SetupDecisionStatus.NOT_APPLICABLE)

    with pytest.raises(ValueError, match="confirmed SetupDecision"):
        project_setup_to_trade_candidate(setup, plan, decision)


def test_legacy_setup_projection_rejects_plan_direction_mismatch() -> None:
    setup = _setup()
    plan = _plan(setup, allowed_directions=[Direction.BEARISH])
    decision = _decision(setup, plan, status=SetupDecisionStatus.CONFIRMED)

    with pytest.raises(ValueError, match="allowed by TradingPlan"):
        project_setup_to_trade_candidate(setup, plan, decision)


def _setup() -> Setup:
    return Setup(
        model_name=SetupModel.UNICORN,
        symbol="MNQ",
        timeframe=Timeframe.M1,
        direction=FVGDirection.BULLISH,
        formation_ts=_ts(),
        entry_price=Decimal("18407.50"),
        sl_price=Decimal("18398.50"),
        tp1_price=Decimal("18428.00"),
        tp2_price=Decimal("18434.50"),
        supporting_atom_refs={"breaker": uuid4(), "fvg": uuid4()},
        quality_flags=SetupQualityFlags(bias_aligned=True),
        explain=["legacy detector compatibility fixture"],
    )


def _plan(
    setup: Setup,
    *,
    allowed_directions: list[Direction] | None = None,
) -> TradingPlan:
    return TradingPlan(
        symbol=setup.symbol,
        trading_date=setup.formation_ts.date(),
        allowed_directions=(
            [Direction.BULLISH] if allowed_directions is None else allowed_directions
        ),
        allowed_setups=[setup.model_name],
        allowed_sessions=["NY"],
        risk_budget=RiskBudget(
            max_risk_pct_per_trade=Decimal("1"),
            max_daily_loss_pct=Decimal("3"),
            max_open_positions=1,
            allow_new_positions=True,
        ),
        created_at=setup.formation_ts,
    )


def _decision(
    setup: Setup,
    plan: TradingPlan,
    *,
    status: SetupDecisionStatus,
) -> SetupDecision:
    return SetupDecision(
        snapshot_id=uuid4(),
        plan_id=plan.id,
        setup_model=setup.model_name,
        status=status,
        direction=setup.direction,
        decided_at=setup.formation_ts,
        evidence=(
            [EntityRef(kind="setup_decision", id=uuid4(), context="trading_flow")]
            if status == SetupDecisionStatus.CONFIRMED
            else []
        ),
        missing_requirements=(
            [] if status == SetupDecisionStatus.CONFIRMED else ["compat fixture no-trade"]
        ),
        explain=["compatibility boundary fixture"],
    )


def _ts() -> datetime:
    return datetime(2026, 5, 1, 13, 39, tzinfo=UTC)
