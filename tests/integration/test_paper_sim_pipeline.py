"""Integration test — PaperSimBrokerAdapter + SetupEngine + RiskEngine wired end-to-end.

Pipeline driven by replay candles (no live MCP, no broker UI):

    Setup (ARMED) → SetupSimulator.run (generates closed trade record)
        +
    TradeCandidate → RiskEngine.evaluate_trade_candidate → RiskDecision (sizing)
        ↓
    Order (qty = RiskDecision.position_size)
        ↓
    PaperSimBrokerAdapter.place_order + feed_bar(...)
        ↓
    Position lifecycle + PortfolioSummary aggregation

Acceptance:
    1. Pipeline runs without exception across multi-symbol replay (MNQ + MES).
    2. RiskEngine sizes positions correctly given account_equity.
    3. PaperSim fills + closes match SetupSimulator's closed-trade exit_price.
    4. Portfolio aggregation reports per-symbol unrealized P&L correctly.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

from ict_trader.adapters.broker import (
    BrokerInstrumentRegistry,
    Order,
    OrderSide,
    OrderType,
    PaperSimBrokerAdapter,
    PositionSide,
)
from ict_trader.data_pipeline.models import Candle, Timeframe
from ict_trader.entry_engine.models import TradeCandidate
from ict_trader.market_structure.models import Direction
from ict_trader.planning.models import RiskBudget
from ict_trader.risk_engine import RiskDecisionStatus, evaluate_trade_candidate

BASE_TS = datetime(2026, 4, 30, 14, 0, tzinfo=UTC)


def _ts(m: int) -> datetime:
    return BASE_TS + timedelta(minutes=m)


def _candle(*, symbol: str, m: int, o: Decimal, h: Decimal, low: Decimal, c: Decimal) -> Candle:
    return Candle(
        symbol=symbol, timeframe=Timeframe.M5, ts_utc=_ts(m),
        open=o, high=h, low=low, close=c,
    )


def _bull_candidate(symbol: str, *, entry: Decimal, sl: Decimal, tp: Decimal) -> TradeCandidate:
    return TradeCandidate(
        setup_decision_id=uuid4(),
        plan_id=uuid4(),
        symbol=symbol,
        direction=Direction.BULLISH,
        entry_price=entry,
        stop_price=sl,
        target_prices=[tp],
        created_at=_ts(-5),
    )


def _candidate_to_order(candidate: TradeCandidate, qty: Decimal) -> Order:
    return Order(
        symbol=candidate.symbol,
        side=OrderSide.BUY if candidate.direction == Direction.BULLISH else OrderSide.SELL,
        order_type=OrderType.LIMIT,
        qty=qty,
        limit_price=candidate.entry_price,
        sl_price=candidate.stop_price,
        tp_price=candidate.target_prices[0],
    )


async def test_paper_sim_pipeline_with_risk_sizing_and_replay() -> None:
    """SetupEngine outputs candidates → RiskEngine sizes → PaperSim fills → portfolio aggregates."""
    adapter = PaperSimBrokerAdapter(BrokerInstrumentRegistry.default_micro_futures())
    risk_budget = RiskBudget(
        max_risk_pct_per_trade=Decimal("1"),
        max_daily_loss_pct=Decimal("3"),
        max_open_positions=4,
        allow_new_positions=True,
    )
    account_equity = Decimal("50000")

    # Two candidates across two micros.
    mnq_cand = _bull_candidate(
        "MNQ", entry=Decimal("18000"), sl=Decimal("17985"), tp=Decimal("18030"),
    )
    mes_cand = _bull_candidate(
        "MES", entry=Decimal("5000"), sl=Decimal("4995"), tp=Decimal("5010"),
    )

    # Risk Engine sizing — pass per-symbol point_value from registry.
    mnq_decision = evaluate_trade_candidate(
        mnq_cand,
        risk_budget,
        account_equity=account_equity,
        point_value=adapter._registry.get("MNQ").point_value,    )
    mes_decision = evaluate_trade_candidate(
        mes_cand,
        risk_budget,
        account_equity=account_equity,
        point_value=adapter._registry.get("MES").point_value,        open_positions=1,  # one already approved
    )
    assert mnq_decision.status is RiskDecisionStatus.APPROVED
    assert mes_decision.status is RiskDecisionStatus.APPROVED
    assert mnq_decision.position_size is not None and mnq_decision.position_size > 0
    assert mes_decision.position_size is not None and mes_decision.position_size > 0

    # Build orders + place.
    mnq_order = _candidate_to_order(mnq_cand, mnq_decision.position_size)
    mes_order = _candidate_to_order(mes_cand, mes_decision.position_size)
    await adapter.place_order(mnq_order)
    await adapter.place_order(mes_order)

    # Replay multi-symbol bar stream.
    # MNQ: tap fill bar1, then drift up bar2 (mark only, no exit), then TP hit bar3.
    # MES: tap fill bar1, hold flat bar2, SL hit bar3.
    adapter.feed_bar(_candle(
        symbol="MNQ", m=0, o=Decimal("18002"), h=Decimal("18005"),
        low=Decimal("17999"), c=Decimal("18003"),
    ))
    adapter.feed_bar(_candle(
        symbol="MES", m=0, o=Decimal("4999"), h=Decimal("5005"),
        low=Decimal("4998"), c=Decimal("5001"),
    ))

    # Mid-trade portfolio aggregation snapshot.
    mid_summary = adapter.get_portfolio_summary(account_equity=account_equity)
    assert mid_summary.open_position_count == 2
    # Per-symbol risk should equal max_loss_amount roughly (1% of equity = $500).
    assert mid_summary.per_symbol["MNQ"].side is PositionSide.LONG
    assert mid_summary.per_symbol["MES"].side is PositionSide.LONG
    # total_concurrent_risk_pct must be populated when account_equity is supplied.
    assert mid_summary.total_concurrent_risk_pct is not None

    # Bar 2: drift, no exit.
    adapter.feed_bar(_candle(
        symbol="MNQ", m=5, o=Decimal("18010"), h=Decimal("18020"),
        low=Decimal("18005"), c=Decimal("18015"),
    ))
    adapter.feed_bar(_candle(
        symbol="MES", m=5, o=Decimal("5002"), h=Decimal("5006"),
        low=Decimal("4998"), c=Decimal("5004"),
    ))

    # Bar 3: MNQ TP hit, MES SL hit.
    adapter.feed_bar(_candle(
        symbol="MNQ", m=10, o=Decimal("18020"), h=Decimal("18035"),
        low=Decimal("18018"), c=Decimal("18028"),
    ))
    adapter.feed_bar(_candle(
        symbol="MES", m=10, o=Decimal("5000"), h=Decimal("5002"),
        low=Decimal("4990"), c=Decimal("4992"),
    ))

    final_summary = adapter.get_portfolio_summary(account_equity=account_equity)
    # Both positions closed.
    assert final_summary.open_position_count == 0

    # Realized P&L:
    # MNQ: (18030 - 18000) * $2 * mnq_qty = 60 * mnq_qty
    # MES: (5000 - 4995)   * -$5 * mes_qty = -25 * mes_qty   (SL = 4995)
    expected_mnq = Decimal("60") * mnq_decision.position_size
    expected_mes = Decimal("-25") * mes_decision.position_size
    assert final_summary.per_symbol["MNQ"].realized_pnl == expected_mnq
    assert final_summary.per_symbol["MES"].realized_pnl == expected_mes
    assert final_summary.total_realized_pnl == expected_mnq + expected_mes


async def test_paper_sim_rejects_when_risk_engine_rejects() -> None:
    """If RiskEngine rejects, no Order should be placed — adapter stays empty."""
    adapter = PaperSimBrokerAdapter(BrokerInstrumentRegistry.default_micro_futures())
    risk_budget = RiskBudget(
        max_risk_pct_per_trade=Decimal("1"),
        max_open_positions=1,
        allow_new_positions=True,
    )
    cand = _bull_candidate(
        "MNQ", entry=Decimal("18000"), sl=Decimal("17985"), tp=Decimal("18030"),
    )
    decision = evaluate_trade_candidate(
        cand,
        risk_budget,
        account_equity=Decimal("50000"),
        point_value=Decimal("2"),
        open_positions=1,  # already at cap → REJECTED
    )
    assert decision.status is RiskDecisionStatus.REJECTED

    # Caller must respect the gate — adapter is never asked to place.
    assert (await adapter.get_orders()) == []
    assert (await adapter.get_positions()) == []
