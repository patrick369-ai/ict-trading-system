"""Cross-bar runner integration tests for the post-fill bar-step monitor."""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from uuid import NAMESPACE_URL, uuid4, uuid5
from zoneinfo import ZoneInfo

from ict_trader.core import SetupModel
from ict_trader.data_pipeline.models import Candle, Timeframe
from ict_trader.entry_engine.models import TradeCandidate
from ict_trader.execution_engine import (
    DeterministicPaperSimExecutor,
    ExecutionExitReason,
    ExecutionIntentPhase,
    PostFillBarStepMonitor,
    PostFillMonitorConfig,
)
from ict_trader.execution_engine.models import ExecutionReportStatus
from ict_trader.market_state.models import (
    LiquidityMap,
    MarketStateSnapshot,
    StructureMap,
    TimeframeState,
)
from ict_trader.market_structure.models import (
    Direction,
    EventFamily,
    EventStatus,
    MarketStructureEvent,
)
from ict_trader.order_engine.models import (
    OrderIntent,
    OrderIntentStatus,
    OrderSide,
    OrderType,
)
from ict_trader.planning.flow import UnicornTradingFlowResult
from ict_trader.planning.models import RiskBudget, TradingPlan
from ict_trader.replay import (
    M1BarDrivenReplayMetadata,
    M1BarDrivenRunner,
)
from ict_trader.risk_engine.models import RiskDecision, RiskDecisionStatus
from ict_trader.setup_engine.models import SetupDecision, SetupDecisionStatus
from ict_trader.trade_manager.models import PositionStatus

_NY = ZoneInfo("America/New_York")
_SYMBOL = "MNQ"


def _t(minutes: int) -> datetime:
    return datetime(2026, 5, 5, 14, 0, tzinfo=UTC) + timedelta(minutes=minutes)


def _build_bar(
    *,
    minutes: int,
    open_: Decimal,
    high: Decimal,
    low: Decimal,
    close: Decimal,
) -> Candle:
    return Candle(
        symbol=_SYMBOL,
        timeframe=Timeframe.M1,
        ts_utc=_t(minutes),
        open=open_,
        high=high,
        low=low,
        close=close,
    )


def _eod_bar(*, close: Decimal) -> Candle:
    eod_ny = datetime(2026, 5, 5, 15, 55, tzinfo=_NY)
    return Candle(
        symbol=_SYMBOL,
        timeframe=Timeframe.M1,
        ts_utc=eod_ny.astimezone(UTC),
        open=close,
        high=close + Decimal("1"),
        low=close - Decimal("1"),
        close=close,
    )


def _build_snapshot(
    candle: Candle,
    closed_candles: tuple[Candle, ...],
    dol_event: MarketStructureEvent,
) -> MarketStateSnapshot:
    timeframe_state = TimeframeState(
        timeframe=Timeframe.M1,
        last_closed_candle_at=candle.ts_utc,
    )
    return MarketStateSnapshot(
        symbol=candle.symbol,
        as_of=candle.ts_utc + timedelta(seconds=candle.timeframe.seconds()),
        base_timeframe=candle.timeframe,
        data_watermark=candle.ts_utc,
        active_events=[dol_event],
        recent_events=[dol_event],
        recent_candles={Timeframe.M1: list(closed_candles)},
        timeframe_states={Timeframe.M1: timeframe_state},
        liquidity_map=LiquidityMap(),
        structure_map=StructureMap(primary_timeframe=Timeframe.M1),
        build_warnings=[],
    )


def _build_plan(
    snapshot: MarketStateSnapshot, dol_event: MarketStructureEvent
) -> TradingPlan:
    return TradingPlan(
        symbol=snapshot.symbol,
        trading_date=snapshot.as_of.date(),
        allowed_directions=[Direction.BULLISH],
        allowed_setups=[SetupModel.UNICORN],
        allowed_sessions=["NY"],
        draw_on_liquidity=dol_event.ref,
        no_trade_conditions=[],
        risk_budget=RiskBudget(
            max_risk_pct_per_trade=Decimal("1"),
            max_daily_loss_pct=Decimal("3"),
            max_open_positions=1,
            allow_new_positions=True,
        ),
        created_at=snapshot.as_of,
    )


def _make_dol_event() -> MarketStructureEvent:
    return MarketStructureEvent(
        id=uuid5(NAMESPACE_URL, "dol-bsl"),
        symbol=_SYMBOL,
        timeframe=Timeframe.M1,
        family=EventFamily.LIQUIDITY,
        event_type="bsl",
        direction=Direction.BULLISH,
        status=EventStatus.CONFIRMED,
        formed_at=_t(0),
        confirmed_at=_t(0),
        price_level=Decimal("130"),
        quality_flags={},
        source_refs=[],
    )


class _FixedFlowRunner:
    """Trading flow stub: emits one approved Unicorn order on the first bar."""

    def __init__(self, dol_event: MarketStructureEvent) -> None:
        self.calls = 0
        self.order_intent: OrderIntent | None = None
        self.risk_decision: RiskDecision | None = None
        self.setup_decision: SetupDecision | None = None
        self.trade_candidate: TradeCandidate | None = None
        self._dol_event = dol_event

    def __call__(
        self,
        snapshot: MarketStateSnapshot,
        plan: TradingPlan | None,
        *,
        account_equity: Decimal | None,
        open_positions: int,
        current_daily_loss_pct: Decimal,
        current_session: str | None,
        decided_at: datetime | None,
    ) -> UnicornTradingFlowResult:
        self.calls += 1
        if self.calls > 1:
            return UnicornTradingFlowResult(
                rejection_reasons=["no second entry"],
            )

        assert plan is not None
        setup_decision = SetupDecision(
            id=uuid5(NAMESPACE_URL, "setup-decision-1"),
            snapshot_id=snapshot.id,
            plan_id=plan.id,
            setup_model=SetupModel.UNICORN,
            status=SetupDecisionStatus.CONFIRMED,
            direction=Direction.BULLISH,
            decided_at=snapshot.as_of,
            evidence=[self._dol_event.ref],
            explain=["synthetic-confluence"],
        )
        trade_candidate = TradeCandidate(
            id=uuid5(NAMESPACE_URL, "candidate-1"),
            setup_decision_id=setup_decision.id,
            plan_id=plan.id,
            symbol=snapshot.symbol,
            direction=Direction.BULLISH,
            entry_price=Decimal("100"),
            stop_price=Decimal("95"),
            target_prices=[Decimal("110"), Decimal("120")],
            created_at=snapshot.as_of,
        )
        risk_decision = RiskDecision(
            id=uuid5(NAMESPACE_URL, "risk-decision-1"),
            candidate_id=trade_candidate.id,
            status=RiskDecisionStatus.APPROVED,
            decided_at=snapshot.as_of,
            account_risk_pct=Decimal("1"),
            position_size=Decimal("4"),
            max_loss_amount=Decimal("100"),
        )
        order_intent = OrderIntent(
            id=uuid5(NAMESPACE_URL, "order-intent-1"),
            candidate_id=trade_candidate.id,
            risk_decision_id=risk_decision.id,
            symbol=snapshot.symbol,
            side=OrderSide.BUY,
            order_type=OrderType.LIMIT,
            quantity=Decimal("4"),
            entry_price=trade_candidate.entry_price,
            stop_price=trade_candidate.stop_price,
            target_prices=list(trade_candidate.target_prices),
            time_in_force="DAY",
            status=OrderIntentStatus.READY,
            created_at=snapshot.as_of,
        )
        self.setup_decision = setup_decision
        self.trade_candidate = trade_candidate
        self.risk_decision = risk_decision
        self.order_intent = order_intent
        return UnicornTradingFlowResult(
            setup_decision=setup_decision,
            trade_candidate=trade_candidate,
            risk_decision=risk_decision,
            order_intent=order_intent,
        )


def _build_runner(
    *,
    flow_runner,
    monitor: PostFillBarStepMonitor | None,
    snapshot_factory,
    plan_factory,
) -> M1BarDrivenRunner:
    metadata = M1BarDrivenReplayMetadata(
        replay_source_id="post-fill-runner-test",
        replay_scenario_id="m2-post-fill-runner",
        replay_source_path="memory://post-fill",
        candle_series_id=uuid4(),
    )
    return M1BarDrivenRunner(
        snapshot_provider=snapshot_factory,
        plan_provider=plan_factory,
        replay_metadata=metadata,
        setup_model=SetupModel.UNICORN,
        flow_runner=flow_runner,
        paper_executor=DeterministicPaperSimExecutor(),
        post_fill_monitor=monitor,
    )


def _bind_providers(dol_event: MarketStructureEvent):
    def snapshot_provider(
        candle: Candle, history: tuple[Candle, ...]
    ) -> MarketStateSnapshot:
        return _build_snapshot(candle, history, dol_event)

    def plan_provider(snapshot: MarketStateSnapshot) -> TradingPlan:
        return _build_plan(snapshot, dol_event)

    return snapshot_provider, plan_provider


def test_runner_cross_bar_sl_after_entry_closes_position() -> None:
    dol_event = _make_dol_event()
    flow = _FixedFlowRunner(dol_event)
    snapshot_provider, plan_provider = _bind_providers(dol_event)
    monitor = PostFillBarStepMonitor()
    runner = _build_runner(
        flow_runner=flow,
        monitor=monitor,
        snapshot_factory=snapshot_provider,
        plan_factory=plan_provider,
    )

    bars = [
        _build_bar(
            minutes=0, open_=Decimal("100"), high=Decimal("103"), low=Decimal("99"),
            close=Decimal("101"),
        ),
        _build_bar(
            minutes=1, open_=Decimal("101"), high=Decimal("102"), low=Decimal("94"),
            close=Decimal("96"),
        ),
    ]
    run_result = runner.run(bars)
    bar0, bar1 = run_result.results

    assert bar0.execution_report is not None
    assert bar0.execution_report.status == ExecutionReportStatus.FILLED
    assert bar0.position_state is not None
    assert bar0.position_state.status == PositionStatus.OPEN
    assert bar0.exit_execution_reports == ()

    # On bar 1 there is no new entry; cross-bar monitor closes the position.
    assert bar1.execution_report is None
    assert len(bar1.exit_execution_reports) == 1
    sl = bar1.exit_execution_reports[0]
    assert sl.intent_phase == ExecutionIntentPhase.EXIT
    assert sl.exit_reason == ExecutionExitReason.SL_HIT
    assert sl.order_intent_id == flow.order_intent.id
    assert bar1.post_fill_position_states[0].status == PositionStatus.CLOSED
    # 4 * (95 - 100) * +1 * 2 = -40
    assert bar1.post_fill_position_states[0].realized_pnl == Decimal("-40")


def test_runner_tp1_then_tp2_partial_then_close() -> None:
    dol_event = _make_dol_event()
    flow = _FixedFlowRunner(dol_event)
    snapshot_provider, plan_provider = _bind_providers(dol_event)
    monitor = PostFillBarStepMonitor()
    runner = _build_runner(
        flow_runner=flow,
        monitor=monitor,
        snapshot_factory=snapshot_provider,
        plan_factory=plan_provider,
    )

    bars = [
        _build_bar(
            minutes=0, open_=Decimal("100"), high=Decimal("103"), low=Decimal("99"),
            close=Decimal("101"),
        ),
        _build_bar(
            minutes=1, open_=Decimal("101"), high=Decimal("112"), low=Decimal("100"),
            close=Decimal("111"),
        ),
        _build_bar(
            minutes=2, open_=Decimal("111"), high=Decimal("122"), low=Decimal("110"),
            close=Decimal("121"),
        ),
    ]
    run_result = runner.run(bars)
    bar0, bar1, bar2 = run_result.results

    assert bar0.position_state is not None
    assert bar0.position_state.status == PositionStatus.OPEN

    assert len(bar1.exit_execution_reports) == 1
    tp1 = bar1.exit_execution_reports[0]
    assert tp1.exit_reason == ExecutionExitReason.TP1_HIT
    assert tp1.status == ExecutionReportStatus.PARTIALLY_FILLED
    assert tp1.filled_quantity == Decimal("2")
    assert bar1.post_fill_position_states[0].status == PositionStatus.PARTIAL
    assert bar1.post_fill_position_states[0].realized_pnl == Decimal("40")

    assert len(bar2.exit_execution_reports) == 1
    tp2 = bar2.exit_execution_reports[0]
    assert tp2.exit_reason == ExecutionExitReason.TP2_HIT
    assert tp2.status == ExecutionReportStatus.FILLED
    assert tp2.filled_quantity == Decimal("2")
    assert bar2.post_fill_position_states[0].status == PositionStatus.CLOSED
    assert bar2.post_fill_position_states[0].realized_pnl == Decimal("120")


def test_runner_eod_force_close_closes_position() -> None:
    dol_event = _make_dol_event()
    flow = _FixedFlowRunner(dol_event)
    snapshot_provider, plan_provider = _bind_providers(dol_event)
    monitor = PostFillBarStepMonitor(
        config=PostFillMonitorConfig(eod_close_time_ny=time(15, 55))
    )
    runner = _build_runner(
        flow_runner=flow,
        monitor=monitor,
        snapshot_factory=snapshot_provider,
        plan_factory=plan_provider,
    )

    entry_bar = _build_bar(
        minutes=0, open_=Decimal("100"), high=Decimal("103"), low=Decimal("99"),
        close=Decimal("101"),
    )
    eod_bar_candle = _eod_bar(close=Decimal("103"))

    run_result = runner.run([entry_bar, eod_bar_candle])
    bar0, bar1 = run_result.results

    assert bar0.position_state is not None
    assert bar0.position_state.status == PositionStatus.OPEN
    assert len(bar1.exit_execution_reports) == 1
    eod = bar1.exit_execution_reports[0]
    assert eod.exit_reason == ExecutionExitReason.EOD_FORCE_CLOSE
    assert eod.avg_fill_price == eod_bar_candle.close
    assert bar1.post_fill_position_states[0].status == PositionStatus.CLOSED
    assert bar1.post_fill_position_states[0].realized_pnl == Decimal("24")


def test_runner_without_monitor_does_not_emit_exits() -> None:
    dol_event = _make_dol_event()
    flow = _FixedFlowRunner(dol_event)
    snapshot_provider, plan_provider = _bind_providers(dol_event)
    runner = _build_runner(
        flow_runner=flow,
        monitor=None,
        snapshot_factory=snapshot_provider,
        plan_factory=plan_provider,
    )

    bars = [
        _build_bar(
            minutes=0, open_=Decimal("100"), high=Decimal("103"), low=Decimal("99"),
            close=Decimal("101"),
        ),
        _build_bar(
            minutes=1, open_=Decimal("101"), high=Decimal("102"), low=Decimal("94"),
            close=Decimal("96"),
        ),
    ]
    run_result = runner.run(bars)

    for result in run_result.results:
        assert result.exit_execution_reports == ()
        assert result.post_fill_position_states == ()
