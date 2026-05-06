"""Aggregator unit tests — PnL / win-rate / R / drawdown / metrics."""

from __future__ import annotations

import math
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from ict_trader.backtest import (
    build_daily_pnl,
    build_equity_curve,
    build_trade_table,
    compute_metrics,
)
from ict_trader.core import SetupModel
from ict_trader.execution_engine.models import ExecutionExitReason
from ict_trader.order_engine.models import OrderSide

from ._synth import build_trade_result


def _ts(*, hour: int = 14, minute: int = 0, day: int = 1) -> datetime:
    return datetime(2025, 7, day, hour, minute, tzinfo=UTC)


def test_aggregator_emits_one_row_per_closed_trade() -> None:
    results = [
        build_trade_result(
            setup_model=SetupModel.UNICORN,
            side=OrderSide.BUY,
            entry_ts=_ts(hour=14),
            exit_ts=_ts(hour=15),
            entry_price=Decimal("18400"),
            exit_price=Decimal("18420"),
            quantity=Decimal("1"),
            realized_pnl=Decimal("40"),
            max_loss_amount=Decimal("20"),
            exit_reason=ExecutionExitReason.TP2_HIT,
        ),
    ]

    trades = build_trade_table(results)

    assert len(trades) == 1
    row = trades.iloc[0]
    assert row["setup_model"] == SetupModel.UNICORN.value
    assert row["side"] == "buy"
    assert row["entry_price"] == pytest.approx(18400.0)
    assert row["exit_price"] == pytest.approx(18420.0)
    assert row["pnl_dollars"] == pytest.approx(40.0)
    assert row["pnl_r"] == pytest.approx(2.0)
    assert row["exit_reason"] == ExecutionExitReason.TP2_HIT.value


def test_aggregator_drops_results_without_exit_or_entry() -> None:
    # Empty result list → empty trade frame with the documented schema.
    trades = build_trade_table([])
    assert trades.empty
    assert list(trades.columns) == [
        "setup_model",
        "side",
        "entry_ts",
        "entry_price",
        "quantity",
        "exit_ts",
        "exit_price",
        "exit_reason",
        "pnl_dollars",
        "pnl_r",
        "max_loss_amount",
    ]


def test_aggregator_win_rate_and_metrics() -> None:
    win = build_trade_result(
        setup_model=SetupModel.UNICORN,
        side=OrderSide.BUY,
        entry_ts=_ts(hour=14, day=1),
        exit_ts=_ts(hour=15, day=1),
        entry_price=Decimal("18400"),
        exit_price=Decimal("18450"),
        quantity=Decimal("1"),
        realized_pnl=Decimal("100"),
        max_loss_amount=Decimal("50"),
        exit_reason=ExecutionExitReason.TP2_HIT,
    )
    loss = build_trade_result(
        setup_model=SetupModel.UNICORN,
        side=OrderSide.SELL,
        entry_ts=_ts(hour=14, day=2),
        exit_ts=_ts(hour=15, day=2),
        entry_price=Decimal("18400"),
        exit_price=Decimal("18450"),
        quantity=Decimal("1"),
        realized_pnl=Decimal("-50"),
        max_loss_amount=Decimal("50"),
        exit_reason=ExecutionExitReason.SL_HIT,
    )

    trades = build_trade_table([win, loss])
    daily = build_daily_pnl(trades)
    equity = build_equity_curve(trades, Decimal("100000"))
    metrics = compute_metrics(trades, daily, equity, Decimal("100000"))

    assert metrics["total_trades"] == 2
    assert metrics["win_rate"] == pytest.approx(0.5)
    assert metrics["expectancy_r"] == pytest.approx(0.5)  # (2R + -1R) / 2
    assert metrics["gross_pnl"] == pytest.approx(50.0)
    assert metrics["profit_factor"] == pytest.approx(2.0)
    assert metrics["max_dd_dollars"] >= 0
    assert len(daily) == 2
    assert daily.iloc[0]["num_trades"] == 1
    assert daily.iloc[0]["win_count"] == 1
    assert daily.iloc[1]["win_count"] == 0


def test_aggregator_max_drawdown_from_loss_after_win() -> None:
    win = build_trade_result(
        setup_model=SetupModel.UNICORN,
        side=OrderSide.BUY,
        entry_ts=_ts(hour=14, day=1),
        exit_ts=_ts(hour=15, day=1),
        entry_price=Decimal("18400"),
        exit_price=Decimal("18500"),
        quantity=Decimal("1"),
        realized_pnl=Decimal("200"),
        max_loss_amount=Decimal("100"),
        exit_reason=ExecutionExitReason.TP2_HIT,
    )
    loss = build_trade_result(
        setup_model=SetupModel.UNICORN,
        side=OrderSide.BUY,
        entry_ts=_ts(hour=14, day=2),
        exit_ts=_ts(hour=15, day=2),
        entry_price=Decimal("18400"),
        exit_price=Decimal("18350"),
        quantity=Decimal("1"),
        realized_pnl=Decimal("-150"),
        max_loss_amount=Decimal("100"),
        exit_reason=ExecutionExitReason.SL_HIT,
    )

    trades = build_trade_table([win, loss])
    daily = build_daily_pnl(trades)
    equity = build_equity_curve(trades, Decimal("100000"))
    metrics = compute_metrics(trades, daily, equity, Decimal("100000"))

    assert metrics["max_dd_dollars"] == pytest.approx(150.0)
    assert metrics["gross_pnl"] == pytest.approx(50.0)
    assert metrics["win_rate"] == pytest.approx(0.5)


def test_aggregator_metrics_empty_input_safe() -> None:
    metrics = compute_metrics(
        build_trade_table([]),
        build_daily_pnl(build_trade_table([])),
        build_equity_curve(build_trade_table([]), Decimal("100000")),
        Decimal("100000"),
    )
    assert metrics["total_trades"] == 0
    assert math.isnan(metrics["win_rate"])
    assert metrics["max_dd_dollars"] == 0.0
    assert metrics["gross_pnl"] == 0.0
