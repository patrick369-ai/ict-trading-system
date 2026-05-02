"""M1 paper-sim execution gate.

Run with:
    pytest tests/acceptance/test_m1_paper_sim_execution_gate.py
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import timedelta
from decimal import Decimal

import pytest

# isort: off
# Keep planning.flow before execution/order/risk modules; package imports currently have a cycle.
from ict_trader.core import SetupModel
from ict_trader.entry_engine import TradeCandidate
from ict_trader.execution_engine import (
    DeterministicPaperSimExecutor,
    ExecutionReport,
    ExecutionReportStatus,
    ExecutionSource,
)
from ict_trader.market_state import MarketStateSnapshot, iter_snapshot_visible_refs
from ict_trader.market_structure import Direction, EntityRef
from ict_trader.order_engine.models import OrderIntent, OrderIntentStatus
from ict_trader.planning.flow import (
    OTETradingFlowResult,
    UnicornTradingFlowResult,
    run_ote_trading_flow,
    run_unicorn_trading_flow,
)
from ict_trader.planning.models import TradingPlan
from ict_trader.risk_engine.models import RiskDecision, RiskDecisionStatus
from ict_trader.setup_engine.models import SetupDecision, SetupDecisionStatus
from ict_trader.trade_manager import (
    PositionState,
    PositionStatus,
    TradeReview,
    build_position_state_from_execution_report,
    build_trade_review_skeleton,
    mark_position_closed,
)
from tests.fixtures.m1_ote_replay import M1OTEReplayFixture, m1_ote_bullish_replay_fixture
from tests.fixtures.m1_unicorn_replay import (
    M1UnicornReplayFixture,
    m1_unicorn_bullish_replay_fixture,
)
# isort: on


def test_unicorn_paper_sim_execution_reaches_trade_review() -> None:
    fixture = m1_unicorn_bullish_replay_fixture()
    snapshot = fixture.build_snapshot()
    plan = fixture.build_trading_plan(snapshot)

    _assert_data_ready(fixture)
    _assert_snapshot_ready(snapshot)
    _assert_plan_ready(snapshot, plan, SetupModel.UNICORN)

    result = run_unicorn_trading_flow(
        snapshot,
        plan,
        account_equity=Decimal("100000"),
        decided_at=snapshot.as_of,
    )

    _assert_paper_sim_result(snapshot, plan, result, fixture, SetupModel.UNICORN)


def test_ote_paper_sim_execution_reaches_trade_review() -> None:
    fixture = m1_ote_bullish_replay_fixture()
    snapshot = fixture.build_snapshot()
    plan = fixture.build_trading_plan(snapshot)

    _assert_data_ready(fixture)
    _assert_snapshot_ready(snapshot)
    _assert_plan_ready(snapshot, plan, SetupModel.OTE)

    result = run_ote_trading_flow(
        snapshot,
        plan,
        account_equity=Decimal("100000"),
        decided_at=snapshot.as_of,
    )

    _assert_paper_sim_result(snapshot, plan, result, fixture, SetupModel.OTE)


def test_paper_sim_rejects_risk_rejected_order_before_position_open() -> None:
    fixture = m1_unicorn_bullish_replay_fixture()
    snapshot = fixture.build_snapshot()
    plan = fixture.build_trading_plan(snapshot, allow_new_positions=False)

    _assert_data_ready(fixture)
    _assert_snapshot_ready(snapshot)
    _assert_plan_ready(snapshot, plan, SetupModel.UNICORN)

    result = run_unicorn_trading_flow(
        snapshot,
        plan,
        account_equity=Decimal("100000"),
        decided_at=snapshot.as_of,
    )
    setup_decision = _require_setup_confirmed(result.setup_decision, SetupModel.UNICORN)
    trade_candidate = _require_trade_candidate(result.trade_candidate, setup_decision, plan)

    risk_decision = result.risk_decision
    if risk_decision is None:
        _fail("risk", "risk-reject paper-sim replay did not produce RiskDecision")
    if risk_decision.status != RiskDecisionStatus.REJECTED:
        _fail("risk", f"expected rejected risk, got {risk_decision.status.value}")
    if risk_decision.candidate_id != trade_candidate.id:
        _fail("risk", "RiskDecision.candidate_id does not match TradeCandidate.id")

    order_intent = result.order_intent
    if order_intent is None:
        _fail("order", "risk-reject paper-sim replay did not produce OrderIntent")
    if order_intent.status != OrderIntentStatus.REJECTED:
        _fail("order", f"expected rejected OrderIntent, got {order_intent.status.value}")

    report = DeterministicPaperSimExecutor().execute(
        order_intent,
        risk_decision,
        candle_series=fixture.candle_series,
        reported_at=snapshot.as_of,
    )
    _require_rejected_execution_report(report, order_intent)

    position = build_position_state_from_execution_report(order_intent, risk_decision, report)
    if position.status != PositionStatus.INVALIDATED:
        _fail("position", f"expected invalidated position, got {position.status.value}")
    if position.opened_at is not None:
        _fail("position", f"rejected paper-sim position must not open: {position.opened_at}")
    if report.ref not in position.lifecycle_events:
        _fail("position", "invalidated position missing execution_report lifecycle ref")


def _assert_paper_sim_result(
    snapshot: MarketStateSnapshot,
    plan: TradingPlan,
    result: UnicornTradingFlowResult | OTETradingFlowResult,
    fixture: M1UnicornReplayFixture | M1OTEReplayFixture,
    setup_model: SetupModel,
) -> None:
    setup_decision = _require_setup_confirmed(result.setup_decision, setup_model)
    _assert_refs_resolve("setup", snapshot, setup_decision.evidence)

    trade_candidate = _require_trade_candidate(result.trade_candidate, setup_decision, plan)
    _assert_refs_resolve("setup", snapshot, trade_candidate.evidence)

    risk_decision = _require_risk_approved(result.risk_decision, trade_candidate)
    order_intent = _require_ready_order(result.order_intent, trade_candidate, risk_decision)

    report = DeterministicPaperSimExecutor().execute(
        order_intent,
        risk_decision,
        candle_series=fixture.candle_series,
        reported_at=snapshot.as_of,
    )
    _require_filled_execution_report(report, order_intent, fixture)

    opened = build_position_state_from_execution_report(
        order_intent,
        risk_decision,
        report,
    )
    _require_open_position_from_execution(opened, report, order_intent)

    closed = mark_position_closed(
        opened,
        closed_at=snapshot.as_of + timedelta(minutes=5),
        realized_pnl=Decimal("0"),
    )
    _require_closed_position_keeps_execution_ref(closed, opened, report)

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
    _require_trade_review(
        review,
        plan,
        setup_decision,
        trade_candidate,
        risk_decision,
        order_intent,
        closed,
        report,
    )


def _assert_data_ready(fixture: M1UnicornReplayFixture | M1OTEReplayFixture) -> None:
    if not fixture.replay_source_path.is_file():
        _fail("data", f"replay source file does not exist: {fixture.replay_source_path}")
    if fixture.candle_series.symbol != fixture.symbol:
        _fail("data", "CandleSeries.symbol does not match fixture symbol")
    if fixture.recent_candles != fixture.candle_series.as_recent_candles():
        _fail("data", "recent_candles must be hydrated from CandleSeries")
    if fixture.detector_events[0].raw_ref != fixture.candle_series_ref:
        _fail("data", "MarketStructureEvent.raw_ref must trace to replay CandleSeries")


def _assert_snapshot_ready(snapshot: MarketStateSnapshot) -> None:
    if snapshot.build_warnings:
        _fail("snapshot", f"snapshot build_warnings must be empty: {snapshot.build_warnings}")
    unresolved = [
        f"{path} -> {ref.context}:{ref.kind}:{ref.id}"
        for path, ref in iter_snapshot_visible_refs(snapshot)
        if snapshot.resolve_ref(ref) is None
    ]
    if unresolved:
        _fail("snapshot", f"snapshot-visible refs do not resolve: {unresolved}")
    if snapshot.structure_map.current_direction != Direction.BULLISH:
        _fail(
            "snapshot",
            f"expected bullish snapshot direction, got {snapshot.structure_map.current_direction}",
        )


def _assert_plan_ready(
    snapshot: MarketStateSnapshot,
    plan: TradingPlan,
    setup_model: SetupModel,
) -> None:
    if plan.symbol != snapshot.symbol:
        _fail("plan", "TradingPlan.symbol does not match MarketStateSnapshot.symbol")
    if setup_model not in plan.allowed_setups:
        _fail("plan", f"TradingPlan.allowed_setups must include {setup_model.value}")
    if snapshot.structure_map.current_direction not in plan.allowed_directions:
        _fail("plan", "TradingPlan.allowed_directions does not allow snapshot direction")
    if (
        isinstance(plan.draw_on_liquidity, EntityRef)
        and snapshot.resolve_ref(plan.draw_on_liquidity) is None
    ):
        _fail("plan", "TradingPlan.draw_on_liquidity does not resolve in snapshot")


def _require_setup_confirmed(
    decision: SetupDecision | None,
    setup_model: SetupModel,
) -> SetupDecision:
    if decision is None:
        _fail("setup", "flow did not produce SetupDecision")
    if decision.setup_model != setup_model:
        _fail("setup", f"expected {setup_model.value} setup, got {decision.setup_model.value}")
    if decision.status != SetupDecisionStatus.CONFIRMED:
        _fail("setup", f"expected confirmed setup, got {decision.status.value}")
    if decision.direction != Direction.BULLISH:
        _fail("setup", f"expected bullish setup direction, got {decision.direction}")
    return decision


def _require_trade_candidate(
    candidate: TradeCandidate | None,
    decision: SetupDecision,
    plan: TradingPlan,
) -> TradeCandidate:
    if candidate is None:
        _fail("setup", "confirmed setup did not produce TradeCandidate")
    if candidate.setup_decision_id != decision.id:
        _fail("setup", "TradeCandidate.setup_decision_id does not match SetupDecision.id")
    if candidate.plan_id != plan.id:
        _fail("setup", "TradeCandidate.plan_id does not match TradingPlan.id")
    return candidate


def _require_risk_approved(
    decision: RiskDecision | None,
    candidate: TradeCandidate,
) -> RiskDecision:
    if decision is None:
        _fail("risk", "flow did not produce RiskDecision")
    if decision.candidate_id != candidate.id:
        _fail("risk", "RiskDecision.candidate_id does not match TradeCandidate.id")
    if decision.status != RiskDecisionStatus.APPROVED:
        _fail("risk", f"expected approved risk, got {decision.status.value}")
    if decision.position_size is None or decision.position_size <= 0:
        _fail("risk", f"approved risk requires positive position_size: {decision.position_size}")
    return decision


def _require_ready_order(
    intent: OrderIntent | None,
    candidate: TradeCandidate,
    risk_decision: RiskDecision,
) -> OrderIntent:
    if intent is None:
        _fail("order", "flow did not produce OrderIntent")
    if intent.candidate_id != candidate.id:
        _fail("order", "OrderIntent.candidate_id does not match TradeCandidate.id")
    if intent.risk_decision_id != risk_decision.id:
        _fail("order", "OrderIntent.risk_decision_id does not match RiskDecision.id")
    if intent.status != OrderIntentStatus.READY:
        _fail("order", f"expected ready OrderIntent, got {intent.status.value}")
    return intent


def _require_filled_execution_report(
    report: ExecutionReport,
    order_intent: OrderIntent,
    fixture: M1UnicornReplayFixture | M1OTEReplayFixture,
) -> ExecutionReport:
    if report.status != ExecutionReportStatus.FILLED:
        _fail("execution", f"expected filled ExecutionReport, got {report.status.value}")
    if report.source != ExecutionSource.PAPER_SIM:
        _fail("execution", f"expected paper_sim source, got {report.source.value}")
    if report.order_intent_id != order_intent.id:
        _fail("execution", "ExecutionReport.order_intent_id does not match OrderIntent.id")
    if report.symbol != order_intent.symbol or report.side != order_intent.side:
        _fail("execution", "ExecutionReport symbol/side do not match OrderIntent")
    if report.filled_quantity != order_intent.quantity:
        _fail("execution", f"filled_quantity mismatch: {report.filled_quantity}")
    if report.avg_fill_price != order_intent.entry_price:
        _fail("execution", f"avg_fill_price mismatch: {report.avg_fill_price}")
    if report.filled_at is None:
        _fail("execution", "filled ExecutionReport requires filled_at")
    if report.raw_ref != fixture.candle_series_ref:
        _fail("execution", "ExecutionReport.raw_ref must trace to replay CandleSeries")
    return report


def _require_rejected_execution_report(
    report: ExecutionReport,
    order_intent: OrderIntent,
) -> None:
    if report.status != ExecutionReportStatus.REJECTED:
        _fail("execution", f"expected rejected ExecutionReport, got {report.status.value}")
    if report.order_intent_id != order_intent.id:
        _fail("execution", "ExecutionReport.order_intent_id does not match OrderIntent.id")
    if report.filled_at is not None or report.filled_quantity is not None:
        _fail("execution", "rejected ExecutionReport must not include fill fields")
    if not report.rejection_reasons:
        _fail("execution", "rejected ExecutionReport must include rejection_reasons")


def _require_open_position_from_execution(
    position: PositionState,
    report: ExecutionReport,
    order_intent: OrderIntent,
) -> PositionState:
    if position.status != PositionStatus.OPEN:
        _fail("position", f"expected open PositionState, got {position.status.value}")
    if position.order_intent_id != order_intent.id:
        _fail("position", "PositionState.order_intent_id does not match OrderIntent.id")
    if position.opened_at != report.filled_at:
        _fail("position", "PositionState.opened_at must come from ExecutionReport.filled_at")
    if position.avg_entry_price != report.avg_fill_price:
        _fail(
            "position",
            "PositionState.avg_entry_price must come from ExecutionReport.avg_fill_price",
        )
    if report.ref not in position.lifecycle_events:
        _fail("position", "open PositionState missing execution_report lifecycle ref")
    return position


def _require_closed_position_keeps_execution_ref(
    position: PositionState,
    opened: PositionState,
    report: ExecutionReport,
) -> PositionState:
    if position.status != PositionStatus.CLOSED:
        _fail("position", f"expected closed PositionState, got {position.status.value}")
    if position.opened_at != opened.opened_at:
        _fail("position", "closed PositionState changed opened_at")
    if report.ref not in position.lifecycle_events:
        _fail("position", "closed PositionState lost execution_report lifecycle ref")
    return position


def _require_trade_review(
    review: TradeReview,
    plan: TradingPlan,
    setup_decision: SetupDecision,
    trade_candidate: TradeCandidate,
    risk_decision: RiskDecision,
    order_intent: OrderIntent,
    position_state: PositionState,
    report: ExecutionReport,
) -> TradeReview:
    if review.position_state_id != position_state.id:
        _fail("review", "TradeReview.position_state_id does not match PositionState.id")
    if review.plan_id != plan.id:
        _fail("review", "TradeReview.plan_id does not match TradingPlan.id")
    if review.setup_decision_id != setup_decision.id:
        _fail("review", "TradeReview.setup_decision_id does not match SetupDecision.id")
    if review.candidate_id != trade_candidate.id:
        _fail("review", "TradeReview.candidate_id does not match TradeCandidate.id")
    if review.risk_decision_id != risk_decision.id:
        _fail("review", "TradeReview.risk_decision_id does not match RiskDecision.id")
    if review.order_intent_id != order_intent.id:
        _fail("review", "TradeReview.order_intent_id does not match OrderIntent.id")
    if report.ref not in position_state.lifecycle_events:
        _fail("review", "TradeReview position_state cannot trace execution_report")
    return review


def _assert_refs_resolve(
    stage: str,
    snapshot: MarketStateSnapshot,
    refs: Iterable[EntityRef],
) -> None:
    unresolved = [
        f"{ref.context}:{ref.kind}:{ref.id}"
        for ref in refs
        if snapshot.resolve_ref(ref) is None
    ]
    if unresolved:
        _fail(stage, f"evidence refs do not resolve in snapshot: {unresolved}")


def _fail(stage: str, message: str) -> None:
    pytest.fail(f"[{stage}] {message}", pytrace=False)
