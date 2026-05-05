"""Minimal PositionState and TradeReview lifecycle helpers for M1."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any, Iterable

from ..market_structure.models import EntityRef
from .models import PositionState, PositionStatus, TradeReview

if TYPE_CHECKING:
    from ..entry_engine.models import TradeCandidate
    from ..execution_engine.models import ExecutionReport
    from ..order_engine.models import OrderIntent
    from ..planning.models import TradingPlan
    from ..risk_engine.models import RiskDecision
    from ..setup_engine.models import SetupDecision

_RISK_APPROVED = "approved"
_ORDER_READY = "ready"
_ORDER_SUBMITTED = "submitted"
_ORDER_CANCELLED = "cancelled"
_EXECUTION_ACCEPTED = "accepted"
_EXECUTION_FILLED = "filled"
_EXECUTION_PARTIALLY_FILLED = "partially_filled"
_EXECUTION_CANCELLED = "cancelled"
_EXECUTION_REJECTED = "rejected"
_EXECUTION_EXPIRED = "expired"

_INTENT_PHASE_ENTRY = "entry"
_INTENT_PHASE_EXIT = "exit"
_EXIT_REASON_TP1 = "tp1_hit"
_EXIT_REASON_SL = "sl_hit"
_EXIT_REASON_TP2 = "tp2_hit"
_EXIT_REASON_TRAILING = "trailing_sl"
_EXIT_REASON_EOD = "eod_force_close"

# MNQ micro futures default; mirrors risk_engine.evaluator._DEFAULT_POINT_VALUE_MNQ.
_DEFAULT_POINT_VALUE_MNQ = Decimal("2")


def build_position_state_from_order_intent(
    order_intent: OrderIntent,
    risk_decision: RiskDecision,
    *,
    lifecycle_events: list[EntityRef] | None = None,
) -> PositionState:
    """Create the first position state from an order intent without opening it."""

    _require_order_risk_link(order_intent, risk_decision)
    return PositionState(
        order_intent_id=order_intent.id,
        symbol=order_intent.symbol,
        status=_initial_position_status(order_intent, risk_decision),
        lifecycle_events=list(lifecycle_events or []),
    )


def mark_position_submitted(
    position_state: PositionState,
    *,
    lifecycle_events: list[EntityRef] | None = None,
) -> PositionState:
    """Record that an already planned intent was submitted in replay/paper."""

    if position_state.status != PositionStatus.PLANNED:
        raise ValueError("only planned PositionState can become submitted")
    return _replace_position_state(
        position_state,
        status=PositionStatus.SUBMITTED,
        lifecycle_events=_merge_events(position_state, lifecycle_events),
    )


def mark_position_open(
    position_state: PositionState,
    order_intent: OrderIntent,
    risk_decision: RiskDecision,
    *,
    opened_at: datetime | None = None,
    avg_entry_price: Decimal | None = None,
    lifecycle_events: list[EntityRef] | None = None,
) -> PositionState:
    """Open a position only when the public risk and order gates allow it."""

    _require_position_order_link(position_state, order_intent)
    _require_order_can_open(order_intent, risk_decision)
    if position_state.status not in {PositionStatus.PLANNED, PositionStatus.SUBMITTED}:
        raise ValueError("only planned/submitted PositionState can become open")

    return _replace_position_state(
        position_state,
        status=PositionStatus.OPEN,
        opened_at=opened_at or datetime.now(UTC),
        avg_entry_price=avg_entry_price or order_intent.entry_price,
        lifecycle_events=_merge_events(position_state, lifecycle_events),
    )


def mark_position_partial(
    position_state: PositionState,
    *,
    realized_pnl: Decimal | None = None,
    lifecycle_events: list[EntityRef] | None = None,
) -> PositionState:
    """Record a partial position lifecycle state without closing the trade."""

    if position_state.status not in {PositionStatus.OPEN, PositionStatus.PARTIAL}:
        raise ValueError("only open/partial PositionState can become partial")
    return _replace_position_state(
        position_state,
        status=PositionStatus.PARTIAL,
        realized_pnl=realized_pnl
        if realized_pnl is not None
        else position_state.realized_pnl,
        lifecycle_events=_merge_events(position_state, lifecycle_events),
    )


def mark_position_closed(
    position_state: PositionState,
    *,
    closed_at: datetime | None = None,
    realized_pnl: Decimal | None = None,
    lifecycle_events: list[EntityRef] | None = None,
) -> PositionState:
    """Close an open or partial replay/paper position."""

    if position_state.status not in {PositionStatus.OPEN, PositionStatus.PARTIAL}:
        raise ValueError("only open/partial PositionState can become closed")
    return _replace_position_state(
        position_state,
        status=PositionStatus.CLOSED,
        closed_at=closed_at or datetime.now(UTC),
        realized_pnl=realized_pnl
        if realized_pnl is not None
        else position_state.realized_pnl,
        lifecycle_events=_merge_events(position_state, lifecycle_events),
    )


def mark_position_cancelled(
    position_state: PositionState,
    *,
    lifecycle_events: list[EntityRef] | None = None,
) -> PositionState:
    """Cancel a planned/submitted position before it opens."""

    if position_state.status not in {PositionStatus.PLANNED, PositionStatus.SUBMITTED}:
        raise ValueError("only planned/submitted PositionState can become cancelled")
    return _replace_position_state(
        position_state,
        status=PositionStatus.CANCELLED,
        lifecycle_events=_merge_events(position_state, lifecycle_events),
    )


def mark_position_invalidated(
    position_state: PositionState,
    *,
    lifecycle_events: list[EntityRef] | None = None,
) -> PositionState:
    """Invalidate a non-final position state without opening a new position."""

    if position_state.status in {PositionStatus.CLOSED, PositionStatus.CANCELLED}:
        raise ValueError("closed/cancelled PositionState cannot become invalidated")
    return _replace_position_state(
        position_state,
        status=PositionStatus.INVALIDATED,
        lifecycle_events=_merge_events(position_state, lifecycle_events),
    )


def build_position_state_from_execution_report(
    order_intent: OrderIntent,
    risk_decision: RiskDecision,
    execution_report: ExecutionReport,
    *,
    lifecycle_events: list[EntityRef] | None = None,
) -> PositionState:
    """Derive a position state from one accepted ``ExecutionReport`` contract."""

    return build_position_state_from_execution_reports(
        order_intent,
        risk_decision,
        [execution_report],
        lifecycle_events=lifecycle_events,
    )


def build_position_state_from_execution_reports(
    order_intent: OrderIntent,
    risk_decision: RiskDecision,
    execution_reports: Iterable[ExecutionReport],
    *,
    lifecycle_events: list[EntityRef] | None = None,
    point_value: Decimal | None = None,
) -> PositionState:
    """Derive one idempotent position state from one or more execution reports."""

    position_state = build_position_state_from_order_intent(
        order_intent,
        risk_decision,
        lifecycle_events=lifecycle_events,
    )
    for execution_report in execution_reports:
        position_state = apply_execution_report_to_position_state(
            position_state,
            order_intent,
            risk_decision,
            execution_report,
            point_value=point_value,
        )
    return position_state


def apply_execution_report_to_position_state(
    position_state: PositionState,
    order_intent: OrderIntent,
    risk_decision: RiskDecision,
    execution_report: ExecutionReport,
    *,
    point_value: Decimal | None = None,
    prior_exit_filled_quantity: Decimal | None = None,
) -> PositionState:
    """Apply an execution report to an existing position state idempotently.

    Exit-phase reports (``intent_phase="exit"``) drive ``open`` / ``partial`` →
    ``partial`` / ``closed`` transitions per ``docs/m1/contracts.md`` §7.1.1.
    ``point_value`` is the contract dollar-per-point multiplier used to
    accumulate ``realized_pnl``; defaults to MNQ ``$2`` to mirror the M1 risk
    sizing default. Pass an explicit value for non-MNQ instruments.
    ``prior_exit_filled_quantity`` is the cumulative exit fill already applied
    to this position before this report; the caller (runner / orchestration
    wrapper) tracks it via ``OpenPositionView`` and passes it through. The
    helper fails closed when the new cumulative would exceed entry filled
    total. Defaults to ``0`` for the first exit on a fresh position.
    """

    _require_position_order_link(position_state, order_intent)
    _require_execution_order_link(execution_report, order_intent)
    if execution_report.ref in position_state.lifecycle_events:
        return position_state

    if execution_report.intent_phase == _INTENT_PHASE_EXIT:
        return _apply_exit_execution_report(
            position_state,
            order_intent,
            execution_report,
            point_value=point_value,
            prior_exit_filled_quantity=prior_exit_filled_quantity,
        )

    execution_events = _execution_lifecycle_events(execution_report, None)

    if execution_report.status == _EXECUTION_FILLED:
        if position_state.status not in {PositionStatus.PLANNED, PositionStatus.SUBMITTED}:
            return _replace_position_state(
                position_state,
                lifecycle_events=_merge_events(position_state, execution_events),
            )
        _require_execution_fill_can_open(position_state, order_intent, risk_decision)
        return mark_position_open(
            position_state,
            order_intent,
            risk_decision,
            opened_at=execution_report.filled_at,
            avg_entry_price=execution_report.avg_fill_price,
            lifecycle_events=execution_events,
        )

    if execution_report.status == _EXECUTION_PARTIALLY_FILLED:
        if position_state.status not in {PositionStatus.PLANNED, PositionStatus.SUBMITTED}:
            return _replace_position_state(
                position_state,
                lifecycle_events=_merge_events(position_state, execution_events),
            )
        _require_execution_fill_can_open(position_state, order_intent, risk_decision)
        return _replace_position_state(
            position_state,
            status=PositionStatus.PARTIAL,
            opened_at=execution_report.filled_at,
            avg_entry_price=execution_report.avg_fill_price,
            lifecycle_events=_merge_events(position_state, execution_events),
        )

    if execution_report.status == _EXECUTION_ACCEPTED:
        if position_state.status == PositionStatus.PLANNED:
            return mark_position_submitted(position_state, lifecycle_events=execution_events)
        return _replace_position_state(
            position_state,
            lifecycle_events=_merge_events(position_state, execution_events),
        )

    if execution_report.status == _EXECUTION_CANCELLED:
        if position_state.status in {PositionStatus.PLANNED, PositionStatus.SUBMITTED}:
            return mark_position_cancelled(position_state, lifecycle_events=execution_events)
        return _replace_position_state(
            position_state,
            lifecycle_events=_merge_events(position_state, execution_events),
        )

    if execution_report.status in {_EXECUTION_REJECTED, _EXECUTION_EXPIRED}:
        if position_state.status in {PositionStatus.PLANNED, PositionStatus.SUBMITTED}:
            return mark_position_invalidated(position_state, lifecycle_events=execution_events)
        if position_state.status == PositionStatus.INVALIDATED:
            return _replace_position_state(
                position_state,
                lifecycle_events=_merge_events(position_state, execution_events),
            )
        return _replace_position_state(
            position_state,
            lifecycle_events=_merge_events(position_state, execution_events),
        )

    raise ValueError(f"unsupported ExecutionReport.status: {execution_report.status}")


def build_trade_review_skeleton(
    trading_plan: TradingPlan,
    setup_decision: SetupDecision,
    trade_candidate: TradeCandidate,
    risk_decision: RiskDecision,
    order_intent: OrderIntent,
    position_state: PositionState,
    *,
    reviewed_at: datetime | None = None,
    plan_adherence: str = "pending_review",
    setup_quality_notes: list[str] | None = None,
    execution_notes: list[str] | None = None,
    risk_notes: list[str] | None = None,
    lessons: list[str] | None = None,
) -> TradeReview:
    """Build a review skeleton after validating the public traceability chain."""

    _require_review_chain(
        trading_plan,
        setup_decision,
        trade_candidate,
        risk_decision,
        order_intent,
        position_state,
    )
    return TradeReview(
        position_state_id=position_state.id,
        plan_id=trading_plan.id,
        setup_decision_id=setup_decision.id,
        candidate_id=trade_candidate.id,
        risk_decision_id=risk_decision.id,
        order_intent_id=order_intent.id,
        reviewed_at=reviewed_at or datetime.now(UTC),
        plan_adherence=plan_adherence,
        setup_quality_notes=list(setup_quality_notes or []),
        execution_notes=list(execution_notes or []),
        risk_notes=list(risk_notes or []),
        lessons=list(lessons or []),
    )


def _apply_exit_execution_report(
    position_state: PositionState,
    order_intent: OrderIntent,
    execution_report: ExecutionReport,
    *,
    point_value: Decimal | None,
    prior_exit_filled_quantity: Decimal | None,
) -> PositionState:
    if position_state.status not in {PositionStatus.OPEN, PositionStatus.PARTIAL}:
        raise ValueError(
            "exit-phase ExecutionReport requires open/partial PositionState; got "
            f"{position_state.status.value}"
        )
    if position_state.opened_at is None or position_state.avg_entry_price is None:
        raise ValueError(
            "exit-phase ExecutionReport requires opened PositionState with "
            "avg_entry_price"
        )
    if execution_report.filled_quantity is None or execution_report.filled_quantity <= 0:
        raise ValueError("exit-phase ExecutionReport requires positive filled_quantity")
    if execution_report.avg_fill_price is None or execution_report.filled_at is None:
        raise ValueError(
            "exit-phase ExecutionReport requires avg_fill_price and filled_at"
        )

    entry_total = order_intent.quantity
    prior_total = (
        prior_exit_filled_quantity
        if prior_exit_filled_quantity is not None
        else Decimal("0")
    )
    if prior_total < 0:
        raise ValueError(
            "prior_exit_filled_quantity cannot be negative"
        )
    if prior_total > entry_total:
        raise ValueError(
            "prior_exit_filled_quantity cannot exceed entry filled total"
        )
    new_exit_total = prior_total + execution_report.filled_quantity
    if new_exit_total > entry_total:
        raise ValueError(
            "cumulative exit filled_quantity would exceed entry filled total: "
            f"entry={entry_total} cumulative_exit={new_exit_total}"
        )

    exit_reason = execution_report.exit_reason
    if exit_reason is None:
        raise ValueError("exit-phase ExecutionReport requires exit_reason")
    reason_value = exit_reason.value if hasattr(exit_reason, "value") else str(exit_reason)

    pnl_increment = _exit_pnl_increment(
        order_intent.side,
        position_state.avg_entry_price,
        execution_report.avg_fill_price,
        execution_report.filled_quantity,
        point_value=point_value,
    )
    realized_pnl_total = (position_state.realized_pnl or Decimal("0")) + pnl_increment

    execution_events = _execution_lifecycle_events(execution_report, None)
    merged_events = _merge_events(position_state, execution_events)

    if reason_value == _EXIT_REASON_TP1:
        if new_exit_total >= entry_total:
            raise ValueError(
                "tp1_hit ExecutionReport cannot fully close the position; "
                "final closes must use sl_hit / tp2_hit / trailing_sl / "
                "eod_force_close"
            )
        return _replace_position_state(
            position_state,
            status=PositionStatus.PARTIAL,
            realized_pnl=realized_pnl_total,
            lifecycle_events=merged_events,
        )

    if reason_value in {
        _EXIT_REASON_SL,
        _EXIT_REASON_TP2,
        _EXIT_REASON_TRAILING,
        _EXIT_REASON_EOD,
    }:
        if new_exit_total != entry_total:
            raise ValueError(
                f"{reason_value} ExecutionReport must fully close the position: "
                f"entry={entry_total} cumulative_exit={new_exit_total}"
            )
        return _replace_position_state(
            position_state,
            status=PositionStatus.CLOSED,
            closed_at=execution_report.filled_at,
            realized_pnl=realized_pnl_total,
            lifecycle_events=merged_events,
        )

    raise ValueError(f"unsupported exit_reason: {reason_value}")


def _exit_pnl_increment(
    side: Any,
    avg_entry_price: Decimal,
    exit_price: Decimal,
    filled_quantity: Decimal,
    *,
    point_value: Decimal | None,
) -> Decimal:
    effective_point_value = (
        point_value if point_value is not None else _DEFAULT_POINT_VALUE_MNQ
    )
    if effective_point_value <= 0:
        raise ValueError("point_value must be positive")
    sign = _direction_sign(side)
    return filled_quantity * (exit_price - avg_entry_price) * sign * effective_point_value


def _direction_sign(side: Any) -> Decimal:
    side_value = side.value if hasattr(side, "value") else str(side)
    if side_value == "buy":
        return Decimal("1")
    if side_value == "sell":
        return Decimal("-1")
    raise ValueError(f"unsupported OrderSide: {side_value}")


def _initial_position_status(
    order_intent: OrderIntent,
    risk_decision: RiskDecision,
) -> PositionStatus:
    if risk_decision.status != _RISK_APPROVED:
        return PositionStatus.INVALIDATED
    if order_intent.status == _ORDER_READY:
        return PositionStatus.PLANNED
    if order_intent.status == _ORDER_SUBMITTED:
        return PositionStatus.SUBMITTED
    if order_intent.status == _ORDER_CANCELLED:
        return PositionStatus.CANCELLED
    return PositionStatus.INVALIDATED


def _require_order_risk_link(
    order_intent: OrderIntent,
    risk_decision: RiskDecision,
) -> None:
    if order_intent.risk_decision_id != risk_decision.id:
        raise ValueError("OrderIntent.risk_decision_id must match RiskDecision.id")


def _require_position_order_link(
    position_state: PositionState,
    order_intent: OrderIntent,
) -> None:
    if position_state.order_intent_id != order_intent.id:
        raise ValueError("PositionState.order_intent_id must match OrderIntent.id")


def _require_execution_order_link(
    execution_report: ExecutionReport,
    order_intent: OrderIntent,
) -> None:
    if execution_report.order_intent_id != order_intent.id:
        raise ValueError("ExecutionReport.order_intent_id must match OrderIntent.id")
    if execution_report.symbol != order_intent.symbol:
        raise ValueError("ExecutionReport.symbol must match OrderIntent.symbol")
    if execution_report.side != order_intent.side:
        raise ValueError("ExecutionReport.side must match OrderIntent.side")


def _require_order_can_open(
    order_intent: OrderIntent,
    risk_decision: RiskDecision,
) -> None:
    _require_order_risk_link(order_intent, risk_decision)
    if risk_decision.status != _RISK_APPROVED:
        raise ValueError("non-approved RiskDecision cannot open a position")
    if order_intent.status not in {_ORDER_READY, _ORDER_SUBMITTED}:
        raise ValueError("only ready/submitted OrderIntent can open a position")
    if order_intent.quantity <= 0:
        raise ValueError("open PositionState requires positive OrderIntent.quantity")


def _require_execution_fill_can_open(
    position_state: PositionState,
    order_intent: OrderIntent,
    risk_decision: RiskDecision,
) -> None:
    _require_order_can_open(order_intent, risk_decision)
    if position_state.status not in {PositionStatus.PLANNED, PositionStatus.SUBMITTED}:
        raise ValueError("filled ExecutionReport requires planned/submitted PositionState")


def _require_review_chain(
    trading_plan: TradingPlan,
    setup_decision: SetupDecision,
    trade_candidate: TradeCandidate,
    risk_decision: RiskDecision,
    order_intent: OrderIntent,
    position_state: PositionState,
) -> None:
    if setup_decision.plan_id != trading_plan.id:
        raise ValueError("SetupDecision.plan_id must match TradingPlan.id")
    if trade_candidate.plan_id != trading_plan.id:
        raise ValueError("TradeCandidate.plan_id must match TradingPlan.id")
    if trade_candidate.setup_decision_id != setup_decision.id:
        raise ValueError("TradeCandidate.setup_decision_id must match SetupDecision.id")
    if risk_decision.candidate_id != trade_candidate.id:
        raise ValueError("RiskDecision.candidate_id must match TradeCandidate.id")
    if order_intent.candidate_id != trade_candidate.id:
        raise ValueError("OrderIntent.candidate_id must match TradeCandidate.id")
    if order_intent.risk_decision_id != risk_decision.id:
        raise ValueError("OrderIntent.risk_decision_id must match RiskDecision.id")
    if position_state.order_intent_id != order_intent.id:
        raise ValueError("PositionState.order_intent_id must match OrderIntent.id")


def _replace_position_state(
    position_state: PositionState,
    **updates: Any,
) -> PositionState:
    payload = position_state.model_dump()
    payload.update(updates)
    return PositionState(**payload)


def _merge_events(
    position_state: PositionState,
    lifecycle_events: list[EntityRef] | None,
) -> list[EntityRef]:
    events = list(position_state.lifecycle_events)
    for event in list(lifecycle_events or []):
        if event not in events:
            events.append(event)
    return events


def _execution_lifecycle_events(
    execution_report: ExecutionReport,
    lifecycle_events: list[EntityRef] | None,
) -> list[EntityRef]:
    events = list(lifecycle_events or [])
    if execution_report.ref not in events:
        events.append(execution_report.ref)
    return events


__all__ = [
    "apply_execution_report_to_position_state",
    "build_position_state_from_execution_report",
    "build_position_state_from_execution_reports",
    "build_position_state_from_order_intent",
    "build_trade_review_skeleton",
    "mark_position_cancelled",
    "mark_position_closed",
    "mark_position_invalidated",
    "mark_position_open",
    "mark_position_partial",
    "mark_position_submitted",
]
