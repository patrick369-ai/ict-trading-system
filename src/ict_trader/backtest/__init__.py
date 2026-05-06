"""M2 backtest harness — ``BacktestRunner`` + HTML report.

The harness wires the existing M1 contract chain (snapshot → plan → setup →
candidate → risk → order → paper-sim → position → review) over historical
candles. It does not modify any business module; the only seams are
``SnapshotProvider`` / ``PlanProvider`` injections plus a deterministic
``BiasPayloadProvider`` so LLM bias can be supplied as fixtures or fakes.
"""

from __future__ import annotations

from .aggregator import (
    build_daily_pnl,
    build_equity_curve,
    build_trade_table,
    compute_metrics,
)
from .config import BacktestConfig
from .providers import (
    BatchPlanProvider,
    BatchSnapshotProvider,
    BiasPayloadProvider,
    FakeBiasProvider,
    RecordedBiasProvider,
    make_session_state,
    precompute_events_by_close,
)
from .report import BacktestReport, render_report_html
from .runner import BacktestRunner, BacktestRunResult, FixtureProvider

__all__ = [
    "BacktestConfig",
    "BacktestReport",
    "BacktestRunResult",
    "BacktestRunner",
    "BatchPlanProvider",
    "BatchSnapshotProvider",
    "BiasPayloadProvider",
    "FakeBiasProvider",
    "FixtureProvider",
    "RecordedBiasProvider",
    "build_daily_pnl",
    "build_equity_curve",
    "build_trade_table",
    "compute_metrics",
    "make_session_state",
    "precompute_events_by_close",
    "render_report_html",
]
