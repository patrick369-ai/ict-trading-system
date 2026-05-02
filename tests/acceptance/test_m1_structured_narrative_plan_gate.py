"""M1 structured narrative/profile -> TradingPlan replay gate.

Run with:
    pytest tests/acceptance/test_m1_structured_narrative_plan_gate.py
"""

from __future__ import annotations

from decimal import Decimal
from typing import cast
from uuid import uuid4

import pytest

# isort: off
# Keep planning.flow before order/risk modules; package imports currently have a cycle.
from ict_trader.core import SetupModel
from ict_trader.execution_engine import (
    DeterministicPaperSimExecutor,
    ExecutionReportStatus,
)
from ict_trader.market_state import MarketStateSnapshot
from ict_trader.market_structure import Direction, EntityRef
from ict_trader.order_engine.models import OrderIntent, OrderIntentStatus
from ict_trader.planning import (
    DailyProfile,
    MarketRegime,
    OTETradingFlowResult,
    ProfileNarrativeInput,
    RiskBudget,
    SessionPermission,
    SessionState,
    TradingPlanBuildResult,
    TradingPlanBuildStatus,
    UnicornTradingFlowResult,
    WeeklyProfile,
    build_trading_plan_from_profile_inputs,
    run_ote_trading_flow,
    run_unicorn_trading_flow,
)
from ict_trader.risk_engine.models import RiskDecisionStatus
from ict_trader.setup_engine.models import SetupDecisionStatus
from tests.fixtures.m1_ote_replay import m1_ote_bullish_replay_fixture
from tests.fixtures.m1_unicorn_replay import m1_unicorn_bullish_replay_fixture
# isort: on

_UNSET_DOL = object()


def test_unicorn_structured_narrative_plan_reaches_paper_sim_execution() -> None:
    fixture = m1_unicorn_bullish_replay_fixture()
    snapshot = fixture.build_snapshot()
    plan_build = _build_plan(snapshot, SetupModel.UNICORN)
    _require_plan_accepted(snapshot, plan_build, SetupModel.UNICORN)

    flow_result = run_unicorn_trading_flow(
        snapshot,
        plan_build.plan,
        account_equity=Decimal("100000"),
        decided_at=snapshot.as_of,
    )
    order_intent = _require_ready_flow(flow_result, SetupModel.UNICORN)
    risk_decision = flow_result.risk_decision
    if risk_decision is None:
        _fail("risk", "structured Unicorn plan did not produce RiskDecision")

    report = DeterministicPaperSimExecutor().execute(
        order_intent,
        risk_decision,
        candle_series=fixture.candle_series,
        reported_at=snapshot.as_of,
    )
    if report.status != ExecutionReportStatus.FILLED:
        _fail("execution", f"expected filled paper-sim report, got {report.status.value}")


def test_ote_structured_narrative_plan_reaches_paper_sim_execution() -> None:
    fixture = m1_ote_bullish_replay_fixture()
    snapshot = fixture.build_snapshot()
    plan_build = _build_plan(snapshot, SetupModel.OTE)
    _require_plan_accepted(snapshot, plan_build, SetupModel.OTE)

    flow_result = run_ote_trading_flow(
        snapshot,
        plan_build.plan,
        account_equity=Decimal("100000"),
        decided_at=snapshot.as_of,
    )
    order_intent = _require_ready_flow(flow_result, SetupModel.OTE)
    risk_decision = flow_result.risk_decision
    if risk_decision is None:
        _fail("risk", "structured OTE plan did not produce RiskDecision")

    report = DeterministicPaperSimExecutor().execute(
        order_intent,
        risk_decision,
        candle_series=fixture.candle_series,
        reported_at=snapshot.as_of,
    )
    if report.status != ExecutionReportStatus.FILLED:
        _fail("execution", f"expected filled paper-sim report, got {report.status.value}")


def test_structured_narrative_plan_rejections_fail_closed_before_flow() -> None:
    fixture = m1_unicorn_bullish_replay_fixture()
    snapshot = fixture.build_snapshot()
    missing_ref = EntityRef(kind="bsl", id=uuid4(), context="market_structure")

    cases = [
        (
            "missing direction",
            _profile_input(snapshot, directional_bias=None),
            [SetupModel.UNICORN],
            [SetupModel.UNICORN],
            "ProfileNarrativeInput.directional_bias is required",
        ),
        (
            "unresolved DOL",
            _profile_input(snapshot, draw_on_liquidity=missing_ref),
            [SetupModel.UNICORN],
            [SetupModel.UNICORN],
            "draw_on_liquidity EntityRef cannot be resolved",
        ),
        (
            "unsupported setup",
            _profile_input(snapshot),
            [SetupModel.OTE],
            [SetupModel.UNICORN],
            "allowed_setups missing required setup(s): UNICORN",
        ),
        (
            "profile conflict",
            _profile_input(snapshot, daily_profile=DailyProfile.T2_TREND_BEARISH_OHLC),
            [SetupModel.UNICORN],
            [SetupModel.UNICORN],
            "daily_profile conflicts with directional_bias",
        ),
    ]

    for name, profile_input, allowed_setups, required_setups, expected_reason in cases:
        plan_build = build_trading_plan_from_profile_inputs(
            snapshot=snapshot,
            profile_input=profile_input,
            risk_budget=_risk_budget(),
            allowed_setups=allowed_setups,
            required_setups=required_setups,
            current_session="NY",
            allowed_sessions=["NY"],
        )
        if plan_build.status != TradingPlanBuildStatus.REJECTED:
            _fail("plan", f"{name} should reject, got {plan_build.status}")
        if plan_build.plan is not None:
            _fail("plan", f"{name} produced executable TradingPlan")
        if not any(expected_reason in reason for reason in plan_build.rejection_reasons):
            _fail("plan", f"{name} missing rejection reason: {plan_build.rejection_reasons}")

        flow_result = run_unicorn_trading_flow(snapshot, plan_build.plan, decided_at=snapshot.as_of)
        if flow_result.setup_decision is not None:
            _fail("plan", f"{name} reached SetupDecision after rejected plan build")
        if flow_result.trade_candidate is not None:
            _fail("plan", f"{name} reached TradeCandidate after rejected plan build")
        if flow_result.risk_decision is not None:
            _fail("plan", f"{name} reached RiskDecision after rejected plan build")
        if flow_result.order_intent is not None:
            _fail("plan", f"{name} reached OrderIntent after rejected plan build")


def _build_plan(
    snapshot: MarketStateSnapshot,
    setup_model: SetupModel,
) -> TradingPlanBuildResult:
    return build_trading_plan_from_profile_inputs(
        snapshot=snapshot,
        profile_input=_profile_input(snapshot),
        risk_budget=_risk_budget(),
        allowed_setups=[setup_model],
        required_setups=[setup_model],
        current_session="NY",
        allowed_sessions=["NY"],
    )


def _profile_input(
    snapshot: MarketStateSnapshot,
    *,
    directional_bias: Direction | None = Direction.BULLISH,
    draw_on_liquidity: EntityRef | Decimal | None | object = _UNSET_DOL,
    daily_profile: DailyProfile = DailyProfile.T1_TREND_BULLISH_OLHC,
) -> ProfileNarrativeInput:
    dol: EntityRef | Decimal | None
    if draw_on_liquidity is _UNSET_DOL:
        dol = snapshot.liquidity_map.nearest_bsl
    else:
        dol = cast(EntityRef | Decimal | None, draw_on_liquidity)
    if dol is None:
        _fail("snapshot", "fixture missing nearest_bsl for narrative DOL")
    return ProfileNarrativeInput(
        generated_at=snapshot.as_of,
        directional_bias=directional_bias,
        draw_on_liquidity=dol,
        confidence=0.8,
        weekly_profile=WeeklyProfile.I_CLASSIC_TUESDAY_LOW,
        daily_profile=daily_profile,
        session_state=SessionState(
            session="NY",
            permission=SessionPermission.ALLOWED,
            direction=Direction.BULLISH,
        ),
        market_regime=MarketRegime.TRENDING,
        reasoning="deterministic structured replay input",
    )


def _risk_budget() -> RiskBudget:
    return RiskBudget(
        max_risk_pct_per_trade=Decimal("1"),
        max_daily_loss_pct=Decimal("3"),
        max_open_positions=1,
        allow_new_positions=True,
    )


def _require_plan_accepted(
    snapshot: MarketStateSnapshot,
    result: TradingPlanBuildResult,
    setup_model: SetupModel,
) -> None:
    if result.status != TradingPlanBuildStatus.ACCEPTED:
        _fail("plan", f"plan build rejected: {result.rejection_reasons}")
    if result.narrative is None:
        _fail("plan", "accepted plan build missing MarketNarrative")
    if result.plan is None:
        _fail("plan", "accepted plan build missing TradingPlan")
    if result.narrative.snapshot_id != snapshot.id:
        _fail("plan", "MarketNarrative.snapshot_id does not match snapshot")
    if result.plan.narrative_id != result.narrative.id:
        _fail("plan", "TradingPlan.narrative_id does not trace to MarketNarrative")
    if result.plan.symbol != snapshot.symbol:
        _fail("plan", "TradingPlan.symbol does not match MarketStateSnapshot.symbol")
    if setup_model not in result.plan.allowed_setups:
        _fail("plan", f"TradingPlan.allowed_setups missing {setup_model.value}")
    if result.plan.draw_on_liquidity is None:
        _fail("plan", "TradingPlan.draw_on_liquidity is required")
    if isinstance(result.plan.draw_on_liquidity, EntityRef) and snapshot.resolve_ref(
        result.plan.draw_on_liquidity
    ) is None:
        _fail("plan", "TradingPlan.draw_on_liquidity does not resolve in snapshot")


def _require_ready_flow(
    flow_result: UnicornTradingFlowResult | OTETradingFlowResult,
    setup_model: SetupModel,
) -> OrderIntent:
    setup_decision = flow_result.setup_decision
    if setup_decision is None:
        _fail("setup", "structured plan flow did not produce SetupDecision")
    if setup_decision.setup_model != setup_model:
        _fail("setup", f"expected {setup_model.value}, got {setup_decision.setup_model.value}")
    if setup_decision.status != SetupDecisionStatus.CONFIRMED:
        _fail("setup", f"expected confirmed setup, got {setup_decision.status.value}")

    trade_candidate = flow_result.trade_candidate
    if trade_candidate is None:
        _fail("setup", "confirmed setup did not produce TradeCandidate")

    risk_decision = flow_result.risk_decision
    if risk_decision is None:
        _fail("risk", "flow did not produce RiskDecision")
    if risk_decision.status != RiskDecisionStatus.APPROVED:
        _fail("risk", f"expected approved risk, got {risk_decision.status.value}")

    order_intent = flow_result.order_intent
    if order_intent is None:
        _fail("order", "approved risk did not produce OrderIntent")
    if order_intent.status != OrderIntentStatus.READY:
        _fail("order", f"expected ready OrderIntent, got {order_intent.status.value}")
    return order_intent


def _fail(stage: str, message: str) -> None:
    pytest.fail(f"[{stage}] {message}")
