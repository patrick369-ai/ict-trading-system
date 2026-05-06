# mypy: disable-error-code="attr-defined,import-untyped,index"
"""Sample backtest report acceptance (M2 INN-EXEC-B1d).

Per ``docs/m2/pda_vectorization_contract.md`` §5 + §8.4 (B1d DoD): a
fixture-driven ``BacktestRunner`` round-trip must produce a
``BacktestReport`` whose metrics dict carries the spec-mandated fields
(``win_rate`` / ``profit_factor`` / ``sharpe_proxy`` / ``max_dd_*`` plus
the per-trade R distribution), and whose HTML render is non-empty
(> 10 KB) and traverses jinja2 + plotly without raising.

The acceptance test does NOT lock absolute metric values — fixture micro-
adjustments would otherwise force false-positive failures in CI. Per the
issue body for INN-EXEC-B1d, we lock **field existence + dtype + render
smoke**, not numerical agreement with a previous report. Numerical
agreement on detector outputs is the responsibility of
``test_pda_streaming_batch_equivalence.py``.
"""

from __future__ import annotations

import math
from datetime import date
from decimal import Decimal
from pathlib import Path

import pandas as pd

from ict_trader.backtest import (
    BacktestConfig,
    BacktestReport,
    BacktestRunner,
    BatchPlanProvider,
    BatchSnapshotProvider,
    FakeBiasProvider,
    make_session_state,
)
from ict_trader.core import SetupModel
from ict_trader.market_structure import Direction
from ict_trader.planning.models import (
    DailyProfile,
    MarketNarrative,
    MarketRegime,
    SessionPermission,
    WeeklyProfile,
)
from tests.fixtures.m1_unicorn_replay import m1_unicorn_bullish_replay_fixture

_REQUIRED_METRIC_FIELDS: dict[str, type] = {
    # Spec §5.3 + issue body §8.4 acceptance set.
    "total_trades": int,
    "win_rate": float,
    "profit_factor": float,
    "sharpe_proxy": float,
    "max_dd_pct": float,
    "max_dd_dollars": float,
    "expectancy_r": float,
    "avg_r": float,
    "gross_pnl": float,
}


def _build_report(tmp_path: Path) -> BacktestReport:
    fixture = m1_unicorn_bullish_replay_fixture()
    candles = fixture.candle_series.candles
    final_close_ts = candles[-1].ts_utc

    snapshot_provider = BatchSnapshotProvider(
        recent_candle_limit=500,
        precomputed_events_by_close={
            final_close_ts
            + (candles[-1].ts_utc - candles[-2].ts_utc): tuple(fixture.detector_events)
        },
    )

    config = BacktestConfig(
        start_date=date(2026, 1, 1),
        end_date=date(2026, 12, 31),
        instrument=fixture.symbol,
        setup_models=[SetupModel.UNICORN],
        account_equity=Decimal("100000"),
        risk_per_trade_pct=Decimal("0.5"),
    )

    snapshot = fixture.build_snapshot()
    narrative = MarketNarrative(
        snapshot_id=snapshot.id,
        generated_at=snapshot.as_of,
        directional_bias=Direction.BULLISH,
        draw_on_liquidity=snapshot.liquidity_map.nearest_bsl,
        confidence=0.85,
        weekly_profile=WeeklyProfile.IV_WEDNESDAY_HIGH,
        daily_profile=DailyProfile.T1_TREND_BULLISH_OLHC,
        session_state=make_session_state(
            session="NY",
            permission=SessionPermission.ALLOWED,
            direction=Direction.BULLISH,
        ),
        market_regime=MarketRegime.TRENDING,
    )
    plan_provider = BatchPlanProvider(
        bias_payload_provider=FakeBiasProvider(narrative=narrative),
        config=config,
    )

    runner = BacktestRunner(
        config=config,
        snapshot_provider=snapshot_provider,
        plan_provider=plan_provider,
    )
    return runner.run_to_report(candles)


def test_backtest_report_has_required_metric_fields(tmp_path: Path) -> None:
    """Spec §5.3 / §8.4: metrics dict carries the locked field set + dtypes.

    Numerical values are not compared (avoids fragile fixture coupling per
    issue body); we only verify each field exists and is the documented
    Python type. ``NaN`` is a valid float for win_rate-flavored fields
    when fixture has zero trades, so we accept it without unwrapping.
    """

    report = _build_report(tmp_path)
    assert isinstance(report, BacktestReport)
    metrics = report.metrics
    assert isinstance(metrics, dict)

    for field_name, field_type in _REQUIRED_METRIC_FIELDS.items():
        assert field_name in metrics, f"missing metrics field: {field_name}"
        value = metrics[field_name]
        assert isinstance(value, field_type), (
            f"metrics[{field_name!r}] type mismatch: "
            f"got {type(value).__name__}, expected {field_type.__name__}"
        )


def test_backtest_report_trade_table_has_r_distribution(tmp_path: Path) -> None:
    """The R distribution lives in ``report.trades['pnl_r']`` (spec §5.3)."""

    report = _build_report(tmp_path)
    trades = report.trades
    assert isinstance(trades, pd.DataFrame)
    assert "pnl_r" in trades.columns
    assert "pnl_dollars" in trades.columns

    # When fixture fires no trades the column may be empty — acceptable.
    pnl_r_values = trades["pnl_r"].tolist()
    assert isinstance(pnl_r_values, list)
    for value in pnl_r_values:
        # Each entry is float (possibly NaN when max_loss_amount missing).
        assert isinstance(value, float) or math.isnan(value), (
            f"pnl_r entry {value!r} is not a float"
        )


def test_backtest_report_equity_curve_is_pandas_series(tmp_path: Path) -> None:
    report = _build_report(tmp_path)
    assert isinstance(report.equity_curve, pd.Series)


def test_backtest_report_daily_pnl_is_pandas_dataframe(tmp_path: Path) -> None:
    report = _build_report(tmp_path)
    assert isinstance(report.daily_pnl, pd.DataFrame)
    expected_cols = {"trading_date", "gross_pnl", "num_trades", "win_count"}
    if not report.daily_pnl.empty:
        assert expected_cols.issubset(set(report.daily_pnl.columns))


def test_backtest_report_html_render_smoke(tmp_path: Path) -> None:
    """jinja2 template renders without raising; output file > 10 KB.

    Per issue body §8.4: the file-size lower bound is intentionally lax —
    plotly inlines its JS bundle, so any non-trivial render exceeds 100
    KB. The 10 KB floor catches regressions (e.g. template raised early /
    figures all empty) without locking a brittle byte count.
    """

    report = _build_report(tmp_path)
    output = tmp_path / "reports" / "smoke_report.html"
    written = report.write_html(output)
    assert written.exists()
    size_bytes = written.stat().st_size
    assert size_bytes > 10 * 1024, (
        f"HTML report at {written} is only {size_bytes} bytes (< 10 KB); "
        "render likely produced an empty / templated-error skeleton"
    )

    body = written.read_text(encoding="utf-8")
    # Sanity markers for a successful jinja2 + plotly render.
    assert "<html" in body.lower()
    assert "Equity curve" in body
