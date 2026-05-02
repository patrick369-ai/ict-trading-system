"""M1 replay observability gate.

Run with:
    pytest tests/acceptance/test_m1_replay_observability_gate.py
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal

import pytest

# isort: off
# Keep planning.flow before execution/order/risk modules; package imports currently have a cycle.
from ict_trader.core import SetupModel
from ict_trader.execution_engine import DeterministicPaperSimExecutor, ExecutionReport
from ict_trader.market_state import MarketStateSnapshot
from ict_trader.order_engine.models import OrderIntent, OrderIntentStatus
from ict_trader.planning.flow import (
    OTETradingFlowResult,
    UnicornTradingFlowResult,
    run_ote_trading_flow,
    run_unicorn_trading_flow,
)
from ict_trader.planning.models import TradingPlan
from ict_trader.replay import ReplayAuditSummary, ReplayStageStatus, build_replay_audit_summary
from ict_trader.risk_engine.models import RiskDecision, RiskDecisionStatus
from ict_trader.setup_engine.models import SetupDecision, SetupDecisionStatus
from ict_trader.trade_manager import (
    PositionState,
    TradeReview,
    build_position_state_from_execution_report,
    build_position_state_from_order_intent,
    build_trade_review_skeleton,
    mark_position_closed,
    mark_position_open,
    mark_position_submitted,
)
from tests.fixtures.m1_ote_replay import M1OTEReplayFixture, m1_ote_bullish_replay_fixture
from tests.fixtures.m1_unicorn_replay import (
    M1UnicornReplayFixture,
    m1_unicorn_bullish_replay_fixture,
)
# isort: on

ReplayFixture = M1UnicornReplayFixture | M1OTEReplayFixture
FlowResult = UnicornTradingFlowResult | OTETradingFlowResult
FlowRunner = Callable[[MarketStateSnapshot, TradingPlan], FlowResult]


@dataclass(frozen=True)
class ReplayArtifacts:
    fixture: ReplayFixture
    snapshot: MarketStateSnapshot
    plan: TradingPlan
    result: FlowResult
    position_state: PositionState
    trade_review: TradeReview
    execution_report: ExecutionReport | None = None


@pytest.mark.parametrize(
    ("fixture_factory", "setup_model", "runner"),
    (
        (
            m1_unicorn_bullish_replay_fixture,
            SetupModel.UNICORN,
            run_unicorn_trading_flow,
        ),
        (
            m1_ote_bullish_replay_fixture,
            SetupModel.OTE,
            run_ote_trading_flow,
        ),
    ),
)
def test_lifecycle_replay_gates_expose_stage_audit_summary(
    fixture_factory: Callable[[], ReplayFixture],
    setup_model: SetupModel,
    runner: FlowRunner,
) -> None:
    artifacts = _run_lifecycle_replay(fixture_factory(), setup_model, runner)
    summary = _build_summary(artifacts, setup_model)

    _assert_lifecycle_summary(summary, artifacts, setup_model)
    if summary.stage("execution").status != ReplayStageStatus.NOT_APPLICABLE:
        _fail("execution", "legacy lifecycle replay should mark execution as not_applicable")


@pytest.mark.parametrize(
    ("fixture_factory", "setup_model", "runner"),
    (
        (
            m1_unicorn_bullish_replay_fixture,
            SetupModel.UNICORN,
            run_unicorn_trading_flow,
        ),
        (
            m1_ote_bullish_replay_fixture,
            SetupModel.OTE,
            run_ote_trading_flow,
        ),
    ),
)
def test_paper_sim_replay_gate_exposes_execution_audit_summary(
    fixture_factory: Callable[[], ReplayFixture],
    setup_model: SetupModel,
    runner: FlowRunner,
) -> None:
    artifacts = _run_paper_sim_replay(fixture_factory(), setup_model, runner)
    summary = _build_summary(artifacts, setup_model)

    _assert_lifecycle_summary(summary, artifacts, setup_model)
    execution = summary.stage("execution")
    if execution.status != ReplayStageStatus.PASS:
        _fail("execution", f"paper-sim summary execution stage not pass: {execution.status.value}")
    if artifacts.execution_report is None:
        _fail("execution", "paper-sim replay did not produce ExecutionReport")
    if execution.subject_id != str(artifacts.execution_report.id):
        _fail("execution", "execution summary id does not match ExecutionReport.id")
    if execution.subject_status != artifacts.execution_report.status.value:
        _fail("execution", "execution summary status does not match ExecutionReport.status")
    if execution.trace_ids.get("source") != "paper_sim":
        _fail("execution", "execution summary source must be paper_sim")


def _run_lifecycle_replay(
    fixture: ReplayFixture,
    setup_model: SetupModel,
    runner: FlowRunner,
) -> ReplayArtifacts:
    snapshot = fixture.build_snapshot()
    plan = fixture.build_trading_plan(snapshot)
    result = runner(snapshot, plan)
    setup_decision, risk_decision, order_intent = _require_flow_result(result, setup_model)
    trade_candidate = result.trade_candidate
    if trade_candidate is None:
        _fail("setup", "confirmed setup did not produce TradeCandidate")

    planned = build_position_state_from_order_intent(order_intent, risk_decision)
    submitted = mark_position_submitted(planned)
    opened = mark_position_open(
        submitted,
        order_intent,
        risk_decision,
        opened_at=snapshot.as_of,
    )
    closed = mark_position_closed(
        opened,
        closed_at=snapshot.as_of + timedelta(minutes=5),
        realized_pnl=Decimal("0"),
    )
    review = build_trade_review_skeleton(
        plan,
        setup_decision,
        trade_candidate,
        risk_decision,
        order_intent,
        closed,
        reviewed_at=snapshot.as_of + timedelta(minutes=6),
    )
    return ReplayArtifacts(
        fixture=fixture,
        snapshot=snapshot,
        plan=plan,
        result=result,
        position_state=closed,
        trade_review=review,
    )


def _run_paper_sim_replay(
    fixture: ReplayFixture,
    setup_model: SetupModel,
    runner: FlowRunner,
) -> ReplayArtifacts:
    snapshot = fixture.build_snapshot()
    plan = fixture.build_trading_plan(snapshot)
    result = runner(snapshot, plan)
    setup_decision, risk_decision, order_intent = _require_flow_result(result, setup_model)
    trade_candidate = result.trade_candidate
    if trade_candidate is None:
        _fail("setup", "confirmed setup did not produce TradeCandidate")

    report = DeterministicPaperSimExecutor().execute(
        order_intent,
        risk_decision,
        candle_series=fixture.candle_series,
        reported_at=snapshot.as_of,
    )
    position = build_position_state_from_execution_report(order_intent, risk_decision, report)
    closed = mark_position_closed(
        position,
        closed_at=snapshot.as_of + timedelta(minutes=5),
        realized_pnl=Decimal("0"),
    )
    review = build_trade_review_skeleton(
        plan,
        setup_decision,
        trade_candidate,
        risk_decision,
        order_intent,
        closed,
        reviewed_at=snapshot.as_of + timedelta(minutes=6),
        execution_notes=[f"paper_sim_execution_report:{report.id}"],
    )
    return ReplayArtifacts(
        fixture=fixture,
        snapshot=snapshot,
        plan=plan,
        result=result,
        position_state=closed,
        trade_review=review,
        execution_report=report,
    )


def _require_flow_result(
    result: FlowResult,
    setup_model: SetupModel,
) -> tuple[SetupDecision, RiskDecision, OrderIntent]:
    setup_decision = result.setup_decision
    if setup_decision is None:
        _fail("setup", "flow did not produce SetupDecision")
    if setup_decision.setup_model != setup_model:
        _fail("setup", f"expected {setup_model.value}, got {setup_decision.setup_model.value}")
    if setup_decision.status != SetupDecisionStatus.CONFIRMED:
        _fail("setup", f"expected confirmed setup, got {setup_decision.status.value}")

    risk_decision = result.risk_decision
    if risk_decision is None:
        _fail("risk", "flow did not produce RiskDecision")
    if risk_decision.status != RiskDecisionStatus.APPROVED:
        _fail("risk", f"expected approved risk, got {risk_decision.status.value}")

    order_intent = result.order_intent
    if order_intent is None:
        _fail("order", "flow did not produce OrderIntent")
    if order_intent.status != OrderIntentStatus.READY:
        _fail("order", f"expected ready OrderIntent, got {order_intent.status.value}")

    return setup_decision, risk_decision, order_intent


def _build_summary(artifacts: ReplayArtifacts, setup_model: SetupModel) -> ReplayAuditSummary:
    return build_replay_audit_summary(
        replay_source_id=artifacts.fixture.replay_source_id,
        replay_scenario_id=artifacts.fixture.replay_scenario_id,
        replay_source_path=artifacts.fixture.replay_source_path,
        candle_series_id=artifacts.fixture.candle_series.id,
        setup_model=setup_model,
        snapshot=artifacts.snapshot,
        plan=artifacts.plan,
        setup_decision=artifacts.result.setup_decision,
        trade_candidate=artifacts.result.trade_candidate,
        risk_decision=artifacts.result.risk_decision,
        order_intent=artifacts.result.order_intent,
        execution_report=artifacts.execution_report,
        position_state=artifacts.position_state,
        trade_review=artifacts.trade_review,
    )


def _assert_lifecycle_summary(
    summary: ReplayAuditSummary,
    artifacts: ReplayArtifacts,
    setup_model: SetupModel,
) -> None:
    if summary.setup_model != setup_model.value:
        _fail("setup", f"summary setup_model mismatch: {summary.setup_model}")
    if summary.replay_source_id != artifacts.fixture.replay_source_id:
        _fail("data", "summary replay_source_id does not match fixture")
    if summary.replay_scenario_id != artifacts.fixture.replay_scenario_id:
        _fail("data", "summary replay_scenario_id does not match fixture")
    if summary.stage("data").trace_ids.get("candle_series_id") != str(
        artifacts.fixture.candle_series.id
    ):
        _fail("data", "summary missing candle_series_id trace")

    expected_pass_stages = {
        "data",
        "snapshot",
        "plan",
        "setup",
        "risk",
        "order",
        "position",
        "review",
    }
    for stage in expected_pass_stages:
        status = summary.stage(stage).status
        if status != ReplayStageStatus.PASS:
            _fail(stage, f"summary stage did not pass: {status.value}")

    _assert_stage_subject(summary, "snapshot", artifacts.snapshot.id)
    _assert_stage_subject(summary, "plan", artifacts.plan.id)
    if artifacts.result.setup_decision is None:
        _fail("setup", "flow did not produce SetupDecision")
    _assert_stage_subject(summary, "setup", artifacts.result.setup_decision.id)
    if artifacts.result.trade_candidate is None:
        _fail("setup", "flow did not produce TradeCandidate")
    if summary.stage("setup").trace_ids.get("candidate_id") != str(
        artifacts.result.trade_candidate.id
    ):
        _fail("setup", "summary setup stage missing candidate_id")
    if artifacts.result.risk_decision is None:
        _fail("risk", "flow did not produce RiskDecision")
    _assert_stage_subject(summary, "risk", artifacts.result.risk_decision.id)
    if artifacts.result.order_intent is None:
        _fail("order", "flow did not produce OrderIntent")
    _assert_stage_subject(summary, "order", artifacts.result.order_intent.id)
    _assert_stage_subject(summary, "position", artifacts.position_state.id)
    _assert_stage_subject(summary, "review", artifacts.trade_review.id)


def _assert_stage_subject(summary: ReplayAuditSummary, stage: str, expected: object) -> None:
    subject_id = summary.stage(stage).subject_id
    if subject_id != str(expected):
        _fail(stage, f"summary subject_id mismatch: {subject_id} != {expected}")


def _fail(stage: str, message: str) -> None:
    pytest.fail(f"[{stage}] {message}", pytrace=False)
