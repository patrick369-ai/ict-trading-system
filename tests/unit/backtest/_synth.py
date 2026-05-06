"""Synthetic ``M1BarDrivenCandleResult`` builder for backtest aggregator tests.

This helper does NOT recreate business logic — it just mints contract-valid
audit envelopes the aggregator can consume. Real-runner integration coverage
lives in ``test_smoke_run.py``.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

from ict_trader.core import SetupModel
from ict_trader.data_pipeline.models import Candle, Timeframe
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
from ict_trader.replay.observability import build_replay_audit_summary
from ict_trader.replay.runner import M1BarDrivenCandleResult
from ict_trader.risk_engine.models import RiskDecision, RiskDecisionStatus
from ict_trader.trade_manager.models import PositionState, PositionStatus


def make_candle(
    *,
    ts_utc: datetime,
    symbol: str = "MNQ",
    timeframe: Timeframe = Timeframe.M1,
    price: Decimal = Decimal("18400.00"),
) -> Candle:
    return Candle(
        symbol=symbol,
        timeframe=timeframe,
        ts_utc=ts_utc,
        open=price,
        high=price + Decimal("1"),
        low=price - Decimal("1"),
        close=price,
        volume=Decimal("100"),
    )


def make_order_intent(
    *,
    side: OrderSide = OrderSide.BUY,
    quantity: Decimal = Decimal("1"),
    entry_price: Decimal = Decimal("18400.00"),
    stop_price: Decimal = Decimal("18395.00"),
    target_prices: list[Decimal] | None = None,
    created_at: datetime,
    candidate_id: UUID | None = None,
    risk_decision_id: UUID | None = None,
    symbol: str = "MNQ",
) -> OrderIntent:
    return OrderIntent(
        candidate_id=candidate_id or uuid4(),
        risk_decision_id=risk_decision_id or uuid4(),
        symbol=symbol,
        side=side,
        order_type=OrderType.LIMIT,
        quantity=quantity,
        entry_price=entry_price,
        stop_price=stop_price,
        target_prices=target_prices or [Decimal("18410.00"), Decimal("18420.00")],
        time_in_force="day",
        status=OrderIntentStatus.READY,
        created_at=created_at,
    )


def make_risk_decision(
    *,
    candidate_id: UUID,
    decided_at: datetime,
    max_loss_amount: Decimal = Decimal("100"),
    position_size: Decimal = Decimal("1"),
    account_risk_pct: Decimal = Decimal("0.5"),
) -> RiskDecision:
    return RiskDecision(
        candidate_id=candidate_id,
        status=RiskDecisionStatus.APPROVED,
        decided_at=decided_at,
        position_size=position_size,
        account_risk_pct=account_risk_pct,
        max_loss_amount=max_loss_amount,
    )


def make_execution_report(
    *,
    order_intent: OrderIntent,
    status: ExecutionReportStatus,
    reported_at: datetime,
    filled_at: datetime | None,
    avg_fill_price: Decimal | None,
    filled_quantity: Decimal | None,
    intent_phase: ExecutionIntentPhase = ExecutionIntentPhase.ENTRY,
    exit_reason: ExecutionExitReason | None = None,
    triggered_by: EntityRef | None = None,
) -> ExecutionReport:
    return ExecutionReport(
        order_intent_id=order_intent.id,
        symbol=order_intent.symbol,
        side=order_intent.side,
        status=status,
        source=ExecutionSource.PAPER_SIM,
        reported_at=reported_at,
        filled_at=filled_at,
        avg_fill_price=avg_fill_price,
        filled_quantity=filled_quantity,
        intent_phase=intent_phase,
        exit_reason=exit_reason,
        triggered_by=triggered_by,
    )


def make_closed_position(
    *,
    order_intent: OrderIntent,
    opened_at: datetime,
    closed_at: datetime,
    avg_entry_price: Decimal,
    realized_pnl: Decimal,
) -> PositionState:
    return PositionState(
        order_intent_id=order_intent.id,
        symbol=order_intent.symbol,
        status=PositionStatus.CLOSED,
        opened_at=opened_at,
        closed_at=closed_at,
        avg_entry_price=avg_entry_price,
        realized_pnl=realized_pnl,
    )


def build_trade_result(
    *,
    setup_model: SetupModel,
    side: OrderSide,
    entry_ts: datetime,
    exit_ts: datetime,
    entry_price: Decimal,
    exit_price: Decimal,
    quantity: Decimal,
    realized_pnl: Decimal,
    max_loss_amount: Decimal,
    exit_reason: ExecutionExitReason,
    target_prices: list[Decimal] | None = None,
    stop_price: Decimal | None = None,
) -> M1BarDrivenCandleResult:
    """Mint a closed-trade per-bar result envelope.

    The envelope omits snapshot/plan/setup/candidate/review skeletons that the
    aggregator never inspects. ``audit_summary`` is built via the same public
    helper the runner uses, so the fixture stays contract-aligned.
    """

    intent = make_order_intent(
        side=side,
        quantity=quantity,
        entry_price=entry_price,
        stop_price=stop_price or (entry_price - Decimal("5") if side == OrderSide.BUY else entry_price + Decimal("5")),
        target_prices=target_prices,
        created_at=entry_ts,
    )
    risk = make_risk_decision(
        candidate_id=intent.candidate_id,
        decided_at=entry_ts,
        max_loss_amount=max_loss_amount,
        position_size=quantity,
    )
    intent = intent.model_copy(update={"risk_decision_id": risk.id})

    entry_report = make_execution_report(
        order_intent=intent,
        status=ExecutionReportStatus.FILLED,
        reported_at=entry_ts,
        filled_at=entry_ts,
        avg_fill_price=entry_price,
        filled_quantity=quantity,
        intent_phase=ExecutionIntentPhase.ENTRY,
    )
    exit_candle_ref = EntityRef(kind="candle", id=uuid4(), context="market_data")
    exit_report = make_execution_report(
        order_intent=intent,
        status=ExecutionReportStatus.FILLED,
        reported_at=exit_ts,
        filled_at=exit_ts,
        avg_fill_price=exit_price,
        filled_quantity=quantity,
        intent_phase=ExecutionIntentPhase.EXIT,
        exit_reason=exit_reason,
        triggered_by=exit_candle_ref,
    )

    closed_state = make_closed_position(
        order_intent=intent,
        opened_at=entry_ts,
        closed_at=exit_ts,
        avg_entry_price=entry_price,
        realized_pnl=realized_pnl,
    )

    candle = make_candle(ts_utc=exit_ts - timedelta(minutes=1))
    audit = build_replay_audit_summary(
        replay_source_id="synth",
        replay_scenario_id="synth-trade",
        replay_source_path="memory",
        setup_model=setup_model,
        execution_report=entry_report,
        order_intent=intent,
        risk_decision=risk,
    )

    return M1BarDrivenCandleResult(
        processed_candle=candle,
        setup_model=setup_model,
        order_intent=intent,
        risk_decision=risk,
        execution_report=entry_report,
        audit_summary=audit,
        exit_execution_reports=(exit_report,),
        post_fill_position_states=(closed_state,),
    )


__all__ = [
    "build_trade_result",
    "make_candle",
    "make_closed_position",
    "make_execution_report",
    "make_order_intent",
    "make_risk_decision",
]
