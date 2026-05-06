"""HTML report generation — jinja2 + plotly rendering smoke tests."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from ict_trader.backtest import BacktestConfig, BacktestReport, render_report_html
from ict_trader.core import SetupModel
from ict_trader.execution_engine.models import ExecutionExitReason
from ict_trader.order_engine.models import OrderSide

from ._synth import build_trade_result


def _config() -> BacktestConfig:
    return BacktestConfig(
        start_date=date(2025, 1, 1),
        end_date=date(2025, 12, 31),
        instrument="MNQ",
    )


def _trade(*, day: int, pnl: Decimal, max_loss: Decimal = Decimal("100")):
    return build_trade_result(
        setup_model=SetupModel.UNICORN,
        side=OrderSide.BUY,
        entry_ts=datetime(2025, 7, day, 14, 0, tzinfo=UTC),
        exit_ts=datetime(2025, 7, day, 15, 0, tzinfo=UTC),
        entry_price=Decimal("18400"),
        exit_price=Decimal("18450"),
        quantity=Decimal("1"),
        realized_pnl=pnl,
        max_loss_amount=max_loss,
        exit_reason=(
            ExecutionExitReason.TP2_HIT if pnl > 0 else ExecutionExitReason.SL_HIT
        ),
    )


def test_report_renders_html_with_required_sections() -> None:
    report = BacktestReport.from_results(
        config=_config(),
        results=[
            _trade(day=1, pnl=Decimal("120")),
            _trade(day=2, pnl=Decimal("-50")),
        ],
    )
    html = render_report_html(report)

    assert "<html" in html.lower()
    assert "Headline metrics" in html
    assert "Equity curve" in html
    assert "Daily PnL" in html
    assert "Trade ledger" in html
    assert "Trade R distribution" in html
    assert "MNQ" in html
    assert "<title>" in html


def test_report_writes_html_file(tmp_path: Path) -> None:
    report = BacktestReport.from_results(
        config=_config(),
        results=[_trade(day=3, pnl=Decimal("80"))],
        warnings=["test warning"],
    )
    output = tmp_path / "reports" / "backtest.html"
    written = report.write_html(output)

    assert written == output
    assert output.exists()
    body = output.read_text(encoding="utf-8")
    assert "test warning" in body


def test_report_renders_when_zero_trades() -> None:
    report = BacktestReport.from_results(
        config=_config(),
        results=[],
    )
    html = render_report_html(report)
    assert "No closed trades" in html
    assert "No trades fired" in html


def test_report_metrics_round_trip() -> None:
    report = BacktestReport.from_results(
        config=_config(),
        results=[
            _trade(day=1, pnl=Decimal("100"), max_loss=Decimal("50")),
            _trade(day=2, pnl=Decimal("-50"), max_loss=Decimal("50")),
            _trade(day=3, pnl=Decimal("75"), max_loss=Decimal("50")),
        ],
    )
    assert report.metrics["total_trades"] == 3
    assert report.metrics["gross_pnl"] == pytest.approx(125.0)
    assert report.metrics["win_rate"] == pytest.approx(2 / 3)
