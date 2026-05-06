"""Backtest PnL aggregation over ``M1BarDrivenRunner`` per-bar results.

The aggregator never re-derives business semantics. It only reads the
contract-visible audit envelope (``M1BarDrivenCandleResult``) from the runner,
joins entry ``ExecutionReport``s with their post-fill exit reports, and rolls
up the resulting closed trades into pandas frames the report layer can render.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any

import pandas as pd  # type: ignore[import-untyped]

from ..execution_engine.models import ExecutionExitReason, ExecutionReportStatus
from ..order_engine.models import OrderSide
from ..replay.runner import M1BarDrivenCandleResult
from ..trade_manager.models import PositionStatus

_FILLED_STATUSES = frozenset(
    {ExecutionReportStatus.FILLED, ExecutionReportStatus.PARTIALLY_FILLED}
)


@dataclass(frozen=True)
class _OpenTrade:
    setup_model: str
    side: OrderSide
    entry_ts: datetime
    entry_price: Decimal
    quantity: Decimal
    max_loss_amount: Decimal | None
    last_exit_ts: datetime | None = None
    last_exit_price: Decimal | None = None
    last_exit_reason: str | None = None


def build_trade_table(results: Sequence[M1BarDrivenCandleResult]) -> pd.DataFrame:
    """Emit one row per closed trade derived from per-bar replay results."""

    open_trades: dict[Any, _OpenTrade] = {}
    rows: list[dict[str, Any]] = []

    for result in results:
        _record_entry(result, open_trades)
        _record_exits(result, open_trades, rows)

    columns = [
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
    if not rows:
        return pd.DataFrame(columns=columns)
    return pd.DataFrame(rows, columns=columns)


def _record_entry(
    result: M1BarDrivenCandleResult,
    open_trades: dict[Any, _OpenTrade],
) -> None:
    intent = result.order_intent
    report = result.execution_report
    if intent is None or report is None:
        return
    if report.status not in _FILLED_STATUSES:
        return
    if report.filled_at is None or report.avg_fill_price is None:
        return
    if intent.id in open_trades:
        return

    risk_loss = (
        result.risk_decision.max_loss_amount
        if result.risk_decision is not None
        else None
    )
    open_trades[intent.id] = _OpenTrade(
        setup_model=str(result.setup_model.value),
        side=intent.side,
        entry_ts=report.filled_at,
        entry_price=report.avg_fill_price,
        quantity=intent.quantity,
        max_loss_amount=risk_loss,
    )


def _record_exits(
    result: M1BarDrivenCandleResult,
    open_trades: dict[Any, _OpenTrade],
    rows: list[dict[str, Any]],
) -> None:
    exit_reports = list(result.exit_execution_reports)
    post_fill_states = list(result.post_fill_position_states)
    for exit_report, post_fill_state in zip(exit_reports, post_fill_states, strict=False):
        oi_id = exit_report.order_intent_id
        trade = open_trades.get(oi_id)
        if trade is None:
            continue

        last_exit_ts = exit_report.filled_at or trade.last_exit_ts
        last_exit_price = exit_report.avg_fill_price or trade.last_exit_price
        last_exit_reason = (
            _exit_reason_label(exit_report.exit_reason)
            if exit_report.exit_reason is not None
            else trade.last_exit_reason
        )

        updated = _OpenTrade(
            setup_model=trade.setup_model,
            side=trade.side,
            entry_ts=trade.entry_ts,
            entry_price=trade.entry_price,
            quantity=trade.quantity,
            max_loss_amount=trade.max_loss_amount,
            last_exit_ts=last_exit_ts,
            last_exit_price=last_exit_price,
            last_exit_reason=last_exit_reason,
        )

        if post_fill_state.status == PositionStatus.CLOSED:
            realized = post_fill_state.realized_pnl or Decimal("0")
            rows.append(
                {
                    "setup_model": updated.setup_model,
                    "side": str(updated.side.value),
                    "entry_ts": updated.entry_ts,
                    "entry_price": float(updated.entry_price),
                    "quantity": float(updated.quantity),
                    "exit_ts": post_fill_state.closed_at,
                    "exit_price": float(updated.last_exit_price)
                    if updated.last_exit_price is not None
                    else math.nan,
                    "exit_reason": updated.last_exit_reason or "",
                    "pnl_dollars": float(realized),
                    "pnl_r": _compute_r(realized, updated.max_loss_amount),
                    "max_loss_amount": float(updated.max_loss_amount)
                    if updated.max_loss_amount is not None
                    else math.nan,
                }
            )
            open_trades.pop(oi_id, None)
        else:
            open_trades[oi_id] = updated


def _exit_reason_label(reason: ExecutionExitReason) -> str:
    return reason.value if hasattr(reason, "value") else str(reason)


def _compute_r(realized_pnl: Decimal, max_loss_amount: Decimal | None) -> float:
    if max_loss_amount is None or max_loss_amount == 0:
        return math.nan
    return float(realized_pnl / max_loss_amount)


def build_daily_pnl(trades: pd.DataFrame) -> pd.DataFrame:
    """Daily aggregate (gross_pnl / num_trades / win_count) per exit date."""

    columns = ["trading_date", "gross_pnl", "num_trades", "win_count"]
    if trades.empty:
        return pd.DataFrame(columns=columns)

    df = trades.copy()
    df["trading_date"] = pd.to_datetime(df["exit_ts"], utc=True).dt.date
    df["is_win"] = df["pnl_dollars"] > 0
    grouped = (
        df.groupby("trading_date", as_index=False)
        .agg(
            gross_pnl=("pnl_dollars", "sum"),
            num_trades=("pnl_dollars", "size"),
            win_count=("is_win", "sum"),
        )
        .sort_values("trading_date")
        .reset_index(drop=True)
    )
    return grouped


def build_equity_curve(
    trades: pd.DataFrame,
    starting_equity: Decimal,
) -> pd.Series:
    """Cumulative-equity curve indexed by trade exit time."""

    if trades.empty:
        return pd.Series(dtype="float64", name="equity")
    sorted_trades = trades.sort_values("exit_ts").reset_index(drop=True)
    cumulative = sorted_trades["pnl_dollars"].cumsum() + float(starting_equity)
    return pd.Series(
        cumulative.values,
        index=pd.to_datetime(sorted_trades["exit_ts"], utc=True),
        name="equity",
    )


def compute_metrics(
    trades: pd.DataFrame,
    daily_pnl: pd.DataFrame,
    equity_curve: pd.Series,
    starting_equity: Decimal,
) -> dict[str, Any]:
    """Headline metrics roll-up. Empty-input safe (returns NaNs / zeros)."""

    total_trades = len(trades)
    if total_trades == 0:
        return {
            "total_trades": 0,
            "win_rate": math.nan,
            "avg_r": math.nan,
            "max_dd_pct": 0.0,
            "max_dd_dollars": 0.0,
            "sharpe_proxy": math.nan,
            "profit_factor": math.nan,
            "expectancy_r": math.nan,
            "gross_pnl": 0.0,
        }

    wins = trades[trades["pnl_dollars"] > 0]
    losses = trades[trades["pnl_dollars"] < 0]
    gross_win = float(wins["pnl_dollars"].sum())
    gross_loss = float(-losses["pnl_dollars"].sum())
    profit_factor = gross_win / gross_loss if gross_loss > 0 else math.nan

    pnl_r_series = trades["pnl_r"].dropna()
    expectancy_r = float(pnl_r_series.mean()) if not pnl_r_series.empty else math.nan
    avg_r = expectancy_r

    win_rate = float(len(wins)) / float(total_trades)

    if not equity_curve.empty:
        peak = equity_curve.cummax()
        dd_dollars = (equity_curve - peak).min()
        dd_pct_series = (equity_curve - peak) / peak
        dd_pct = dd_pct_series.min()
        max_dd_dollars = float(-dd_dollars) if dd_dollars < 0 else 0.0
        max_dd_pct = float(-dd_pct) if dd_pct < 0 else 0.0
    else:
        max_dd_dollars = 0.0
        max_dd_pct = 0.0

    if not daily_pnl.empty and len(daily_pnl) > 1 and daily_pnl["gross_pnl"].std() > 0:
        sharpe_proxy = float(
            (daily_pnl["gross_pnl"].mean() / daily_pnl["gross_pnl"].std())
            * math.sqrt(252)
        )
    else:
        sharpe_proxy = math.nan

    return {
        "total_trades": total_trades,
        "win_rate": win_rate,
        "avg_r": avg_r,
        "max_dd_pct": max_dd_pct,
        "max_dd_dollars": max_dd_dollars,
        "sharpe_proxy": sharpe_proxy,
        "profit_factor": profit_factor,
        "expectancy_r": expectancy_r,
        "gross_pnl": float(trades["pnl_dollars"].sum()),
    }


__all__ = [
    "build_daily_pnl",
    "build_equity_curve",
    "build_trade_table",
    "compute_metrics",
]
