"""Closed-bar fixtures for the post-fill bar-step monitor acceptance gate.

These fixtures construct deterministic ``Candle`` sequences plus a fixed
``TradingFlowRunner`` stub that emits exactly one Unicorn entry on the first
bar. Subsequent bars carry no entry, so the cross-bar ``PostFillBarStepMonitor``
state in ``M1BarDrivenRunner`` is the path under test.

The fixtures purposely stay in-memory (no new raw CSV) and only consume public
contracts (`Candle`, `OrderIntent`, `RiskDecision`, `PositionState`,
`ExecutionReport`, `MarketStateSnapshot`, `TradingPlan`). They do not reach
into detector private state, broker, LLM, or external feeds.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import NAMESPACE_URL, uuid4, uuid5
from zoneinfo import ZoneInfo

from ict_trader.core import SetupModel
from ict_trader.data_pipeline.models import Candle, Timeframe
from ict_trader.entry_engine.models import TradeCandidate
from ict_trader.execution_engine import (
    DeterministicPaperSimExecutor,
    PostFillBarStepMonitor,
)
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
from ict_trader.replay import M1BarDrivenReplayMetadata, M1BarDrivenRunner
from ict_trader.risk_engine.models import RiskDecision, RiskDecisionStatus
from ict_trader.setup_engine.models import SetupDecision, SetupDecisionStatus

POST_FILL_SYMBOL = "MNQ"
POST_FILL_BASE_TIMEFRAME = Timeframe.M1
POST_FILL_REPLAY_SOURCE_ID = "m1-post-fill-bar-step-monitor"
POST_FILL_REPLAY_SCENARIO_PREFIX = "m1-post-fill-bar-step-monitor"
POST_FILL_REPLAY_SOURCE_PATH = "memory://m1-post-fill-bar-step-monitor"

_NY = ZoneInfo("America/New_York")
_T0_UTC = datetime(2026, 5, 5, 14, 0, tzinfo=UTC)


@dataclass(frozen=True)
class PostFillEntryPlan:
    """Deterministic entry plan emitted by the fixed flow stub.

    All amounts are MNQ-sized; the realized PnL formula uses the default
    ``$2`` per-point multiplier from ``trade_manager.lifecycle``, mirrored in
    the runbook's failure-localization notes.
    """

    side: OrderSide = OrderSide.BUY
    entry_price: Decimal = Decimal("100")
    stop_price: Decimal = Decimal("95")
    target_prices: tuple[Decimal, ...] = (Decimal("110"), Decimal("120"))
    quantity: Decimal = Decimal("4")


def post_fill_bar(
    *,
    minutes: int,
    open_: Decimal,
    high: Decimal,
    low: Decimal,
    close: Decimal,
) -> Candle:
    """Build one closed M1 bar at ``_T0_UTC + minutes``."""

    return Candle(
        symbol=POST_FILL_SYMBOL,
        timeframe=POST_FILL_BASE_TIMEFRAME,
        ts_utc=_T0_UTC + timedelta(minutes=minutes),
        open=open_,
        high=high,
        low=low,
        close=close,
        is_closed=True,
    )


def post_fill_eod_bar(*, close: Decimal) -> Candle:
    """Build an NY 15:55 ET closed bar to drive ``eod_force_close``.

    The bar's high / low are intentionally tight around ``close`` so the only
    trigger that fires is the EOD cutoff.
    """

    eod_ny = datetime(2026, 5, 5, 15, 55, tzinfo=_NY)
    return Candle(
        symbol=POST_FILL_SYMBOL,
        timeframe=POST_FILL_BASE_TIMEFRAME,
        ts_utc=eod_ny.astimezone(UTC),
        open=close,
        high=close + Decimal("1"),
        low=close - Decimal("1"),
        close=close,
        is_closed=True,
    )


def make_dol_event() -> MarketStructureEvent:
    """Build the BSL event that the synthetic ``TradingPlan`` draws on."""

    return MarketStructureEvent(
        id=uuid5(NAMESPACE_URL, "post-fill-acceptance-dol-bsl"),
        symbol=POST_FILL_SYMBOL,
        timeframe=POST_FILL_BASE_TIMEFRAME,
        family=EventFamily.LIQUIDITY,
        event_type="bsl",
        direction=Direction.BULLISH,
        status=EventStatus.CONFIRMED,
        formed_at=_T0_UTC,
        confirmed_at=_T0_UTC,
        price_level=Decimal("130"),
        quality_flags={},
        source_refs=[],
    )


def build_post_fill_snapshot(
    candle: Candle,
    closed_candles: tuple[Candle, ...],
    dol_event: MarketStructureEvent,
) -> MarketStateSnapshot:
    """Assemble a minimal ``MarketStateSnapshot`` for one closed bar."""

    timeframe_state = TimeframeState(
        timeframe=POST_FILL_BASE_TIMEFRAME,
        last_closed_candle_at=candle.ts_utc,
    )
    return MarketStateSnapshot(
        symbol=candle.symbol,
        as_of=candle.ts_utc + timedelta(seconds=candle.timeframe.seconds()),
        base_timeframe=candle.timeframe,
        data_watermark=candle.ts_utc,
        active_events=[dol_event],
        recent_events=[dol_event],
        recent_candles={POST_FILL_BASE_TIMEFRAME: list(closed_candles)},
        timeframe_states={POST_FILL_BASE_TIMEFRAME: timeframe_state},
        liquidity_map=LiquidityMap(),
        structure_map=StructureMap(primary_timeframe=POST_FILL_BASE_TIMEFRAME),
        build_warnings=[],
    )


def build_post_fill_plan(
    snapshot: MarketStateSnapshot, dol_event: MarketStructureEvent
) -> TradingPlan:
    """Synthetic structured ``TradingPlan`` aligned with the fixture DOL."""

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


class FixedPostFillFlowRunner:
    """Trading flow stub that emits one approved Unicorn entry on bar 0.

    The first call returns a fully-traceable
    (`SetupDecision`, `TradeCandidate`, `RiskDecision`, `OrderIntent`) chain.
    Every subsequent call returns an empty `UnicornTradingFlowResult` so the
    runner can keep evaluating cross-bar post-fill state without re-entering.
    """

    def __init__(
        self,
        dol_event: MarketStructureEvent,
        *,
        entry_plan: PostFillEntryPlan | None = None,
        scenario_id: str = "default",
    ) -> None:
        self.calls = 0
        self._dol_event = dol_event
        self._entry_plan = entry_plan or PostFillEntryPlan()
        self._scenario_id = scenario_id
        self.setup_decision: SetupDecision | None = None
        self.trade_candidate: TradeCandidate | None = None
        self.risk_decision: RiskDecision | None = None
        self.order_intent: OrderIntent | None = None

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
                rejection_reasons=["post-fill acceptance: only first bar is entry"]
            )

        assert plan is not None
        plan_def = self._entry_plan
        ns = f"{POST_FILL_REPLAY_SCENARIO_PREFIX}:{self._scenario_id}"
        setup_decision = SetupDecision(
            id=uuid5(NAMESPACE_URL, f"{ns}:setup-decision"),
            snapshot_id=snapshot.id,
            plan_id=plan.id,
            setup_model=SetupModel.UNICORN,
            status=SetupDecisionStatus.CONFIRMED,
            direction=Direction.BULLISH,
            decided_at=snapshot.as_of,
            evidence=[self._dol_event.ref],
            explain=["post-fill-acceptance-fixture"],
        )
        trade_candidate = TradeCandidate(
            id=uuid5(NAMESPACE_URL, f"{ns}:candidate"),
            setup_decision_id=setup_decision.id,
            plan_id=plan.id,
            symbol=snapshot.symbol,
            direction=Direction.BULLISH,
            entry_price=plan_def.entry_price,
            stop_price=plan_def.stop_price,
            target_prices=list(plan_def.target_prices),
            created_at=snapshot.as_of,
        )
        risk_decision = RiskDecision(
            id=uuid5(NAMESPACE_URL, f"{ns}:risk"),
            candidate_id=trade_candidate.id,
            status=RiskDecisionStatus.APPROVED,
            decided_at=snapshot.as_of,
            account_risk_pct=Decimal("1"),
            position_size=plan_def.quantity,
            max_loss_amount=Decimal("100"),
        )
        order_intent = OrderIntent(
            id=uuid5(NAMESPACE_URL, f"{ns}:order"),
            candidate_id=trade_candidate.id,
            risk_decision_id=risk_decision.id,
            symbol=snapshot.symbol,
            side=plan_def.side,
            order_type=OrderType.LIMIT,
            quantity=plan_def.quantity,
            entry_price=plan_def.entry_price,
            stop_price=plan_def.stop_price,
            target_prices=list(plan_def.target_prices),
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


def build_post_fill_runner(
    flow_runner: FixedPostFillFlowRunner,
    dol_event: MarketStructureEvent,
    *,
    monitor: PostFillBarStepMonitor | None = None,
    scenario_id: str,
) -> M1BarDrivenRunner:
    """Wire the runner with a closed-bar snapshot/plan provider for tests."""

    metadata = M1BarDrivenReplayMetadata(
        replay_source_id=POST_FILL_REPLAY_SOURCE_ID,
        replay_scenario_id=f"{POST_FILL_REPLAY_SCENARIO_PREFIX}-{scenario_id}",
        replay_source_path=POST_FILL_REPLAY_SOURCE_PATH,
        candle_series_id=uuid4(),
    )

    def snapshot_provider(
        candle: Candle, closed_candles: tuple[Candle, ...]
    ) -> MarketStateSnapshot:
        return build_post_fill_snapshot(candle, closed_candles, dol_event)

    def plan_provider(snapshot: MarketStateSnapshot) -> TradingPlan:
        return build_post_fill_plan(snapshot, dol_event)

    return M1BarDrivenRunner(
        snapshot_provider=snapshot_provider,
        plan_provider=plan_provider,
        replay_metadata=metadata,
        setup_model=SetupModel.UNICORN,
        flow_runner=flow_runner,
        paper_executor=DeterministicPaperSimExecutor(),
        post_fill_monitor=monitor or PostFillBarStepMonitor(),
    )


# ---------------------------------------------------------------------------
# Bar sequences for the priority / fail-closed scenarios.
# ---------------------------------------------------------------------------

# Each scenario assumes the default ``PostFillEntryPlan``:
#   side=BUY, entry=100, stop=95, tp1=110, tp2=120, quantity=4 (MNQ).
# Bar 0 always envelopes the entry price (low<=100<=high) so paper-sim fills.

ENTRY_BAR = post_fill_bar(
    minutes=0, open_=Decimal("100"), high=Decimal("103"), low=Decimal("99"), close=Decimal("101")
)


def sl_hit_bars() -> list[Candle]:
    """Bar 0 entry; bar 1 dives to 94 → SL hit."""

    return [
        ENTRY_BAR,
        post_fill_bar(
            minutes=1,
            open_=Decimal("101"),
            high=Decimal("102"),
            low=Decimal("94"),
            close=Decimal("96"),
        ),
    ]


def tp1_then_tp2_bars() -> list[Candle]:
    """Bar 0 entry; bar 1 hits TP1 (partial); bar 2 hits TP2 (full close)."""

    return [
        ENTRY_BAR,
        post_fill_bar(
            minutes=1,
            open_=Decimal("101"),
            high=Decimal("112"),
            low=Decimal("100"),
            close=Decimal("111"),
        ),
        post_fill_bar(
            minutes=2,
            open_=Decimal("111"),
            high=Decimal("122"),
            low=Decimal("110"),
            close=Decimal("121"),
        ),
    ]


def tp1_then_sl_trim_bars() -> list[Candle]:
    """Bar 0 entry; bar 1 hits TP1 (partial); bar 2 dives to SL trims remainder."""

    return [
        ENTRY_BAR,
        post_fill_bar(
            minutes=1,
            open_=Decimal("101"),
            high=Decimal("112"),
            low=Decimal("100"),
            close=Decimal("111"),
        ),
        post_fill_bar(
            minutes=2,
            open_=Decimal("111"),
            high=Decimal("112"),
            low=Decimal("94"),
            close=Decimal("96"),
        ),
    ]


def eod_force_close_bars() -> list[Candle]:
    """Bar 0 entry; bar 1 sits flat then NY 15:55 EOD closes the position."""

    return [ENTRY_BAR, post_fill_eod_bar(close=Decimal("103"))]


def same_bar_sl_and_tp_envelope_bars() -> list[Candle]:
    """Bar 0 entry; bar 1 envelopes both SL=95 and TP1=110 — SL must win."""

    return [
        ENTRY_BAR,
        post_fill_bar(
            minutes=1,
            open_=Decimal("101"),
            high=Decimal("112"),
            low=Decimal("94"),
            close=Decimal("96"),
        ),
    ]


def is_closed_false_after_entry_bars() -> list[Candle]:
    """Bar 0 entry; bar 1 carries ``is_closed=False`` to flush ``[data]``."""

    bar1 = Candle(
        symbol=POST_FILL_SYMBOL,
        timeframe=POST_FILL_BASE_TIMEFRAME,
        ts_utc=_T0_UTC + timedelta(minutes=1),
        open=Decimal("101"),
        high=Decimal("102"),
        low=Decimal("100"),
        close=Decimal("101"),
        is_closed=False,
    )
    return [ENTRY_BAR, bar1]


def malformed_envelope_bars() -> list[Candle]:
    """Bar 0 entry; bar 1 has high<low — monitor must raise → ``[position]``."""

    bar1 = Candle(
        symbol=POST_FILL_SYMBOL,
        timeframe=POST_FILL_BASE_TIMEFRAME,
        ts_utc=_T0_UTC + timedelta(minutes=1),
        open=Decimal("101"),
        high=Decimal("99"),
        low=Decimal("105"),
        close=Decimal("100"),
        is_closed=True,
    )
    return [ENTRY_BAR, bar1]


__all__ = [
    "ENTRY_BAR",
    "POST_FILL_BASE_TIMEFRAME",
    "POST_FILL_REPLAY_SCENARIO_PREFIX",
    "POST_FILL_REPLAY_SOURCE_ID",
    "POST_FILL_REPLAY_SOURCE_PATH",
    "POST_FILL_SYMBOL",
    "FixedPostFillFlowRunner",
    "PostFillEntryPlan",
    "build_post_fill_plan",
    "build_post_fill_runner",
    "build_post_fill_snapshot",
    "eod_force_close_bars",
    "is_closed_false_after_entry_bars",
    "make_dol_event",
    "malformed_envelope_bars",
    "post_fill_bar",
    "post_fill_eod_bar",
    "same_bar_sl_and_tp_envelope_bars",
    "sl_hit_bars",
    "tp1_then_sl_trim_bars",
    "tp1_then_tp2_bars",
]
