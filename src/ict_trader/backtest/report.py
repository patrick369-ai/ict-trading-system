"""Backtest report — Pydantic envelope plus jinja2 + plotly HTML rendering.

The HTML report is intentionally a static, self-contained artifact: open the
file in a browser and every figure renders without a network round-trip
(``include_plotlyjs="cdn"`` keeps the bundle small while still working
offline once cached).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd  # type: ignore[import-untyped]
import plotly.graph_objects as go  # type: ignore[import-untyped]
from jinja2 import Environment, FileSystemLoader, select_autoescape

from .aggregator import (
    build_daily_pnl,
    build_equity_curve,
    build_trade_table,
    compute_metrics,
)
from .config import BacktestConfig

_TEMPLATE_DIR = Path(__file__).parent / "templates"
_TEMPLATE_NAME = "report.html.j2"


@dataclass(frozen=True)
class BacktestReport:
    """In-memory backtest result envelope."""

    config: BacktestConfig
    daily_pnl: pd.DataFrame
    equity_curve: pd.Series
    trades: pd.DataFrame
    metrics: dict[str, Any]
    warnings: list[str]
    generated_at: datetime

    @classmethod
    def from_results(
        cls,
        config: BacktestConfig,
        results: Sequence[Any],
        warnings: Sequence[str] | None = None,
    ) -> BacktestReport:
        trades = build_trade_table(results)
        daily = build_daily_pnl(trades)
        equity = build_equity_curve(trades, config.account_equity)
        metrics = compute_metrics(trades, daily, equity, config.account_equity)
        return cls(
            config=config,
            daily_pnl=daily,
            equity_curve=equity,
            trades=trades,
            metrics=metrics,
            warnings=list(warnings or []),
            generated_at=datetime.now(UTC),
        )

    def write_html(self, output_path: Path | str) -> Path:
        """Render the HTML report and write it to ``output_path``."""

        html = render_report_html(self)
        path = Path(output_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(html, encoding="utf-8")
        return path


def render_report_html(report: BacktestReport) -> str:
    """Render the HTML report body for the supplied report envelope."""

    env = Environment(
        loader=FileSystemLoader(str(_TEMPLATE_DIR)),
        autoescape=select_autoescape(["html"]),
    )
    template = env.get_template(_TEMPLATE_NAME)

    figures = _build_figures(report)

    daily_rows: list[dict[str, Any]] = []
    if not report.daily_pnl.empty:
        for record in report.daily_pnl.to_dict(orient="records"):
            daily_rows.append(
                {
                    "trading_date": str(record["trading_date"]),
                    "gross_pnl": float(record["gross_pnl"]),
                    "num_trades": int(record["num_trades"]),
                    "win_count": int(record["win_count"]),
                }
            )

    trade_rows: list[dict[str, Any]] = []
    if not report.trades.empty:
        for record in report.trades.to_dict(orient="records"):
            trade_rows.append(
                {
                    "setup_model": str(record["setup_model"]),
                    "side": str(record["side"]),
                    "entry_ts": _format_ts(record["entry_ts"]),
                    "entry_price": _safe_float(record["entry_price"]),
                    "quantity": _safe_float(record["quantity"]),
                    "exit_ts": _format_ts(record["exit_ts"]),
                    "exit_price": _safe_float(record["exit_price"]),
                    "exit_reason": str(record["exit_reason"]),
                    "pnl_dollars": _safe_float(record["pnl_dollars"]),
                    "pnl_r": _safe_float(record["pnl_r"]),
                }
            )

    return template.render(
        config=report.config,
        metrics=report.metrics,
        warnings=report.warnings,
        figures=figures,
        daily_pnl_rows=daily_rows,
        trade_rows=trade_rows,
        config_json=report.config.model_dump_json(indent=2),
        format_money=_format_money,
        format_pct=_format_pct,
        format_decimal=_format_decimal,
        pandas_version=pd.__version__,
        numpy_version=np.__version__,
        plotly_version=_plotly_version(),
    )


def _build_figures(report: BacktestReport) -> list[str]:
    figures: list[str] = []
    figures.append(_equity_curve_figure(report))
    figures.append(_daily_pnl_figure(report))
    figures.append(_r_distribution_figure(report))
    figures.append(_drawdown_figure(report))
    figures.append(_pnl_by_setup_figure(report))
    return figures


def _equity_curve_figure(report: BacktestReport) -> str:
    fig = go.Figure()
    if not report.equity_curve.empty:
        fig.add_trace(
            go.Scatter(
                x=report.equity_curve.index,
                y=report.equity_curve.values,
                mode="lines+markers",
                name="Equity",
            )
        )
    fig.update_layout(
        title="Equity curve",
        xaxis_title="Trade exit",
        yaxis_title="Equity ($)",
        height=320,
        margin={"l": 40, "r": 20, "t": 50, "b": 40},
    )
    return _to_html(fig)


def _daily_pnl_figure(report: BacktestReport) -> str:
    fig = go.Figure()
    if not report.daily_pnl.empty:
        colors = [
            "#16a34a" if pnl >= 0 else "#dc2626"
            for pnl in report.daily_pnl["gross_pnl"].tolist()
        ]
        fig.add_trace(
            go.Bar(
                x=[str(d) for d in report.daily_pnl["trading_date"]],
                y=report.daily_pnl["gross_pnl"].tolist(),
                marker_color=colors,
                name="Daily PnL",
            )
        )
    fig.update_layout(
        title="Daily PnL",
        xaxis_title="Date",
        yaxis_title="PnL ($)",
        height=320,
        margin={"l": 40, "r": 20, "t": 50, "b": 40},
    )
    return _to_html(fig)


def _r_distribution_figure(report: BacktestReport) -> str:
    fig = go.Figure()
    if not report.trades.empty:
        r_series = report.trades["pnl_r"].dropna()
        if not r_series.empty:
            fig.add_trace(
                go.Histogram(
                    x=r_series.tolist(),
                    nbinsx=20,
                    name="Trade R distribution",
                    marker_color="#2563eb",
                )
            )
    fig.update_layout(
        title="Trade R distribution",
        xaxis_title="R multiple",
        yaxis_title="Count",
        height=320,
        margin={"l": 40, "r": 20, "t": 50, "b": 40},
    )
    return _to_html(fig)


def _drawdown_figure(report: BacktestReport) -> str:
    fig = go.Figure()
    if not report.equity_curve.empty:
        peak = report.equity_curve.cummax()
        drawdown = report.equity_curve - peak
        fig.add_trace(
            go.Scatter(
                x=report.equity_curve.index,
                y=drawdown.values,
                fill="tozeroy",
                name="Drawdown",
                line={"color": "#dc2626"},
            )
        )
    fig.update_layout(
        title="Drawdown ($)",
        xaxis_title="Trade exit",
        yaxis_title="Drawdown ($)",
        height=320,
        margin={"l": 40, "r": 20, "t": 50, "b": 40},
    )
    return _to_html(fig)


def _pnl_by_setup_figure(report: BacktestReport) -> str:
    fig = go.Figure()
    if not report.trades.empty:
        grouped = (
            report.trades.groupby("setup_model")["pnl_dollars"]
            .sum()
            .reset_index()
            .sort_values("setup_model")
        )
        fig.add_trace(
            go.Bar(
                x=grouped["setup_model"].tolist(),
                y=grouped["pnl_dollars"].tolist(),
                marker_color="#7c3aed",
                name="PnL by setup",
            )
        )
    fig.update_layout(
        title="PnL by setup model",
        xaxis_title="Setup",
        yaxis_title="PnL ($)",
        height=320,
        margin={"l": 40, "r": 20, "t": 50, "b": 40},
    )
    return _to_html(fig)


def _to_html(fig: go.Figure) -> str:
    return str(fig.to_html(full_html=False, include_plotlyjs="cdn"))


def _format_money(value: Any) -> str:
    if value is None:
        return "—"
    if isinstance(value, Decimal):
        value = float(value)
    if isinstance(value, float) and math.isnan(value):
        return "—"
    return f"${value:,.2f}"


def _format_pct(value: Any) -> str:
    if value is None:
        return "—"
    if isinstance(value, float) and math.isnan(value):
        return "—"
    return f"{value * 100:.2f}%"


def _format_decimal(value: Any) -> str:
    if value is None:
        return "—"
    if isinstance(value, Decimal):
        value = float(value)
    if isinstance(value, float) and math.isnan(value):
        return "—"
    return f"{value:.4f}"


def _safe_float(value: Any) -> float:
    if value is None:
        return float("nan")
    if isinstance(value, Decimal):
        return float(value)
    return float(value)


def _format_ts(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def _plotly_version() -> str:
    try:
        from plotly import __version__ as plotly_version
    except ImportError:
        return "unknown"
    return str(plotly_version)


__all__ = ["BacktestReport", "render_report_html"]
