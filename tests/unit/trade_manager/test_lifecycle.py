"""Contract-focused tests for M1 position lifecycle and review skeletons."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from typing import TYPE_CHECKING

import pytest

from ict_trader.planning import run_unicorn_trading_flow
from ict_trader.trade_manager import (
    PositionStatus,
    build_position_state_from_order_intent,
    build_trade_review_skeleton,
    mark_position_closed,
    mark_position_open,
    mark_position_partial,
    mark_position_submitted,
)
from tests.fixtures.m1_unicorn_replay import m1_unicorn_bullish_replay_fixture

if TYPE_CHECKING:
    from ict_trader.entry_engine import TradeCandidate
    from ict_trader.market_state import MarketStateSnapshot
    from ict_trader.order_engine.models import OrderIntent
    from ict_trader.planning import TradingPlan
    from ict_trader.risk_engine import RiskDecision
    from ict_trader.setup_engine import SetupDecision


def test_ready_order_lifecycle_reaches_closed_position() -> None:
    flow = _approved_flow()

    planned = build_position_state_from_order_intent(flow.order_intent, flow.risk_decision)
    submitted = mark_position_submitted(planned)
    opened = mark_position_open(
        submitted,
        flow.order_intent,
        flow.risk_decision,
        opened_at=flow.snapshot.as_of,
    )
    closed = mark_position_closed(
        opened,
        closed_at=flow.snapshot.as_of + timedelta(minutes=5),
        realized_pnl=Decimal("205.00"),
    )

    assert planned.status == PositionStatus.PLANNED
    assert submitted.status == PositionStatus.SUBMITTED
    assert opened.status == PositionStatus.OPEN
    assert opened.opened_at == flow.snapshot.as_of
    assert opened.avg_entry_price == flow.order_intent.entry_price
    assert closed.status == PositionStatus.CLOSED
    assert closed.id == planned.id
    assert closed.order_intent_id == flow.order_intent.id
    assert closed.realized_pnl == Decimal("205.00")


def test_open_position_can_move_through_partial_before_closed() -> None:
    flow = _approved_flow()
    planned = build_position_state_from_order_intent(flow.order_intent, flow.risk_decision)
    opened = mark_position_open(
        planned,
        flow.order_intent,
        flow.risk_decision,
        opened_at=flow.snapshot.as_of,
    )

    partial = mark_position_partial(opened, realized_pnl=Decimal("75.00"))
    closed = mark_position_closed(
        partial,
        closed_at=flow.snapshot.as_of + timedelta(minutes=3),
        realized_pnl=Decimal("150.00"),
    )

    assert partial.status == PositionStatus.PARTIAL
    assert partial.opened_at == opened.opened_at
    assert partial.closed_at is None
    assert partial.realized_pnl == Decimal("75.00")
    assert closed.status == PositionStatus.CLOSED
    assert closed.realized_pnl == Decimal("150.00")


def test_rejected_cancelled_and_non_approved_risk_fail_closed() -> None:
    approved_flow = _approved_flow()
    rejected_flow = _risk_rejected_flow()
    needs_review_flow = _needs_review_flow()

    rejected = build_position_state_from_order_intent(
        rejected_flow.order_intent,
        rejected_flow.risk_decision,
    )
    cancelled = build_position_state_from_order_intent(
        _with_order_status(approved_flow.order_intent, "cancelled"),
        approved_flow.risk_decision,
    )
    needs_review = build_position_state_from_order_intent(
        needs_review_flow.order_intent,
        needs_review_flow.risk_decision,
    )

    assert rejected_flow.order_intent.status == "rejected"
    assert rejected_flow.risk_decision.status == "rejected"
    assert rejected.status == PositionStatus.INVALIDATED
    assert rejected.opened_at is None

    assert cancelled.status == PositionStatus.CANCELLED
    assert cancelled.opened_at is None

    assert needs_review_flow.risk_decision.status == "needs_review"
    assert needs_review.status == PositionStatus.INVALIDATED
    assert needs_review.opened_at is None


def test_open_guard_rejects_cancelled_or_non_approved_paths() -> None:
    approved_flow = _approved_flow()
    cancelled_order = _with_order_status(approved_flow.order_intent, "cancelled")
    cancelled = build_position_state_from_order_intent(
        cancelled_order,
        approved_flow.risk_decision,
    )

    with pytest.raises(ValueError, match="only ready/submitted OrderIntent"):
        mark_position_open(
            cancelled,
            cancelled_order,
            approved_flow.risk_decision,
            opened_at=approved_flow.snapshot.as_of,
        )

    needs_review_flow = _needs_review_flow()
    invalidated = build_position_state_from_order_intent(
        needs_review_flow.order_intent,
        needs_review_flow.risk_decision,
    )

    with pytest.raises(ValueError, match="non-approved RiskDecision"):
        mark_position_open(
            invalidated,
            needs_review_flow.order_intent,
            needs_review_flow.risk_decision,
            opened_at=needs_review_flow.snapshot.as_of,
        )


def test_trade_review_skeleton_keeps_full_reference_chain() -> None:
    flow = _approved_flow()
    position = build_position_state_from_order_intent(flow.order_intent, flow.risk_decision)
    position = mark_position_open(
        position,
        flow.order_intent,
        flow.risk_decision,
        opened_at=flow.snapshot.as_of,
    )
    position = mark_position_closed(
        position,
        closed_at=flow.snapshot.as_of + timedelta(minutes=5),
        realized_pnl=Decimal("205.00"),
    )

    review = build_trade_review_skeleton(
        flow.trading_plan,
        flow.setup_decision,
        flow.trade_candidate,
        flow.risk_decision,
        flow.order_intent,
        position,
        reviewed_at=flow.snapshot.as_of + timedelta(minutes=6),
    )

    assert review.position_state_id == position.id
    assert review.plan_id == flow.trading_plan.id
    assert review.setup_decision_id == flow.setup_decision.id
    assert review.candidate_id == flow.trade_candidate.id
    assert review.risk_decision_id == flow.risk_decision.id
    assert review.order_intent_id == flow.order_intent.id
    assert review.plan_adherence == "pending_review"
    assert review.setup_quality_notes == []
    assert review.execution_notes == []
    assert review.risk_notes == []
    assert review.lessons == []


@dataclass(frozen=True)
class FlowObjects:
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


def _needs_review_flow() -> FlowObjects:
    return _run_flow(account_equity=None)


def _run_flow(
    *,
    allow_new_positions: bool = True,
    account_equity: Decimal | None = Decimal("100000"),
) -> FlowObjects:
    fixture = m1_unicorn_bullish_replay_fixture()
    snapshot = fixture.build_snapshot()
    plan = fixture.build_trading_plan(snapshot, allow_new_positions=allow_new_positions)
    result = run_unicorn_trading_flow(
        snapshot,
        plan,
        account_equity=account_equity,
        decided_at=snapshot.as_of,
    )

    assert result.setup_decision is not None
    assert result.trade_candidate is not None
    assert result.risk_decision is not None
    assert result.order_intent is not None

    return FlowObjects(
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
