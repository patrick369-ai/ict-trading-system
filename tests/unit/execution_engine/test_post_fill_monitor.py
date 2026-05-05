"""Unit tests for ``PostFillBarStepMonitor`` (M2 §6.5.2)."""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest

from ict_trader.data_pipeline.models import Candle, Timeframe
from ict_trader.execution_engine import (
    ExecutionExitReason,
    ExecutionIntentPhase,
    ExecutionReportStatus,
    ExecutionSource,
    OpenPositionView,
    PostFillBarStepMonitor,
    PostFillMonitorConfig,
)
from ict_trader.market_structure.models import EntityRef
from ict_trader.order_engine.models import (
    OrderIntent,
    OrderIntentStatus,
    OrderSide,
    OrderType,
)
from ict_trader.risk_engine.models import RiskDecision, RiskDecisionStatus
from ict_trader.trade_manager.models import PositionState, PositionStatus

_NY = ZoneInfo("America/New_York")
_SYMBOL = "MNQ"
_T0 = datetime(2026, 5, 5, 14, 0, tzinfo=UTC)


def _candle(
    *,
    high: Decimal,
    low: Decimal,
    close: Decimal,
    ts_utc: datetime | None = None,
    is_closed: bool = True,
) -> Candle:
    return Candle(
        symbol=_SYMBOL,
        timeframe=Timeframe.M1,
        ts_utc=ts_utc or _T0,
        open=close,
        high=high,
        low=low,
        close=close,
        is_closed=is_closed,
    )


def _order_intent(
    *,
    side: OrderSide = OrderSide.BUY,
    quantity: Decimal = Decimal("4"),
    entry_price: Decimal = Decimal("100"),
    stop_price: Decimal = Decimal("95"),
    target_prices: list[Decimal] | None = None,
    intent_id_seed: int | None = None,
) -> OrderIntent:
    targets = (
        target_prices
        if target_prices is not None
        else [Decimal("110"), Decimal("120")]
    )
    risk_decision_id = uuid4()
    payload = {
        "candidate_id": uuid4(),
        "risk_decision_id": risk_decision_id,
        "symbol": _SYMBOL,
        "side": side,
        "order_type": OrderType.LIMIT,
        "quantity": quantity,
        "entry_price": entry_price,
        "stop_price": stop_price,
        "target_prices": targets,
        "time_in_force": "DAY",
        "status": OrderIntentStatus.READY,
        "created_at": _T0,
    }
    if intent_id_seed is not None:
        from uuid import NAMESPACE_URL, uuid5

        payload["id"] = uuid5(NAMESPACE_URL, f"intent:{intent_id_seed}")
    return OrderIntent(**payload)


def _risk_decision(order_intent: OrderIntent) -> RiskDecision:
    return RiskDecision(
        id=order_intent.risk_decision_id,
        candidate_id=order_intent.candidate_id,
        status=RiskDecisionStatus.APPROVED,
        decided_at=_T0,
        position_size=order_intent.quantity,
        account_risk_pct=Decimal("1"),
        max_loss_amount=Decimal("100"),
    )


def _open_position_state(order_intent: OrderIntent) -> PositionState:
    return PositionState(
        order_intent_id=order_intent.id,
        symbol=order_intent.symbol,
        status=PositionStatus.OPEN,
        opened_at=_T0,
        avg_entry_price=order_intent.entry_price,
    )


def _view(
    *,
    order_intent: OrderIntent | None = None,
    position_state: PositionState | None = None,
    entry_filled_quantity: Decimal | None = None,
    exit_filled_total: Decimal = Decimal("0"),
    tp1_partial_filled: bool = False,
    trailing_active: bool = False,
) -> OpenPositionView:
    order = order_intent or _order_intent()
    risk = _risk_decision(order)
    state = position_state or _open_position_state(order)
    qty = entry_filled_quantity if entry_filled_quantity is not None else order.quantity
    return OpenPositionView(
        order_intent=order,
        risk_decision=risk,
        position_state=state,
        entry_filled_quantity=qty,
        exit_filled_total=exit_filled_total,
        tp1_partial_filled=tp1_partial_filled,
        trailing_active=trailing_active,
    )


# --------------------------------------------------------------------------- #
# Trigger priority matrix (§6.5.2.4)
# --------------------------------------------------------------------------- #


def test_sl_hit_only_emits_sl_filled_report() -> None:
    monitor = PostFillBarStepMonitor()
    view = _view()
    bar = _candle(high=Decimal("99"), low=Decimal("94"), close=Decimal("95"))

    reports = monitor.evaluate(bar, [view])

    assert len(reports) == 1
    sl = reports[0]
    assert sl.intent_phase == ExecutionIntentPhase.EXIT
    assert sl.exit_reason == ExecutionExitReason.SL_HIT
    assert sl.status == ExecutionReportStatus.FILLED
    assert sl.avg_fill_price == Decimal("95")
    assert sl.filled_quantity == view.entry_filled_quantity
    assert sl.triggered_by is not None
    assert sl.triggered_by.kind == "candle"
    assert sl.triggered_by.context == "market_data"
    assert sl.filled_at == bar.ts_utc + timedelta(seconds=bar.timeframe.seconds())
    assert sl.source == ExecutionSource.PAPER_SIM


def test_same_bar_sl_and_tp_emits_only_sl_conservative_pessimistic() -> None:
    monitor = PostFillBarStepMonitor()
    view = _view()
    # Wide bar: high reaches TP2, low reaches SL.
    bar = _candle(high=Decimal("125"), low=Decimal("90"), close=Decimal("100"))

    reports = monitor.evaluate(bar, [view])

    assert len(reports) == 1
    assert reports[0].exit_reason == ExecutionExitReason.SL_HIT


def test_tp1_then_tp2_same_bar_emits_partial_then_final() -> None:
    monitor = PostFillBarStepMonitor()
    view = _view()
    # No SL hit; bar reaches both TP1 and TP2.
    bar = _candle(high=Decimal("125"), low=Decimal("99"), close=Decimal("122"))

    reports = monitor.evaluate(bar, [view])

    assert [r.exit_reason for r in reports] == [
        ExecutionExitReason.TP1_HIT,
        ExecutionExitReason.TP2_HIT,
    ]
    tp1, tp2 = reports
    assert tp1.status == ExecutionReportStatus.PARTIALLY_FILLED
    assert tp1.filled_quantity == Decimal("2")
    assert tp1.avg_fill_price == Decimal("110")
    assert tp2.status == ExecutionReportStatus.FILLED
    assert tp2.filled_quantity == Decimal("2")
    assert tp2.avg_fill_price == Decimal("120")
    # cumulative exits equal entry filled total
    assert tp1.filled_quantity + tp2.filled_quantity == view.entry_filled_quantity


def test_tp1_only_does_not_fire_again_after_partial() -> None:
    monitor = PostFillBarStepMonitor()
    view = _view(
        position_state=PositionState(
            order_intent_id=uuid4(),  # placeholder; replaced via factory below
            symbol=_SYMBOL,
            status=PositionStatus.PARTIAL,
            opened_at=_T0,
            avg_entry_price=Decimal("100"),
        ),
        tp1_partial_filled=True,
        exit_filled_total=Decimal("2"),
    )
    # need to align position.order_intent_id with view.order_intent.id
    view = OpenPositionView(
        order_intent=view.order_intent,
        risk_decision=view.risk_decision,
        position_state=PositionState(
            order_intent_id=view.order_intent.id,
            symbol=_SYMBOL,
            status=PositionStatus.PARTIAL,
            opened_at=_T0,
            avg_entry_price=Decimal("100"),
        ),
        entry_filled_quantity=Decimal("4"),
        exit_filled_total=Decimal("2"),
        tp1_partial_filled=True,
    )
    bar = _candle(high=Decimal("115"), low=Decimal("99"), close=Decimal("113"))

    reports = monitor.evaluate(bar, [view])
    # TP2 not hit on this bar (high=115 < tp2=120); TP1 cannot re-fire.
    assert reports == []


def test_eod_force_close_at_or_after_1555_ny() -> None:
    monitor = PostFillBarStepMonitor()
    eod_ny = datetime(2026, 5, 5, 15, 55, tzinfo=_NY)
    bar_ts = eod_ny.astimezone(UTC)
    bar = _candle(
        high=Decimal("105"),
        low=Decimal("98"),
        close=Decimal("101"),
        ts_utc=bar_ts,
    )
    view = _view()

    reports = monitor.evaluate(bar, [view])

    assert len(reports) == 1
    eod = reports[0]
    assert eod.exit_reason == ExecutionExitReason.EOD_FORCE_CLOSE
    assert eod.status == ExecutionReportStatus.FILLED
    assert eod.avg_fill_price == bar.close
    assert eod.filled_quantity == view.entry_filled_quantity


def test_tp1_then_eod_same_bar_emits_partial_then_final() -> None:
    monitor = PostFillBarStepMonitor()
    eod_ny = datetime(2026, 5, 5, 15, 55, tzinfo=_NY)
    bar_ts = eod_ny.astimezone(UTC)
    bar = _candle(
        high=Decimal("113"),
        low=Decimal("99"),
        close=Decimal("112"),
        ts_utc=bar_ts,
    )
    view = _view()

    reports = monitor.evaluate(bar, [view])

    assert [r.exit_reason for r in reports] == [
        ExecutionExitReason.TP1_HIT,
        ExecutionExitReason.EOD_FORCE_CLOSE,
    ]
    assert reports[0].status == ExecutionReportStatus.PARTIALLY_FILLED
    assert reports[1].status == ExecutionReportStatus.FILLED
    # EOD uses bar.close, not target price.
    assert reports[1].avg_fill_price == bar.close


def test_short_position_sl_hit_uses_high_envelope() -> None:
    monitor = PostFillBarStepMonitor()
    short_order = _order_intent(
        side=OrderSide.SELL,
        entry_price=Decimal("100"),
        stop_price=Decimal("105"),
        target_prices=[Decimal("90"), Decimal("80")],
    )
    view = _view(order_intent=short_order)
    bar = _candle(high=Decimal("106"), low=Decimal("99"), close=Decimal("104"))

    reports = monitor.evaluate(bar, [view])

    assert len(reports) == 1
    assert reports[0].exit_reason == ExecutionExitReason.SL_HIT
    assert reports[0].avg_fill_price == short_order.stop_price


def test_short_position_tp1_then_tp2_same_bar() -> None:
    monitor = PostFillBarStepMonitor()
    short_order = _order_intent(
        side=OrderSide.SELL,
        entry_price=Decimal("100"),
        stop_price=Decimal("105"),
        target_prices=[Decimal("90"), Decimal("80")],
    )
    view = _view(order_intent=short_order)
    bar = _candle(high=Decimal("101"), low=Decimal("78"), close=Decimal("82"))

    reports = monitor.evaluate(bar, [view])

    assert [r.exit_reason for r in reports] == [
        ExecutionExitReason.TP1_HIT,
        ExecutionExitReason.TP2_HIT,
    ]


def test_cross_position_order_is_uuid_ascending() -> None:
    monitor = PostFillBarStepMonitor()
    order_a = _order_intent(intent_id_seed=1)
    order_b = _order_intent(intent_id_seed=2)
    view_a = _view(order_intent=order_a)
    view_b = _view(order_intent=order_b)
    bar = _candle(high=Decimal("99"), low=Decimal("94"), close=Decimal("95"))

    # Pass in reverse order; monitor must sort by OrderIntent.id ascending.
    reports = monitor.evaluate(bar, [view_b, view_a])

    expected_first, expected_second = sorted(
        [order_a.id, order_b.id]
    )
    assert reports[0].order_intent_id == expected_first
    assert reports[1].order_intent_id == expected_second


# --------------------------------------------------------------------------- #
# Fail-closed matrix (§6.5.2.5)
# --------------------------------------------------------------------------- #


def test_open_bar_raises() -> None:
    monitor = PostFillBarStepMonitor()
    view = _view()
    bar = _candle(
        high=Decimal("105"), low=Decimal("99"), close=Decimal("101"), is_closed=False
    )
    with pytest.raises(ValueError, match="is_closed"):
        monitor.evaluate(bar, [view])


def test_naive_ts_utc_raises() -> None:
    monitor = PostFillBarStepMonitor()
    view = _view()
    bad_ts = datetime(2026, 5, 5, 14, 0)  # naive
    bar = Candle(
        symbol=_SYMBOL,
        timeframe=Timeframe.M1,
        ts_utc=bad_ts,
        open=Decimal("100"),
        high=Decimal("105"),
        low=Decimal("99"),
        close=Decimal("101"),
    )
    with pytest.raises(ValueError, match="timezone-aware"):
        monitor.evaluate(bar, [view])


def test_high_below_low_raises() -> None:
    monitor = PostFillBarStepMonitor()
    view = _view()
    bar = Candle(
        symbol=_SYMBOL,
        timeframe=Timeframe.M1,
        ts_utc=_T0,
        open=Decimal("100"),
        high=Decimal("99"),
        low=Decimal("105"),
        close=Decimal("100"),
    )
    with pytest.raises(ValueError, match=r"Candle\.high"):
        monitor.evaluate(bar, [view])


def test_view_status_must_be_open_or_partial() -> None:
    monitor = PostFillBarStepMonitor()
    order = _order_intent()
    closed_state = PositionState(
        order_intent_id=order.id,
        symbol=order.symbol,
        status=PositionStatus.CLOSED,
        opened_at=_T0,
        closed_at=_T0 + timedelta(minutes=1),
        avg_entry_price=order.entry_price,
        realized_pnl=Decimal("0"),
    )
    view = OpenPositionView(
        order_intent=order,
        risk_decision=_risk_decision(order),
        position_state=closed_state,
        entry_filled_quantity=order.quantity,
    )
    bar = _candle(high=Decimal("105"), low=Decimal("99"), close=Decimal("100"))

    with pytest.raises(ValueError, match="open/partial"):
        monitor.evaluate(bar, [view])


def test_symbol_mismatch_raises() -> None:
    monitor = PostFillBarStepMonitor()
    view = _view()
    bar = Candle(
        symbol="ES",
        timeframe=Timeframe.M1,
        ts_utc=_T0,
        open=Decimal("100"),
        high=Decimal("105"),
        low=Decimal("99"),
        close=Decimal("100"),
    )
    with pytest.raises(ValueError, match="symbol"):
        monitor.evaluate(bar, [view])


def test_trailing_active_view_raises() -> None:
    monitor = PostFillBarStepMonitor()
    view = _view(trailing_active=True)
    bar = _candle(high=Decimal("105"), low=Decimal("99"), close=Decimal("100"))

    with pytest.raises(ValueError, match="trailing"):
        monitor.evaluate(bar, [view])


def test_cumulative_exit_exceeding_entry_raises() -> None:
    monitor = PostFillBarStepMonitor()
    order = _order_intent(quantity=Decimal("4"))
    view = OpenPositionView(
        order_intent=order,
        risk_decision=_risk_decision(order),
        position_state=PositionState(
            order_intent_id=order.id,
            symbol=order.symbol,
            status=PositionStatus.PARTIAL,
            opened_at=_T0,
            avg_entry_price=order.entry_price,
        ),
        entry_filled_quantity=Decimal("4"),
        exit_filled_total=Decimal("4"),  # nothing left
        tp1_partial_filled=True,
    )
    bar = _candle(high=Decimal("99"), low=Decimal("94"), close=Decimal("95"))

    with pytest.raises(ValueError, match="remaining quantity must be positive"):
        monitor.evaluate(bar, [view])


def test_broker_source_monitor_raises_on_evaluate() -> None:
    monitor = PostFillBarStepMonitor(source=ExecutionSource.BROKER)
    view = _view()
    bar = _candle(high=Decimal("99"), low=Decimal("94"), close=Decimal("95"))

    with pytest.raises(ValueError, match="broker"):
        monitor.evaluate(bar, [view])


def test_eod_uses_configurable_time_after_threshold() -> None:
    config = PostFillMonitorConfig(eod_close_time_ny=time(16, 0))
    monitor = PostFillBarStepMonitor(config=config)
    eod_ny = datetime(2026, 5, 5, 16, 0, tzinfo=_NY)
    bar = _candle(
        high=Decimal("105"),
        low=Decimal("99"),
        close=Decimal("101"),
        ts_utc=eod_ny.astimezone(UTC),
    )
    view = _view()

    reports = monitor.evaluate(bar, [view])
    assert len(reports) == 1
    assert reports[0].exit_reason == ExecutionExitReason.EOD_FORCE_CLOSE


def test_quiet_bar_emits_no_report() -> None:
    monitor = PostFillBarStepMonitor()
    view = _view()
    bar = _candle(high=Decimal("104"), low=Decimal("98"), close=Decimal("103"))

    reports = monitor.evaluate(bar, [view])

    assert reports == []


def test_raw_ref_passed_through_to_exit_reports() -> None:
    monitor = PostFillBarStepMonitor()
    view = _view()
    bar = _candle(high=Decimal("99"), low=Decimal("94"), close=Decimal("95"))
    candle_series_ref = EntityRef(
        kind="candle_series", id=uuid4(), context="market_data"
    )

    reports = monitor.evaluate(bar, [view], raw_ref=candle_series_ref)

    assert reports[0].raw_ref == candle_series_ref


def test_tp1_partial_floors_to_zero_when_one_contract() -> None:
    monitor = PostFillBarStepMonitor()
    order = _order_intent(quantity=Decimal("1"))
    view = _view(order_intent=order, entry_filled_quantity=Decimal("1"))
    bar = _candle(high=Decimal("113"), low=Decimal("99"), close=Decimal("112"))

    reports = monitor.evaluate(bar, [view])

    # 1 * 0.5 floored to 0 → no TP1 partial; TP2 not hit (high=113 < 120) → no exit.
    assert reports == []
