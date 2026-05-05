"""M1 paper-sim post-fill bar-step monitor acceptance gate.

Covers ``docs/m1/contracts.md`` §6.5.2 (PostFillBarStepMonitor) and §7.1.1
(post-fill PositionState transitions). The gate feeds closed M1 bars through
``M1BarDrivenRunner.run`` so each scenario walks the full
``entry → ExecutionReport → PositionState(open/partial)`` chain into the
post-fill monitor, asserts the exit ``ExecutionReport.exit_reason`` /
``triggered_by`` / ``filled_quantity`` / ``avg_fill_price`` payload, and
verifies the post-fill ``PositionState`` transition + cumulative
``realized_pnl``. Fail-closed assertions verify the runner's
``[data]`` / ``[position]`` failure-stage skip-reason wiring and the
monitor's §6.5.2.5 invariants.

Run with:
    pytest tests/acceptance/test_m1_post_fill_bar_step_monitor_gate.py
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import NoReturn
from uuid import NAMESPACE_URL, uuid4, uuid5

import pytest

# isort: off
# Keep planning.flow before order/execution/risk modules; package imports currently have a cycle.
from ict_trader.data_pipeline.models import Candle
from ict_trader.execution_engine import (
    ExecutionExitReason,
    ExecutionIntentPhase,
    ExecutionReport,
    ExecutionReportStatus,
    ExecutionSource,
    OpenPositionView,
    PostFillBarStepMonitor,
)
from ict_trader.order_engine.models import (
    OrderIntent,
    OrderIntentStatus,
    OrderSide,
    OrderType,
)
from ict_trader.replay.observability import ReplayStage
from ict_trader.replay.runner import M1BarDrivenCandleResult, M1BarDrivenRunner
from ict_trader.risk_engine.models import RiskDecision, RiskDecisionStatus
from ict_trader.trade_manager.models import PositionState, PositionStatus

from tests.fixtures.m1_post_fill_replay import (
    FixedPostFillFlowRunner,
    POST_FILL_BASE_TIMEFRAME,
    POST_FILL_SYMBOL,
    PostFillEntryPlan,
    build_post_fill_runner,
    eod_force_close_bars,
    is_closed_false_after_entry_bars,
    make_dol_event,
    malformed_envelope_bars,
    post_fill_bar,
    same_bar_sl_and_tp_envelope_bars,
    sl_hit_bars,
    tp1_then_sl_trim_bars,
    tp1_then_tp2_bars,
)
# isort: on

# MNQ default ``$2`` per-point multiplier mirrored from
# ``trade_manager.lifecycle._DEFAULT_POINT_VALUE_MNQ``. The post-fill monitor
# does not own the multiplier; the lifecycle helper does.
_MNQ_POINT_VALUE = Decimal("2")


# ---------------------------------------------------------------------------
# §6.5.2.4 priority matrix scenarios via M1BarDrivenRunner.run
# ---------------------------------------------------------------------------


def test_post_fill_bullish_sl_hit_closes_position_with_negative_pnl() -> None:
    """SL hit on the bar after entry → CLOSED, realized_pnl < 0."""

    plan = PostFillEntryPlan()
    runner, flow = _runner_for("bullish-sl-hit", plan)
    bars = sl_hit_bars()

    run_result = runner.run(bars)
    bar0, bar1 = run_result.results

    _require_entry_bar(bar0, plan, flow.order_intent)
    _require_no_exits(bar0)

    _require_no_new_entry(bar1)
    sl = _require_single_exit(bar1, ExecutionExitReason.SL_HIT)
    _require_exit_payload(
        sl,
        flow.order_intent,
        expected_status=ExecutionReportStatus.FILLED,
        expected_quantity=plan.quantity,
        expected_price=plan.stop_price,
        expected_bar=bars[1],
    )
    _require_post_fill_position(
        _post_fill_position(bar1, index=0),
        flow.order_intent,
        expected_status=PositionStatus.CLOSED,
        expected_realized_pnl=_pnl(plan.side, plan.entry_price, plan.stop_price, plan.quantity),
        expected_closed_at=_bar_close_at(bars[1]),
    )


def test_post_fill_bullish_tp1_then_tp2_closes_position_with_summed_pnl() -> None:
    """Bar 1 TP1 partial → PARTIAL; bar 2 TP2 full close → CLOSED.

    Validates §6.5.2.4 priority order plus §7.1.1 PARTIAL→CLOSED transition
    and the summed deterministic ``realized_pnl`` formula.
    """

    plan = PostFillEntryPlan()
    runner, flow = _runner_for("bullish-tp1-tp2", plan)
    bars = tp1_then_tp2_bars()

    run_result = runner.run(bars)
    bar0, bar1, bar2 = run_result.results

    _require_entry_bar(bar0, plan, flow.order_intent)
    _require_no_exits(bar0)

    tp1 = _require_single_exit(bar1, ExecutionExitReason.TP1_HIT)
    tp1_qty = Decimal("2")  # 50% of quantity=4, floored to whole contracts
    _require_exit_payload(
        tp1,
        flow.order_intent,
        expected_status=ExecutionReportStatus.PARTIALLY_FILLED,
        expected_quantity=tp1_qty,
        expected_price=plan.target_prices[0],
        expected_bar=bars[1],
    )
    pnl_after_tp1 = _pnl(plan.side, plan.entry_price, plan.target_prices[0], tp1_qty)
    _require_post_fill_position(
        _post_fill_position(bar1, index=0),
        flow.order_intent,
        expected_status=PositionStatus.PARTIAL,
        expected_realized_pnl=pnl_after_tp1,
        expected_closed_at=None,
    )

    tp2 = _require_single_exit(bar2, ExecutionExitReason.TP2_HIT)
    tp2_qty = plan.quantity - tp1_qty
    _require_exit_payload(
        tp2,
        flow.order_intent,
        expected_status=ExecutionReportStatus.FILLED,
        expected_quantity=tp2_qty,
        expected_price=plan.target_prices[1],
        expected_bar=bars[2],
    )
    pnl_total = pnl_after_tp1 + _pnl(plan.side, plan.entry_price, plan.target_prices[1], tp2_qty)
    closed = _post_fill_position(bar2, index=0)
    _require_post_fill_position(
        closed,
        flow.order_intent,
        expected_status=PositionStatus.CLOSED,
        expected_realized_pnl=pnl_total,
        expected_closed_at=_bar_close_at(bars[2]),
    )
    # _require_post_fill_position raises via _fail when closed is None, so the
    # narrowing assert below is purely a static-typing aid.
    assert closed is not None

    # §7.1.1 invariant: lifecycle_events ordered by reported_at ascending,
    # tp1 before tp2 — and both exit refs trace into the closed PositionState.
    exit_refs = [ref for ref in closed.lifecycle_events if ref in {tp1.ref, tp2.ref}]
    assert exit_refs == [tp1.ref, tp2.ref], (
        f"[review] lifecycle_events must keep tp1 before tp2: {exit_refs}"
    )


def test_post_fill_bullish_tp1_then_sl_trim_closes_remainder() -> None:
    """Bar 1 TP1 partial; bar 2 dives below SL → SL trims remainder → CLOSED."""

    plan = PostFillEntryPlan()
    runner, flow = _runner_for("bullish-tp1-sl-trim", plan)
    bars = tp1_then_sl_trim_bars()

    run_result = runner.run(bars)
    bar0, bar1, bar2 = run_result.results

    _require_entry_bar(bar0, plan, flow.order_intent)
    _require_no_exits(bar0)

    tp1 = _require_single_exit(bar1, ExecutionExitReason.TP1_HIT)
    tp1_qty = Decimal("2")
    _require_exit_payload(
        tp1,
        flow.order_intent,
        expected_status=ExecutionReportStatus.PARTIALLY_FILLED,
        expected_quantity=tp1_qty,
        expected_price=plan.target_prices[0],
        expected_bar=bars[1],
    )

    sl = _require_single_exit(bar2, ExecutionExitReason.SL_HIT)
    sl_qty = plan.quantity - tp1_qty
    _require_exit_payload(
        sl,
        flow.order_intent,
        expected_status=ExecutionReportStatus.FILLED,
        expected_quantity=sl_qty,
        expected_price=plan.stop_price,
        expected_bar=bars[2],
    )
    pnl_total = _pnl(plan.side, plan.entry_price, plan.target_prices[0], tp1_qty) + _pnl(
        plan.side, plan.entry_price, plan.stop_price, sl_qty
    )
    _require_post_fill_position(
        _post_fill_position(bar2, index=0),
        flow.order_intent,
        expected_status=PositionStatus.CLOSED,
        expected_realized_pnl=pnl_total,
        expected_closed_at=_bar_close_at(bars[2]),
    )


def test_post_fill_eod_force_close_uses_bar_close_price() -> None:
    """No SL/TP hit → ``eod_force_close`` at NY 15:55 ET uses ``bar.close``."""

    plan = PostFillEntryPlan()
    runner, flow = _runner_for("bullish-eod", plan)
    bars = eod_force_close_bars()

    run_result = runner.run(bars)
    bar0, bar1 = run_result.results

    _require_entry_bar(bar0, plan, flow.order_intent)
    _require_no_exits(bar0)

    eod = _require_single_exit(bar1, ExecutionExitReason.EOD_FORCE_CLOSE)
    _require_exit_payload(
        eod,
        flow.order_intent,
        expected_status=ExecutionReportStatus.FILLED,
        expected_quantity=plan.quantity,
        expected_price=bars[1].close,  # §6.5.2.6 — EOD exit uses bar.close
        expected_bar=bars[1],
    )
    _require_post_fill_position(
        _post_fill_position(bar1, index=0),
        flow.order_intent,
        expected_status=PositionStatus.CLOSED,
        expected_realized_pnl=_pnl(plan.side, plan.entry_price, bars[1].close, plan.quantity),
        expected_closed_at=_bar_close_at(bars[1]),
    )


def test_post_fill_same_bar_sl_and_tp_envelope_picks_sl_first() -> None:
    """Same-bar SL+TP envelope → conservative-pessimistic = SL fires, TP1 ignored."""

    plan = PostFillEntryPlan()
    runner, flow = _runner_for("bullish-same-bar-sl-tp", plan)
    bars = same_bar_sl_and_tp_envelope_bars()

    run_result = runner.run(bars)
    bar0, bar1 = run_result.results

    _require_entry_bar(bar0, plan, flow.order_intent)
    _require_no_exits(bar0)

    # The bar's high (112) reaches TP1=110 AND its low (94) breaches SL=95.
    # §6.5.2.4 locks SL ahead of TP1 same-bar → exactly one exit, sl_hit.
    assert len(bar1.exit_execution_reports) == 1, (
        f"[execution] same-bar SL+TP envelope must produce exactly one exit, "
        f"got {len(bar1.exit_execution_reports)}"
    )
    sl = _require_single_exit(bar1, ExecutionExitReason.SL_HIT)
    _require_exit_payload(
        sl,
        flow.order_intent,
        expected_status=ExecutionReportStatus.FILLED,
        expected_quantity=plan.quantity,
        expected_price=plan.stop_price,
        expected_bar=bars[1],
    )
    _require_post_fill_position(
        _post_fill_position(bar1, index=0),
        flow.order_intent,
        expected_status=PositionStatus.CLOSED,
        expected_realized_pnl=_pnl(plan.side, plan.entry_price, plan.stop_price, plan.quantity),
        expected_closed_at=_bar_close_at(bars[1]),
    )


# ---------------------------------------------------------------------------
# §6.5.2.5 fail-closed scenarios — runner-level skip_reason routing
# ---------------------------------------------------------------------------


def test_post_fill_open_bar_after_entry_routes_to_data_failure_stage() -> None:
    """``Candle.is_closed=False`` post-entry → runner stops at ``[data]``.

    The runner rejects the open bar before the post-fill monitor runs;
    cross-bar ``OPEN`` state therefore stays in place for the next closed bar.
    """

    plan = PostFillEntryPlan()
    runner, flow = _runner_for("fail-closed-open-bar", plan)
    bars = is_closed_false_after_entry_bars()

    run_result = runner.run(bars)
    bar0, bar1 = run_result.results

    _require_entry_bar(bar0, plan, flow.order_intent)

    if bar1.failure_stage != ReplayStage.DATA:
        _fail("data", f"expected [data] failure_stage, got {bar1.failure_stage}")
    if bar1.skip_reason is None or not bar1.skip_reason.startswith("[data] "):
        _fail("data", f"missing [data] skip_reason prefix: {bar1.skip_reason}")
    if "Candle.is_closed is False" not in (bar1.skip_reason or ""):
        _fail("data", f"unexpected skip_reason text: {bar1.skip_reason}")
    # Open bar must not produce any exit and must not corrupt cross-bar state.
    if bar1.exit_execution_reports != ():
        _fail(
            "data",
            f"open bar must not emit exit reports: {bar1.exit_execution_reports}",
        )


def test_post_fill_malformed_high_low_envelope_routes_to_position_failure_stage() -> None:
    """``bar.high < bar.low`` → monitor raises → runner reports ``[position]``."""

    plan = PostFillEntryPlan()
    runner, flow = _runner_for("fail-closed-malformed-envelope", plan)
    bars = malformed_envelope_bars()

    run_result = runner.run(bars)
    bar0, bar1 = run_result.results

    _require_entry_bar(bar0, plan, flow.order_intent)

    if bar1.failure_stage != ReplayStage.POSITION:
        _fail("position", f"expected [position] failure_stage, got {bar1.failure_stage}")
    skip_reason = bar1.skip_reason or ""
    if not skip_reason.startswith("[position] "):
        _fail("position", f"missing [position] skip_reason prefix: {skip_reason}")
    if "post-fill monitor raised ValueError" not in skip_reason:
        _fail("position", f"missing post-fill monitor raise marker: {skip_reason}")
    if "cannot be less than" not in skip_reason:
        _fail("position", f"missing high/low envelope error text: {skip_reason}")
    if bar1.exit_execution_reports != ():
        _fail(
            "position",
            f"failed monitor evaluation must not emit exit reports: {bar1.exit_execution_reports}",
        )


# ---------------------------------------------------------------------------
# §6.5.2.5 fail-closed scenarios — direct PostFillBarStepMonitor.evaluate()
# ---------------------------------------------------------------------------


def test_post_fill_monitor_rejects_open_bar() -> None:
    """``Candle.is_closed=False`` directly into the monitor must raise."""

    monitor = PostFillBarStepMonitor()
    bar = Candle(
        symbol=POST_FILL_SYMBOL,
        timeframe=POST_FILL_BASE_TIMEFRAME,
        ts_utc=datetime(2026, 5, 5, 14, 1, tzinfo=UTC),
        open=Decimal("101"),
        high=Decimal("103"),
        low=Decimal("100"),
        close=Decimal("101"),
        is_closed=False,
    )
    view = _direct_open_position_view()

    with pytest.raises(ValueError, match="is_closed=True"):
        monitor.evaluate(bar, [view])


def test_post_fill_monitor_rejects_naive_ts_utc() -> None:
    """``bar.ts_utc`` must be timezone-aware UTC; naive datetimes raise."""

    monitor = PostFillBarStepMonitor()
    bar = Candle(
        symbol=POST_FILL_SYMBOL,
        timeframe=POST_FILL_BASE_TIMEFRAME,
        ts_utc=datetime(2026, 5, 5, 14, 1),  # naive — no tzinfo
        open=Decimal("101"),
        high=Decimal("103"),
        low=Decimal("100"),
        close=Decimal("101"),
        is_closed=True,
    )
    view = _direct_open_position_view()

    with pytest.raises(ValueError, match="timezone-aware"):
        monitor.evaluate(bar, [view])


def test_post_fill_monitor_rejects_symbol_mismatch() -> None:
    """``OrderIntent.symbol != bar.symbol`` raises (caller responsibility)."""

    monitor = PostFillBarStepMonitor()
    other_symbol_bar = Candle(
        symbol="MES",
        timeframe=POST_FILL_BASE_TIMEFRAME,
        ts_utc=datetime(2026, 5, 5, 14, 1, tzinfo=UTC),
        open=Decimal("101"),
        high=Decimal("103"),
        low=Decimal("100"),
        close=Decimal("101"),
        is_closed=True,
    )
    view = _direct_open_position_view()  # symbol=MNQ

    with pytest.raises(ValueError, match=r"must match Candle\.symbol"):
        monitor.evaluate(other_symbol_bar, [view])


def test_post_fill_monitor_rejects_closed_position_state() -> None:
    """Position already CLOSED → monitor refuses to advance further exits."""

    monitor = PostFillBarStepMonitor()
    bar = post_fill_bar(
        minutes=1,
        open_=Decimal("101"),
        high=Decimal("103"),
        low=Decimal("100"),
        close=Decimal("101"),
    )
    order, risk = _direct_order_and_risk()
    closed_state = PositionState(
        order_intent_id=order.id,
        symbol=order.symbol,
        status=PositionStatus.CLOSED,
        opened_at=datetime(2026, 5, 5, 14, 0, tzinfo=UTC),
        closed_at=datetime(2026, 5, 5, 14, 1, tzinfo=UTC),
        avg_entry_price=order.entry_price,
    )
    view = OpenPositionView(
        order_intent=order,
        risk_decision=risk,
        position_state=closed_state,
        entry_filled_quantity=order.quantity,
    )

    with pytest.raises(ValueError, match="open/partial PositionState"):
        monitor.evaluate(bar, [view])


def test_post_fill_monitor_rejects_overfilled_exit_view() -> None:
    """Cumulative ``exit_filled_total > entry_filled_quantity`` raises."""

    monitor = PostFillBarStepMonitor()
    bar = post_fill_bar(
        minutes=1,
        open_=Decimal("101"),
        high=Decimal("103"),
        low=Decimal("100"),
        close=Decimal("101"),
    )
    order, risk = _direct_order_and_risk()
    open_state = _direct_open_state(order)
    view = OpenPositionView(
        order_intent=order,
        risk_decision=risk,
        position_state=open_state,
        entry_filled_quantity=order.quantity,
        exit_filled_total=order.quantity + Decimal("1"),  # already over-filled
    )

    with pytest.raises(ValueError, match="cannot exceed entry_filled_quantity"):
        monitor.evaluate(bar, [view])


def test_post_fill_monitor_rejects_trailing_active_without_ccr() -> None:
    """``trailing_active=True`` is forbidden until a CCR adds the policy field."""

    monitor = PostFillBarStepMonitor()
    bar = post_fill_bar(
        minutes=1,
        open_=Decimal("101"),
        high=Decimal("103"),
        low=Decimal("100"),
        close=Decimal("101"),
    )
    order, risk = _direct_order_and_risk()
    view = OpenPositionView(
        order_intent=order,
        risk_decision=risk,
        position_state=_direct_open_state(order),
        entry_filled_quantity=order.quantity,
        trailing_active=True,
    )

    with pytest.raises(ValueError, match="trailing SL is disabled in M2"):
        monitor.evaluate(bar, [view])


def test_post_fill_monitor_rejects_high_below_low_envelope() -> None:
    """``bar.high < bar.low`` raises directly (the runner-level path is also covered)."""

    monitor = PostFillBarStepMonitor()
    bar = Candle(
        symbol=POST_FILL_SYMBOL,
        timeframe=POST_FILL_BASE_TIMEFRAME,
        ts_utc=datetime(2026, 5, 5, 14, 1, tzinfo=UTC),
        open=Decimal("101"),
        high=Decimal("99"),
        low=Decimal("105"),
        close=Decimal("100"),
        is_closed=True,
    )
    view = _direct_open_position_view()

    with pytest.raises(ValueError, match="cannot be less than"):
        monitor.evaluate(bar, [view])


# ---------------------------------------------------------------------------
# Runner harness helpers
# ---------------------------------------------------------------------------


def _runner_for(
    scenario_id: str, plan: PostFillEntryPlan
) -> tuple[M1BarDrivenRunner, FixedPostFillFlowRunner]:
    dol_event = make_dol_event()
    flow = FixedPostFillFlowRunner(
        dol_event,
        entry_plan=plan,
        scenario_id=scenario_id,
    )
    runner = build_post_fill_runner(flow, dol_event, scenario_id=scenario_id)
    return runner, flow


def _require_entry_bar(
    bar_result: M1BarDrivenCandleResult,
    plan: PostFillEntryPlan,
    order_intent: OrderIntent | None,
) -> None:
    if bar_result.execution_report is None:
        _fail("execution", "entry bar must produce an entry-phase ExecutionReport")
    report: ExecutionReport = bar_result.execution_report
    if report.intent_phase != ExecutionIntentPhase.ENTRY:
        _fail(
            "execution",
            f"entry bar must produce intent_phase=entry, got {report.intent_phase}",
        )
    if report.status != ExecutionReportStatus.FILLED:
        _fail("execution", f"entry must fill, got {report.status.value}")
    if report.source != ExecutionSource.PAPER_SIM:
        _fail("execution", f"expected paper_sim source, got {report.source.value}")
    if order_intent is None or report.order_intent_id != order_intent.id:
        _fail("execution", "ExecutionReport.order_intent_id does not match OrderIntent.id")
    if report.filled_quantity != plan.quantity:
        _fail("execution", f"unexpected entry filled_quantity: {report.filled_quantity}")
    if report.avg_fill_price != plan.entry_price:
        _fail("execution", f"unexpected entry avg_fill_price: {report.avg_fill_price}")

    position: PositionState | None = bar_result.position_state
    if position is None:
        _fail("position", "entry bar must produce a PositionState")
    if position.status != PositionStatus.OPEN:
        _fail(
            "position",
            f"entry bar PositionState must be open, got {position.status.value}",
        )
    if position.avg_entry_price != plan.entry_price:
        _fail("position", f"unexpected avg_entry_price: {position.avg_entry_price}")


def _require_no_new_entry(bar_result: M1BarDrivenCandleResult) -> None:
    if bar_result.execution_report is not None:
        _fail(
            "execution",
            "post-fill bar must not produce a new entry-phase ExecutionReport",
        )


def _require_no_exits(bar_result: M1BarDrivenCandleResult) -> None:
    if bar_result.exit_execution_reports != ():
        _fail(
            "execution",
            f"unexpected exit reports on bar: {bar_result.exit_execution_reports}",
        )


def _require_single_exit(
    bar_result: M1BarDrivenCandleResult,
    expected_reason: ExecutionExitReason,
) -> ExecutionReport:
    reports: tuple[ExecutionReport, ...] = bar_result.exit_execution_reports
    if len(reports) != 1:
        _fail(
            "execution",
            f"expected exactly one exit ExecutionReport with reason {expected_reason.value}, "
            f"got {[r.exit_reason.value if r.exit_reason else None for r in reports]}",
        )
    report = reports[0]
    if report.exit_reason != expected_reason:
        _fail(
            "execution",
            f"expected exit_reason={expected_reason.value}, got "
            f"{report.exit_reason.value if report.exit_reason else None}",
        )
    return report


def _require_exit_payload(
    report: ExecutionReport,
    order_intent: OrderIntent | None,
    *,
    expected_status: ExecutionReportStatus,
    expected_quantity: Decimal,
    expected_price: Decimal,
    expected_bar: Candle,
) -> None:
    if report.intent_phase != ExecutionIntentPhase.EXIT:
        _fail(
            "execution",
            f"exit ExecutionReport.intent_phase must be exit, got {report.intent_phase}",
        )
    if report.status != expected_status:
        _fail("execution", f"unexpected exit status: {report.status.value}")
    if report.source != ExecutionSource.PAPER_SIM:
        _fail("execution", f"exit source must be paper_sim, got {report.source.value}")
    if order_intent is None or report.order_intent_id != order_intent.id:
        _fail("execution", "exit ExecutionReport.order_intent_id mismatch")
    if report.symbol != POST_FILL_SYMBOL:
        _fail("execution", f"exit ExecutionReport.symbol mismatch: {report.symbol}")
    if report.filled_quantity != expected_quantity:
        _fail(
            "execution",
            f"unexpected exit filled_quantity: {report.filled_quantity} (expected {expected_quantity})",
        )
    if report.avg_fill_price != expected_price:
        _fail(
            "execution",
            f"unexpected exit avg_fill_price: {report.avg_fill_price} (expected {expected_price})",
        )
    expected_filled_at = _bar_close_at(expected_bar)
    if report.filled_at != expected_filled_at:
        _fail(
            "execution",
            f"exit filled_at must equal triggering bar close {expected_filled_at}, "
            f"got {report.filled_at}",
        )
    if report.reported_at < (report.filled_at or datetime(1970, 1, 1, tzinfo=UTC)):
        _fail("execution", "reported_at must be at or after filled_at")
    if report.fees != Decimal("0") or report.slippage != Decimal("0"):
        _fail(
            "execution",
            f"M2 paper-sim exit must have fees=slippage=0, got fees={report.fees} slippage={report.slippage}",
        )

    triggered_by = report.triggered_by
    if triggered_by is None:
        _fail("execution", "exit ExecutionReport must include triggered_by")
    if triggered_by.kind != "candle" or triggered_by.context != "market_data":
        _fail(
            "execution",
            f"exit triggered_by must point at a market_data candle, got "
            f"{triggered_by.context}:{triggered_by.kind}",
        )
    expected_candle_id = uuid5(
        NAMESPACE_URL,
        f"candle:{expected_bar.symbol}:{expected_bar.timeframe.value}:{expected_bar.ts_utc.isoformat()}",
    )
    if triggered_by.id != expected_candle_id:
        _fail(
            "execution",
            f"exit triggered_by.id must match closed bar uuid5 derivation, got {triggered_by.id}",
        )


def _require_post_fill_position(
    position: PositionState | None,
    order_intent: OrderIntent | None,
    *,
    expected_status: PositionStatus,
    expected_realized_pnl: Decimal,
    expected_closed_at: datetime | None,
) -> None:
    if position is None:
        _fail("position", "post-fill bar must surface a PositionState")
    if order_intent is None or position.order_intent_id != order_intent.id:
        _fail("position", "PositionState.order_intent_id mismatch")
    if position.status != expected_status:
        _fail(
            "position",
            f"expected post-fill status={expected_status.value}, got {position.status.value}",
        )
    if position.realized_pnl != expected_realized_pnl:
        _fail(
            "position",
            f"unexpected realized_pnl: {position.realized_pnl} (expected {expected_realized_pnl})",
        )
    if expected_closed_at is None:
        if position.closed_at is not None:
            _fail(
                "position",
                f"non-closed PositionState must not include closed_at: {position.closed_at}",
            )
    else:
        if position.closed_at != expected_closed_at:
            _fail(
                "position",
                f"closed_at must equal triggering bar close {expected_closed_at}, got {position.closed_at}",
            )


# ---------------------------------------------------------------------------
# Direct monitor helpers
# ---------------------------------------------------------------------------


def _direct_order_and_risk() -> tuple[OrderIntent, RiskDecision]:
    plan = PostFillEntryPlan()
    candidate_id = uuid4()
    risk_id = uuid4()
    order = OrderIntent(
        candidate_id=candidate_id,
        risk_decision_id=risk_id,
        symbol=POST_FILL_SYMBOL,
        side=plan.side,
        order_type=OrderType.LIMIT,
        quantity=plan.quantity,
        entry_price=plan.entry_price,
        stop_price=plan.stop_price,
        target_prices=list(plan.target_prices),
        time_in_force="DAY",
        status=OrderIntentStatus.READY,
        created_at=datetime(2026, 5, 5, 14, 0, tzinfo=UTC),
    )
    risk = RiskDecision(
        id=risk_id,
        candidate_id=candidate_id,
        status=RiskDecisionStatus.APPROVED,
        decided_at=datetime(2026, 5, 5, 14, 0, tzinfo=UTC),
        position_size=plan.quantity,
        account_risk_pct=Decimal("1"),
        max_loss_amount=Decimal("100"),
    )
    return order, risk


def _direct_open_state(order: OrderIntent) -> PositionState:
    return PositionState(
        order_intent_id=order.id,
        symbol=order.symbol,
        status=PositionStatus.OPEN,
        opened_at=datetime(2026, 5, 5, 14, 0, tzinfo=UTC),
        avg_entry_price=order.entry_price,
    )


def _direct_open_position_view() -> OpenPositionView:
    order, risk = _direct_order_and_risk()
    return OpenPositionView(
        order_intent=order,
        risk_decision=risk,
        position_state=_direct_open_state(order),
        entry_filled_quantity=order.quantity,
    )


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------


def _post_fill_position(bar_result: M1BarDrivenCandleResult, *, index: int) -> PositionState | None:
    """Read the post-fill PositionState the runner records via the monitor.

    On the entry bar the runner already mirrors the post-fill state on
    ``bar_result.position_state``. On post-entry bars the entry is absent so
    ``position_state`` stays ``None``; the authoritative post-fill state lives
    in ``post_fill_position_states[index]`` (one entry per exit ExecutionReport).
    """

    states = bar_result.post_fill_position_states
    if 0 <= index < len(states):
        return states[index]
    return bar_result.position_state


def _bar_close_at(bar: Candle) -> datetime:
    return bar.ts_utc + timedelta(seconds=bar.timeframe.seconds())


def _pnl(
    side: OrderSide,
    avg_entry_price: Decimal,
    exit_price: Decimal,
    filled_quantity: Decimal,
) -> Decimal:
    sign = Decimal("1") if side == OrderSide.BUY else Decimal("-1")
    return filled_quantity * (exit_price - avg_entry_price) * sign * _MNQ_POINT_VALUE


def _fail(stage: str, message: str) -> NoReturn:
    pytest.fail(f"[{stage}] {message}", pytrace=False)
    raise AssertionError("unreachable")  # pragma: no cover — narrows for static checkers
