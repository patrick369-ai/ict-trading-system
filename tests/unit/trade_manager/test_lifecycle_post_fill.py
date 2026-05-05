"""Tests for exit-phase ``ExecutionReport`` lifecycle integration (M2 §7.1.1)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import NAMESPACE_URL, uuid4, uuid5

import pytest

from ict_trader.execution_engine.models import (
    ExecutionExitReason,
    ExecutionIntentPhase,
    ExecutionReport,
    ExecutionReportStatus,
    ExecutionSource,
)
from ict_trader.market_structure.models import EntityRef
from ict_trader.order_engine.models import (
    OrderIntent,
    OrderIntentStatus,
    OrderSide,
    OrderType,
)
from ict_trader.risk_engine.models import RiskDecision, RiskDecisionStatus
from ict_trader.trade_manager import (
    PositionStatus,
    apply_execution_report_to_position_state,
)
from ict_trader.trade_manager.models import PositionState

_SYMBOL = "MNQ"
_T0 = datetime(2026, 5, 5, 14, 0, tzinfo=UTC)


def _make_order(
    *,
    side: OrderSide = OrderSide.BUY,
    quantity: Decimal = Decimal("4"),
    entry_price: Decimal = Decimal("100"),
    stop_price: Decimal = Decimal("95"),
    target_prices: list[Decimal] | None = None,
) -> OrderIntent:
    return OrderIntent(
        candidate_id=uuid4(),
        risk_decision_id=uuid4(),
        symbol=_SYMBOL,
        side=side,
        order_type=OrderType.LIMIT,
        quantity=quantity,
        entry_price=entry_price,
        stop_price=stop_price,
        target_prices=target_prices or [Decimal("110"), Decimal("120")],
        time_in_force="DAY",
        status=OrderIntentStatus.READY,
        created_at=_T0,
    )


def _make_risk(order: OrderIntent) -> RiskDecision:
    return RiskDecision(
        id=order.risk_decision_id,
        candidate_id=order.candidate_id,
        status=RiskDecisionStatus.APPROVED,
        decided_at=_T0,
        position_size=order.quantity,
        account_risk_pct=Decimal("1"),
        max_loss_amount=Decimal("100"),
    )


def _open_position(order: OrderIntent) -> PositionState:
    return PositionState(
        order_intent_id=order.id,
        symbol=order.symbol,
        status=PositionStatus.OPEN,
        opened_at=_T0,
        avg_entry_price=order.entry_price,
    )


def _exit_report(
    order: OrderIntent,
    *,
    status: ExecutionReportStatus,
    reason: ExecutionExitReason,
    filled_quantity: Decimal,
    avg_fill_price: Decimal,
    filled_at: datetime | None = None,
    triggered_by: EntityRef | None = None,
    raw_ref: EntityRef | None = None,
) -> ExecutionReport:
    ts = filled_at or _T0 + timedelta(minutes=1)
    return ExecutionReport(
        order_intent_id=order.id,
        symbol=order.symbol,
        side=order.side,
        status=status,
        source=ExecutionSource.PAPER_SIM,
        reported_at=ts,
        filled_at=ts,
        filled_quantity=filled_quantity,
        avg_fill_price=avg_fill_price,
        fees=Decimal("0"),
        slippage=Decimal("0"),
        raw_ref=raw_ref,
        intent_phase=ExecutionIntentPhase.EXIT,
        exit_reason=reason,
        triggered_by=triggered_by
        or EntityRef(
            kind="candle",
            id=uuid5(NAMESPACE_URL, "candle:test"),
            context="market_data",
        ),
    )


def test_tp1_hit_transitions_open_to_partial() -> None:
    order = _make_order()
    risk = _make_risk(order)
    open_state = _open_position(order)
    report = _exit_report(
        order,
        status=ExecutionReportStatus.PARTIALLY_FILLED,
        reason=ExecutionExitReason.TP1_HIT,
        filled_quantity=Decimal("2"),
        avg_fill_price=Decimal("110"),
    )

    new_state = apply_execution_report_to_position_state(
        open_state,
        order,
        risk,
        report,
        prior_exit_filled_quantity=Decimal("0"),
    )

    assert new_state.status == PositionStatus.PARTIAL
    assert new_state.closed_at is None
    # 2 contracts * (110 - 100) * +1 * 2 (point_value default MNQ) = 40
    assert new_state.realized_pnl == Decimal("40")
    assert report.ref in new_state.lifecycle_events


def test_sl_hit_closes_position_with_realized_pnl() -> None:
    order = _make_order()
    risk = _make_risk(order)
    open_state = _open_position(order)
    report = _exit_report(
        order,
        status=ExecutionReportStatus.FILLED,
        reason=ExecutionExitReason.SL_HIT,
        filled_quantity=order.quantity,
        avg_fill_price=order.stop_price,
    )

    new_state = apply_execution_report_to_position_state(
        open_state,
        order,
        risk,
        report,
        prior_exit_filled_quantity=Decimal("0"),
    )

    assert new_state.status == PositionStatus.CLOSED
    assert new_state.closed_at == report.filled_at
    # 4 * (95 - 100) * +1 * 2 = -40
    assert new_state.realized_pnl == Decimal("-40")


def test_tp2_after_tp1_partial_closes_position_with_summed_pnl() -> None:
    order = _make_order()
    risk = _make_risk(order)
    state = _open_position(order)

    tp1 = _exit_report(
        order,
        status=ExecutionReportStatus.PARTIALLY_FILLED,
        reason=ExecutionExitReason.TP1_HIT,
        filled_quantity=Decimal("2"),
        avg_fill_price=Decimal("110"),
        filled_at=_T0 + timedelta(minutes=1),
    )
    state = apply_execution_report_to_position_state(
        state, order, risk, tp1, prior_exit_filled_quantity=Decimal("0")
    )
    tp2 = _exit_report(
        order,
        status=ExecutionReportStatus.FILLED,
        reason=ExecutionExitReason.TP2_HIT,
        filled_quantity=Decimal("2"),
        avg_fill_price=Decimal("120"),
        filled_at=_T0 + timedelta(minutes=2),
    )
    state = apply_execution_report_to_position_state(
        state,
        order,
        risk,
        tp2,
        prior_exit_filled_quantity=Decimal("2"),
    )

    assert state.status == PositionStatus.CLOSED
    # tp1 pnl: 2 * (110 - 100) * 2 = 40
    # tp2 pnl: 2 * (120 - 100) * 2 = 80
    assert state.realized_pnl == Decimal("120")
    assert tp1.ref in state.lifecycle_events
    assert tp2.ref in state.lifecycle_events
    # ordering: tp1 before tp2.
    refs = [
        ref for ref in state.lifecycle_events if ref in {tp1.ref, tp2.ref}
    ]
    assert refs == [tp1.ref, tp2.ref]


def test_eod_force_close_uses_bar_close_price() -> None:
    order = _make_order()
    risk = _make_risk(order)
    open_state = _open_position(order)
    report = _exit_report(
        order,
        status=ExecutionReportStatus.FILLED,
        reason=ExecutionExitReason.EOD_FORCE_CLOSE,
        filled_quantity=order.quantity,
        avg_fill_price=Decimal("103"),
    )

    new_state = apply_execution_report_to_position_state(
        open_state,
        order,
        risk,
        report,
        prior_exit_filled_quantity=Decimal("0"),
    )

    assert new_state.status == PositionStatus.CLOSED
    # 4 * (103 - 100) * +1 * 2 = 24
    assert new_state.realized_pnl == Decimal("24")


def test_short_side_pnl_uses_minus_one_direction_sign() -> None:
    order = _make_order(
        side=OrderSide.SELL,
        entry_price=Decimal("100"),
        stop_price=Decimal("105"),
        target_prices=[Decimal("90"), Decimal("80")],
    )
    risk = _make_risk(order)
    open_state = _open_position(order)
    report = _exit_report(
        order,
        status=ExecutionReportStatus.FILLED,
        reason=ExecutionExitReason.TP2_HIT,
        filled_quantity=order.quantity,
        avg_fill_price=Decimal("80"),
    )

    new_state = apply_execution_report_to_position_state(
        open_state,
        order,
        risk,
        report,
        prior_exit_filled_quantity=Decimal("0"),
    )

    assert new_state.status == PositionStatus.CLOSED
    # 4 * (80 - 100) * (-1) * 2 = 160
    assert new_state.realized_pnl == Decimal("160")


def test_exit_filled_quantity_overflow_fails_closed() -> None:
    order = _make_order()
    risk = _make_risk(order)
    state = PositionState(
        order_intent_id=order.id,
        symbol=order.symbol,
        status=PositionStatus.PARTIAL,
        opened_at=_T0,
        avg_entry_price=order.entry_price,
    )
    report = _exit_report(
        order,
        status=ExecutionReportStatus.FILLED,
        reason=ExecutionExitReason.TP2_HIT,
        filled_quantity=Decimal("5"),  # exceeds remaining 2
        avg_fill_price=Decimal("120"),
    )

    with pytest.raises(ValueError, match="exceed entry filled total"):
        apply_execution_report_to_position_state(
            state,
            order,
            risk,
            report,
            prior_exit_filled_quantity=Decimal("2"),
        )


def test_tp1_attempting_full_close_raises() -> None:
    order = _make_order()
    risk = _make_risk(order)
    open_state = _open_position(order)
    bad_report = _exit_report(
        order,
        status=ExecutionReportStatus.FILLED,
        reason=ExecutionExitReason.TP1_HIT,
        filled_quantity=order.quantity,  # full quantity → cannot be tp1_hit
        avg_fill_price=Decimal("110"),
    )

    with pytest.raises(ValueError, match="tp1_hit"):
        apply_execution_report_to_position_state(
            open_state,
            order,
            risk,
            bad_report,
            prior_exit_filled_quantity=Decimal("0"),
        )


def test_sl_partial_close_quantity_raises() -> None:
    order = _make_order()
    risk = _make_risk(order)
    open_state = _open_position(order)
    bad_report = _exit_report(
        order,
        status=ExecutionReportStatus.PARTIALLY_FILLED,
        reason=ExecutionExitReason.SL_HIT,
        filled_quantity=Decimal("2"),  # not enough to fully close
        avg_fill_price=order.stop_price,
    )

    with pytest.raises(ValueError, match="must fully close"):
        apply_execution_report_to_position_state(
            open_state,
            order,
            risk,
            bad_report,
            prior_exit_filled_quantity=Decimal("0"),
        )


def test_idempotent_apply_returns_same_state() -> None:
    order = _make_order()
    risk = _make_risk(order)
    open_state = _open_position(order)
    report = _exit_report(
        order,
        status=ExecutionReportStatus.FILLED,
        reason=ExecutionExitReason.SL_HIT,
        filled_quantity=order.quantity,
        avg_fill_price=order.stop_price,
    )

    first = apply_execution_report_to_position_state(
        open_state, order, risk, report, prior_exit_filled_quantity=Decimal("0")
    )
    second = apply_execution_report_to_position_state(
        first, order, risk, report, prior_exit_filled_quantity=Decimal("0")
    )
    assert second == first


def test_explicit_point_value_overrides_default() -> None:
    order = _make_order(quantity=Decimal("1"))
    risk = _make_risk(order)
    open_state = _open_position(order)
    report = _exit_report(
        order,
        status=ExecutionReportStatus.FILLED,
        reason=ExecutionExitReason.TP2_HIT,
        filled_quantity=order.quantity,
        avg_fill_price=Decimal("120"),
    )

    new_state = apply_execution_report_to_position_state(
        open_state,
        order,
        risk,
        report,
        point_value=Decimal("20"),
        prior_exit_filled_quantity=Decimal("0"),
    )

    # 1 * (120 - 100) * +1 * 20 = 400
    assert new_state.realized_pnl == Decimal("400")


def test_entry_phase_report_unaffected_by_new_kwargs() -> None:
    order = _make_order()
    risk = _make_risk(order)
    planned = PositionState(
        order_intent_id=order.id,
        symbol=order.symbol,
        status=PositionStatus.PLANNED,
    )
    entry_filled = ExecutionReport(
        order_intent_id=order.id,
        symbol=order.symbol,
        side=order.side,
        status=ExecutionReportStatus.FILLED,
        source=ExecutionSource.PAPER_SIM,
        reported_at=_T0,
        filled_at=_T0,
        filled_quantity=order.quantity,
        avg_fill_price=order.entry_price,
        fees=Decimal("0"),
        slippage=Decimal("0"),
    )

    open_state = apply_execution_report_to_position_state(
        planned, order, risk, entry_filled
    )
    assert open_state.status == PositionStatus.OPEN
    assert open_state.opened_at == entry_filled.filled_at
