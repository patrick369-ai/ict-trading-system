"""End-to-end smoke run: drive ``BacktestRunner`` over an NQ replay fixture.

The smoke test wires the harness against the M1 Unicorn replay fixture (a
sanitized NQ slice already used by the runner test suite). The provider only
returns a snapshot for the entry bar, so all earlier bars cleanly skip at
``snapshot``-stage in the runner. This proves:

1. ``BacktestRunner`` consumes contract-only ``Candle`` input plus protocol
   providers and never imports business internals.
2. ``M1BarDrivenRunner`` is reused unchanged.
3. ``BacktestReport`` aggregates real audit envelopes and renders an HTML
   artifact end-to-end.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from ict_trader.backtest import (
    BacktestConfig,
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


def test_backtest_runner_runs_unicorn_fixture_to_html_report(tmp_path: Path) -> None:
    fixture = m1_unicorn_bullish_replay_fixture()
    candles = fixture.candle_series.candles
    final_candle = candles[-1]
    final_close = final_candle.ts_utc + timedelta(seconds=final_candle.timeframe.seconds())

    snapshot_provider = BatchSnapshotProvider(
        recent_candle_limit=500,
        precomputed_events_by_close={final_close: tuple(fixture.detector_events)},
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
    run_result = runner.run(candles)

    unicorn_results = run_result.results_by_setup[SetupModel.UNICORN]
    fired_entries = [
        result
        for result in unicorn_results
        if result.execution_report is not None
    ]
    assert len(fired_entries) == 1
    fired = fired_entries[0]
    assert fired.order_intent is not None
    assert fired.position_state is not None
    assert fired.processed_candle == final_candle

    report = runner.run_to_report(candles)
    output = tmp_path / "reports" / "smoke_backtest.html"
    written = report.write_html(output)
    assert written.exists()
    body = written.read_text(encoding="utf-8")
    assert fixture.symbol in body
    assert "Equity curve" in body


def test_backtest_runner_skips_bars_without_snapshot(tmp_path: Path) -> None:
    """When the snapshot provider returns ``None`` for every bar, the runner
    should produce zero trades and still render a valid (empty) report."""

    fixture = m1_unicorn_bullish_replay_fixture()
    candles = fixture.candle_series.candles

    snapshot_provider = BatchSnapshotProvider(precomputed_events_by_close={})

    config = BacktestConfig(
        start_date=date(2026, 1, 1),
        end_date=date(2026, 12, 31),
        instrument=fixture.symbol,
    )

    plan_provider = BatchPlanProvider(
        bias_payload_provider=FakeBiasProvider(
            narrative=MarketNarrative(
                snapshot_id=fixture.build_snapshot().id,
                generated_at=fixture.as_of,
                directional_bias=Direction.BULLISH,
                confidence=0.5,
            ),
        ),
        config=config,
    )

    runner = BacktestRunner(
        config=config,
        snapshot_provider=snapshot_provider,
        plan_provider=plan_provider,
    )
    report = runner.run_to_report(candles)
    assert report.metrics["total_trades"] == 0
