"""Contract-focused tests for deterministic paper-sim execution."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from typing import TYPE_CHECKING

import pytest

# isort: off
# Keep planning.flow before execution/order/risk modules; package imports currently have a cycle.
from ict_trader.execution_engine import (
    DeterministicPaperSimExecutor,
    ExecutionReport,
    ExecutionReportStatus,
    ExecutionSource,
)
from ict_trader.planning import run_unicorn_trading_flow
from ict_trader.trade_manager import (
    PositionStatus,
    build_position_state_from_execution_report,
    build_trade_review_skeleton,
)
from tests.fixtures.m1_unicorn_replay import (
    M1UnicornReplayFixture,
    m1_unicorn_bullish_replay_fixture,
)
# isort: on

if TYPE_CHECKING:
    from ict_trader.entry_engine import TradeCandidate
    from ict_trader.market_state import MarketStateSnapshot
    from ict_trader.order_engine.models import OrderIntent
    from ict_trader.planning import TradingPlan
    from ict_trader.risk_engine import RiskDecision
    from ict_trader.setup_engine import SetupDecision


def test_approved_ready_order_reaches_filled_report_and_open_position() -> None:
    flow = _approved_flow()

    report = DeterministicPaperSimExecutor().execute(
        flow.order_intent,
        flow.risk_decision,
        candle_series=flow.fixture.candle_series,
        reported_at=flow.snapshot.as_of,
    )
    position = build_position_state_from_execution_report(
        flow.order_intent,
        flow.risk_decision,
        report,
    )
    review = build_trade_review_skeleton(
        flow.trading_plan,
        flow.setup_decision,
        flow.trade_candidate,
        flow.risk_decision,
        flow.order_intent,
        position,
        reviewed_at=flow.snapshot.as_of + timedelta(minutes=1),
    )

    assert report.status == ExecutionReportStatus.FILLED
    assert report.source == ExecutionSource.PAPER_SIM
    assert report.order_intent_id == flow.order_intent.id
    assert report.symbol == flow.order_intent.symbol
    assert report.side == flow.order_intent.side
    assert report.filled_quantity == flow.order_intent.quantity
    assert report.avg_fill_price == flow.order_intent.entry_price
    assert report.raw_ref == flow.fixture.candle_series_ref

    assert position.status == PositionStatus.OPEN
    assert position.opened_at == report.filled_at
    assert position.avg_entry_price == report.avg_fill_price
    assert report.ref in position.lifecycle_events
    assert review.position_state_id == position.id


def test_rejected_risk_and_rejected_order_do_not_create_filled_report_or_open_position() -> None:
    rejected_flow = _risk_rejected_flow()

    risk_report = DeterministicPaperSimExecutor().execute(
        rejected_flow.order_intent,
        rejected_flow.risk_decision,
        candle_series=rejected_flow.fixture.candle_series,
        reported_at=rejected_flow.snapshot.as_of,
    )
    risk_position = build_position_state_from_execution_report(
        rejected_flow.order_intent,
        rejected_flow.risk_decision,
        risk_report,
    )

    assert rejected_flow.risk_decision.status == "rejected"
    assert rejected_flow.order_intent.status == "rejected"
    assert risk_report.status == ExecutionReportStatus.REJECTED
    assert risk_report.filled_at is None
    assert risk_report.filled_quantity is None
    assert risk_position.status == PositionStatus.INVALIDATED
    assert risk_position.opened_at is None
    assert risk_report.ref in risk_position.lifecycle_events

    approved_flow = _approved_flow()
    rejected_order = _with_order_status(approved_flow.order_intent, "rejected")
    order_report = DeterministicPaperSimExecutor().execute(
        rejected_order,
        approved_flow.risk_decision,
        candle_series=approved_flow.fixture.candle_series,
        reported_at=approved_flow.snapshot.as_of,
    )
    order_position = build_position_state_from_execution_report(
        rejected_order,
        approved_flow.risk_decision,
        order_report,
    )

    assert order_report.status == ExecutionReportStatus.REJECTED
    assert "OrderIntent.status is rejected" in order_report.rejection_reasons
    assert order_position.status == PositionStatus.INVALIDATED
    assert order_position.opened_at is None


def test_cancelled_order_produces_cancelled_report_and_cancelled_position() -> None:
    flow = _approved_flow()
    cancelled_order = _with_order_status(flow.order_intent, "cancelled")

    report = DeterministicPaperSimExecutor().execute(
        cancelled_order,
        flow.risk_decision,
        candle_series=flow.fixture.candle_series,
        reported_at=flow.snapshot.as_of,
    )
    position = build_position_state_from_execution_report(
        cancelled_order,
        flow.risk_decision,
        report,
    )

    assert report.status == ExecutionReportStatus.CANCELLED
    assert report.filled_at is None
    assert report.filled_quantity is None
    assert position.status == PositionStatus.CANCELLED
    assert position.opened_at is None
    assert report.ref in position.lifecycle_events


def test_no_fill_expires_report_and_invalidates_position() -> None:
    flow = _approved_flow()
    no_touch_candles = [
        candle.model_copy(
            update={
                "open": Decimal("18300.00"),
                "high": Decimal("18350.00"),
                "low": Decimal("18280.00"),
                "close": Decimal("18325.00"),
            }
        )
        for candle in flow.fixture.candle_series.candles
    ]

    report = DeterministicPaperSimExecutor().execute(
        flow.order_intent,
        flow.risk_decision,
        candles=no_touch_candles,
        reported_at=flow.snapshot.as_of,
    )
    position = build_position_state_from_execution_report(
        flow.order_intent,
        flow.risk_decision,
        report,
    )

    assert report.status == ExecutionReportStatus.EXPIRED
    assert report.filled_at is None
    assert report.avg_fill_price is None
    assert position.status == PositionStatus.INVALIDATED
    assert position.opened_at is None
    assert report.ref in position.lifecycle_events


def test_contract_invalid_order_intent_is_rejected_by_paper_sim() -> None:
    flow = _approved_flow()
    draft_order = _with_order_status(flow.order_intent, "draft")

    report = DeterministicPaperSimExecutor().execute(
        draft_order,
        flow.risk_decision,
        candle_series=flow.fixture.candle_series,
        reported_at=flow.snapshot.as_of,
    )
    position = build_position_state_from_execution_report(
        draft_order,
        flow.risk_decision,
        report,
    )

    assert report.status == ExecutionReportStatus.REJECTED
    assert "only ready OrderIntent can enter paper-sim execution" in (
        report.rejection_reasons
    )
    assert position.status == PositionStatus.INVALIDATED
    assert position.opened_at is None


def test_submitted_order_intent_is_not_a_paper_sim_entrypoint() -> None:
    flow = _approved_flow()
    submitted_order = _with_order_status(flow.order_intent, "submitted")

    report = DeterministicPaperSimExecutor().execute(
        submitted_order,
        flow.risk_decision,
        candle_series=flow.fixture.candle_series,
        reported_at=flow.snapshot.as_of,
    )
    position = build_position_state_from_execution_report(
        submitted_order,
        flow.risk_decision,
        report,
    )

    assert report.status == ExecutionReportStatus.REJECTED
    assert "only ready OrderIntent can enter paper-sim execution" in (
        report.rejection_reasons
    )
    assert position.status == PositionStatus.INVALIDATED
    assert position.opened_at is None


def test_execution_report_contract_rejects_fill_fields_on_non_fill_status() -> None:
    flow = _approved_flow()

    with pytest.raises(ValueError, match="accepted ExecutionReport cannot include filled_at"):
        ExecutionReport(
            order_intent_id=flow.order_intent.id,
            symbol=flow.order_intent.symbol,
            side=flow.order_intent.side,
            status=ExecutionReportStatus.ACCEPTED,
            source=ExecutionSource.PAPER_SIM,
            reported_at=flow.snapshot.as_of,
            filled_at=flow.snapshot.as_of,
        )


@dataclass(frozen=True)
class FlowObjects:
    fixture: M1UnicornReplayFixture
    snapshot: MarketStateSnapshot
    trading_plan: TradingPlan
    setup_decision: SetupDecision
    trade_candidate: TradeCandidate
    risk_decision: RiskDecision
    order_intent: OrderIntent


def _approved_flow() -> FlowObjects:
    return _run_flow()


def _risk_rejected_flow() -> FlowObjects:
    return _run_flow(allow_new_positions=False)


def _run_flow(*, allow_new_positions: bool = True) -> FlowObjects:
    fixture = m1_unicorn_bullish_replay_fixture()
    snapshot = fixture.build_snapshot()
    plan = fixture.build_trading_plan(snapshot, allow_new_positions=allow_new_positions)
    result = run_unicorn_trading_flow(
        snapshot,
        plan,
        account_equity=Decimal("100000"),
        decided_at=snapshot.as_of,
    )

    assert result.setup_decision is not None
    assert result.trade_candidate is not None
    assert result.risk_decision is not None
    assert result.order_intent is not None

    return FlowObjects(
        fixture=fixture,
        snapshot=snapshot,
        trading_plan=plan,
        setup_decision=result.setup_decision,
        trade_candidate=result.trade_candidate,
        risk_decision=result.risk_decision,
        order_intent=result.order_intent,
    )


def _with_order_status(order_intent: OrderIntent, status: str) -> OrderIntent:
    payload = order_intent.model_dump()
    payload["status"] = status
    return order_intent.__class__(**payload)
