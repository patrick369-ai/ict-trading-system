"""M1 fake / recorded LLM response -> structured plan boundary gate.

Run with:
    pytest tests/acceptance/test_m1_fake_recorded_llm_narrative_boundary_gate.py
"""

from __future__ import annotations

from decimal import Decimal
from typing import cast
from uuid import uuid4

import pytest

# isort: off
# Keep planning.flow before order/risk modules; package imports currently have a cycle.
from ict_trader.adapters.llm import (
    RECORDED_LLM_NARRATIVE_SCHEMA_VERSION,
    build_trading_plan_from_recorded_llm_response,
)
from ict_trader.core import SetupModel
from ict_trader.execution_engine import (
    DeterministicPaperSimExecutor,
    ExecutionReportStatus,
)
from ict_trader.market_state import MarketStateSnapshot
from ict_trader.market_structure import EntityRef
from ict_trader.order_engine.models import OrderIntent, OrderIntentStatus
from ict_trader.planning import (
    OTETradingFlowResult,
    RiskBudget,
    TradingPlanBuildResult,
    TradingPlanBuildStatus,
    UnicornTradingFlowResult,
    run_ote_trading_flow,
    run_unicorn_trading_flow,
)
from ict_trader.risk_engine.models import RiskDecisionStatus
from ict_trader.setup_engine.models import SetupDecisionStatus
from tests.fixtures.m1_ote_replay import m1_ote_bullish_replay_fixture
from tests.fixtures.m1_unicorn_replay import m1_unicorn_bullish_replay_fixture
# isort: on

_UNSET_DOL = object()


def test_recorded_llm_response_reaches_unicorn_paper_sim_execution() -> None:
    fixture = m1_unicorn_bullish_replay_fixture()
    snapshot = fixture.build_snapshot()

    plan_build = _build_plan_from_recorded_response(
        snapshot,
        setup_model=SetupModel.UNICORN,
        source="recorded",
    )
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
        _fail("risk", "recorded LLM boundary did not produce RiskDecision")

    report = DeterministicPaperSimExecutor().execute(
        order_intent,
        risk_decision,
        candle_series=fixture.candle_series,
        reported_at=snapshot.as_of,
    )
    if report.status != ExecutionReportStatus.FILLED:
        _fail("execution", f"expected filled paper-sim report, got {report.status.value}")


def test_fake_llm_response_reaches_ote_paper_sim_execution() -> None:
    fixture = m1_ote_bullish_replay_fixture()
    snapshot = fixture.build_snapshot()

    plan_build = _build_plan_from_recorded_response(
        snapshot,
        setup_model=SetupModel.OTE,
        source="fake",
    )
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
        _fail("risk", "fake LLM boundary did not produce RiskDecision")

    report = DeterministicPaperSimExecutor().execute(
        order_intent,
        risk_decision,
        candle_series=fixture.candle_series,
        reported_at=snapshot.as_of,
    )
    if report.status != ExecutionReportStatus.FILLED:
        _fail("execution", f"expected filled paper-sim report, got {report.status.value}")


def test_fake_recorded_llm_response_rejections_fail_closed_before_flow() -> None:
    fixture = m1_unicorn_bullish_replay_fixture()
    snapshot = fixture.build_snapshot()
    missing_ref = EntityRef(kind="bsl", id=uuid4(), context="market_structure")

    missing_direction = _profile(snapshot)
    del missing_direction["directional_bias"]

    cases = [
        (
            "missing direction",
            _recorded_response(snapshot, profile=missing_direction),
            "directional_bias is required",
        ),
        (
            "profile unknown",
            _recorded_response(snapshot, weekly_profile="unknown"),
            "weekly_profile cannot be unknown",
        ),
        (
            "direction conflict",
            _recorded_response(snapshot, daily_profile="T2_TREND_BEARISH_OHLC"),
            "daily_profile conflicts with directional_bias",
        ),
        (
            "unparseable DOL",
            _recorded_response(
                snapshot,
                draw_on_liquidity="buy side liquidity above the high",
            ),
            "draw_on_liquidity cannot be parsed",
        ),
        (
            "unresolved DOL",
            _recorded_response(
                snapshot,
                draw_on_liquidity=missing_ref.model_dump(mode="json"),
            ),
            "draw_on_liquidity EntityRef cannot be resolved",
        ),
        (
            "no-trade regime",
            _recorded_response(snapshot, market_regime="no_trade"),
            "MarketNarrative.market_regime is no_trade",
        ),
    ]

    for name, response, expected_reason in cases:
        plan_build = build_trading_plan_from_recorded_llm_response(
            snapshot=snapshot,
            response=response,
            risk_budget=_risk_budget(),
            allowed_setups=[SetupModel.UNICORN],
            required_setups=[SetupModel.UNICORN],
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


def _build_plan_from_recorded_response(
    snapshot: MarketStateSnapshot,
    *,
    setup_model: SetupModel,
    source: str,
) -> TradingPlanBuildResult:
    return build_trading_plan_from_recorded_llm_response(
        snapshot=snapshot,
        response=_recorded_response(snapshot, source=source),
        risk_budget=_risk_budget(),
        allowed_setups=[setup_model],
        required_setups=[setup_model],
        current_session="NY",
        allowed_sessions=["NY"],
    )


def _recorded_response(
    snapshot: MarketStateSnapshot,
    *,
    source: str = "recorded",
    snapshot_id: object | None = None,
    profile: dict[str, object] | None = None,
    **profile_overrides: object,
) -> dict[str, object]:
    return {
        "schema_version": RECORDED_LLM_NARRATIVE_SCHEMA_VERSION,
        "source": source,
        "response_id": f"{source}-m1-narrative-fixture",
        "snapshot_id": snapshot_id or snapshot.id,
        "captured_at": snapshot.as_of.isoformat(),
        "profile": profile if profile is not None else _profile(snapshot, **profile_overrides),
    }


def _profile(
    snapshot: MarketStateSnapshot,
    *,
    draw_on_liquidity: object = _UNSET_DOL,
    **overrides: object,
) -> dict[str, object]:
    dol = (
        snapshot.liquidity_map.nearest_bsl
        if draw_on_liquidity is _UNSET_DOL
        else draw_on_liquidity
    )
    if dol is None:
        _fail("snapshot", "fixture missing nearest_bsl for recorded LLM DOL")
    dol_payload: object
    if isinstance(dol, EntityRef):
        dol_payload = dol.model_dump(mode="json")
    else:
        dol_payload = dol

    profile: dict[str, object] = {
        "generated_at": snapshot.as_of.isoformat(),
        "directional_bias": "bullish",
        "draw_on_liquidity": dol_payload,
        "confidence": 0.8,
        "weekly_profile": "I_CLASSIC_TUESDAY_LOW",
        "daily_profile": "T1_TREND_BULLISH_OLHC",
        "session_state": {
            "session": "NY",
            "permission": "allowed",
            "direction": "bullish",
        },
        "market_regime": "trending",
        "reasoning": "fake / recorded structured LLM response fixture",
    }
    profile.update(overrides)
    return profile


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
        _fail("plan", "accepted recorded LLM plan build missing MarketNarrative")
    if result.plan is None:
        _fail("plan", "accepted recorded LLM plan build missing TradingPlan")
    if result.narrative.snapshot_id != snapshot.id:
        _fail("plan", "MarketNarrative.snapshot_id does not match snapshot")
    if result.plan.narrative_id != result.narrative.id:
        _fail("plan", "TradingPlan.narrative_id does not trace to MarketNarrative")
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
        _fail("setup", "recorded LLM plan flow did not produce SetupDecision")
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
    return cast(OrderIntent, order_intent)


def _fail(stage: str, message: str) -> None:
    pytest.fail(f"[{stage}] {message}")
