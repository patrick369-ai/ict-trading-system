"""M1 recorded external market data import gate.

Run with:
    pytest tests/acceptance/test_m1_recorded_external_market_data_import_gate.py
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import pytest

from ict_trader.core import SetupModel
from ict_trader.data_pipeline import (
    RecordedExternalCandleDataset,
    RecordedExternalCandleSource,
    RecordedExternalDataError,
    Timeframe,
)
from ict_trader.entry_engine import TradeCandidate
from ict_trader.market_state import MarketStateSnapshot, iter_snapshot_visible_refs
from ict_trader.planning.flow import (
    OTETradingFlowResult,
    UnicornTradingFlowResult,
    run_ote_trading_flow,
    run_unicorn_trading_flow,
)
from ict_trader.planning.models import TradingPlan
from ict_trader.order_engine.models import OrderIntentStatus
from ict_trader.risk_engine.models import RiskDecisionStatus
from ict_trader.setup_engine.models import SetupDecisionStatus
from ict_trader.trade_manager import (
    PositionStatus,
    build_position_state_from_order_intent,
    build_trade_review_skeleton,
    mark_position_closed,
    mark_position_open,
    mark_position_submitted,
)
from tests.fixtures.m1_ote_replay import SCENARIO_ID as OTE_SCENARIO_ID
from tests.fixtures.m1_ote_replay import m1_ote_bullish_replay_fixture
from tests.fixtures.m1_replay_data import M1_RECORDED_EXTERNAL_MARKET_DATA_MANIFEST_PATH
from tests.fixtures.m1_unicorn_replay import SCENARIO_ID as UNICORN_SCENARIO_ID
from tests.fixtures.m1_unicorn_replay import m1_unicorn_bullish_replay_fixture

ROLLOVER_MATRIX_DATASET_ID = "m1-es-5m-session-rollover-matrix"
MULTI_SESSION_CONTINUITY_DATASET_ID = "m1-mnq-1m-multi-session-continuity-gate"


def test_recorded_external_json_and_csv_sources_drive_unicorn_and_ote_replay_gates() -> None:
    source = RecordedExternalCandleSource(M1_RECORDED_EXTERNAL_MARKET_DATA_MANIFEST_PATH)

    unicorn_dataset = source.load_dataset(UNICORN_SCENARIO_ID)
    _assert_recorded_external_data_ready(unicorn_dataset)
    unicorn_fixture = m1_unicorn_bullish_replay_fixture(unicorn_dataset)
    unicorn_snapshot = unicorn_fixture.build_snapshot()
    unicorn_plan = unicorn_fixture.build_trading_plan(unicorn_snapshot)
    _assert_snapshot_ready(unicorn_snapshot, unicorn_dataset)
    _assert_lifecycle_result(
        unicorn_snapshot,
        unicorn_plan,
        run_unicorn_trading_flow(
            unicorn_snapshot,
            unicorn_plan,
            account_equity=Decimal("100000"),
            decided_at=unicorn_snapshot.as_of,
        ),
        SetupModel.UNICORN,
    )

    ote_dataset = source.load_dataset(OTE_SCENARIO_ID)
    _assert_recorded_external_data_ready(ote_dataset)
    ote_fixture = m1_ote_bullish_replay_fixture(ote_dataset)
    ote_snapshot = ote_fixture.build_snapshot()
    ote_plan = ote_fixture.build_trading_plan(ote_snapshot)
    _assert_snapshot_ready(ote_snapshot, ote_dataset)
    _assert_lifecycle_result(
        ote_snapshot,
        ote_plan,
        run_ote_trading_flow(
            ote_snapshot,
            ote_plan,
            account_equity=Decimal("100000"),
            decided_at=ote_snapshot.as_of,
        ),
        SetupModel.OTE,
    )


def test_recorded_external_manifest_matrix_hydrates_rollover_boundaries() -> None:
    source = RecordedExternalCandleSource(M1_RECORDED_EXTERNAL_MARKET_DATA_MANIFEST_PATH)
    datasets = [source.load_dataset(dataset_id) for dataset_id in source.dataset_ids]

    expected_datasets = {
        UNICORN_SCENARIO_ID,
        OTE_SCENARIO_ID,
        ROLLOVER_MATRIX_DATASET_ID,
        MULTI_SESSION_CONTINUITY_DATASET_ID,
    }
    if expected_datasets - set(source.dataset_ids):
        _fail(
            "data",
            f"recorded manifest matrix is missing expected datasets: {source.dataset_ids}",
        )

    for dataset in datasets:
        _assert_recorded_external_data_ready(dataset)
        _assert_session_continuity(dataset)
        if dataset.series.symbol != dataset.series.candles[0].symbol:
            _fail("data", f"dataset {dataset.dataset_id} did not preserve symbol")
        if dataset.series.timeframe != dataset.series.candles[0].timeframe:
            _fail("data", f"dataset {dataset.dataset_id} did not preserve timeframe")
        if any(
            candle.ts_utc.tzinfo is None or candle.ts_utc.utcoffset() != timedelta(0)
            for candle in dataset.series.candles
        ):
            _fail("data", f"dataset {dataset.dataset_id} contains a non-UTC candle timestamp")

    symbols = {dataset.series.symbol for dataset in datasets}
    timeframes = {dataset.series.timeframe for dataset in datasets}
    if len(symbols) < 2:
        _fail("data", f"recorded manifest matrix must cover at least two symbols: {symbols}")
    if len(timeframes) < 2 or Timeframe.M5 not in timeframes:
        _fail("data", f"recorded manifest matrix must cover at least two timeframes: {timeframes}")

    source_keys = {
        (dataset.series.symbol, dataset.series.timeframe, dataset.series.source_id)
        for dataset in datasets
    }
    if len(source_keys) != len(datasets):
        _fail("data", "multi-symbol / multi-timeframe recorded datasets contaminated source ids")

    rollover_dataset = source.load_dataset(ROLLOVER_MATRIX_DATASET_ID)
    if rollover_dataset.series.symbol != "ES" or rollover_dataset.series.timeframe != Timeframe.M5:
        _fail("data", "session rollover matrix dataset did not hydrate ES 5m CandleSeries")
    if rollover_dataset.data_watermark != rollover_dataset.series.candles[-1].ts_utc:
        _fail("data", "session rollover matrix data_watermark must equal the latest closed candle")

    session_tz = ZoneInfo(rollover_dataset.session_timezone)
    local_dates = [
        candle.ts_utc.astimezone(session_tz).date()
        for candle in rollover_dataset.series.candles
    ]
    if local_dates[0] == local_dates[-1]:
        _fail("data", "session rollover matrix must cross the local session date boundary")


def test_recorded_external_multi_session_dataset_hydrates_snapshot_and_unicorn_gate() -> None:
    source = RecordedExternalCandleSource(M1_RECORDED_EXTERNAL_MARKET_DATA_MANIFEST_PATH)
    dataset = source.load_dataset(MULTI_SESSION_CONTINUITY_DATASET_ID)

    _assert_recorded_external_data_ready(dataset)
    _assert_session_continuity(dataset)
    session_tz = ZoneInfo(dataset.session_timezone)
    local_dates = {
        candle.ts_utc.astimezone(session_tz).date() for candle in dataset.series.candles
    }
    if len(local_dates) < 2:
        _fail("data", "multi-session fixture must cross local session date boundary")

    fixture = m1_unicorn_bullish_replay_fixture(dataset)
    snapshot = fixture.build_snapshot()
    plan = fixture.build_trading_plan(snapshot)

    _assert_snapshot_ready(snapshot, dataset)
    _assert_lifecycle_result(
        snapshot,
        plan,
        run_unicorn_trading_flow(
            snapshot,
            plan,
            account_equity=Decimal("100000"),
            decided_at=snapshot.as_of,
        ),
        SetupModel.UNICORN,
    )


@pytest.mark.parametrize(
    ("case_name", "row_specs", "payload_overrides", "dataset_overrides", "message_fragment"),
    [
        (
            "unsupported_schema",
            [{"minute": 30}],
            {},
            {"source_schema": "vendor_ohlcv_v9"},
            "source_schema",
        ),
        (
            "invalid_source",
            [{"minute": 30}],
            {},
            {"external_source": "live_tradingview_feed"},
            "external_source",
        ),
        (
            "malformed_bar",
            [{"minute": 30, "without": "Close"}],
            {},
            {},
            "close",
        ),
        (
            "symbol_mismatch",
            [{"minute": 30, "symbol": "ES"}],
            {},
            {},
            "symbol",
        ),
        (
            "timeframe_mismatch",
            [{"minute": 30, "interval": "5"}],
            {},
            {},
            "timeframe",
        ),
        (
            "timezone_mismatch",
            [{"minute": 30}],
            {"timezone": "America/New_York"},
            {},
            "timezone",
        ),
        (
            "non_utc_timestamp",
            [{"minute": 30, "timestamp": "2026-05-01T09:30:00-04:00"}],
            {},
            {},
            "timezone-aware UTC",
        ),
        (
            "non_monotonic_timestamp",
            [{"minute": 31}, {"minute": 30}],
            {},
            {},
            "strictly increasing",
        ),
        (
            "duplicate_bars",
            [{"minute": 30}, {"minute": 30}],
            {},
            {},
            "duplicate candle timestamp",
        ),
        (
            "session_gap_mismatch",
            [{"minute": 30}, {"minute": 32}],
            {},
            {},
            "session continuity gap mismatch",
        ),
        (
            "open_bar",
            [{"minute": 30, "closed": False}],
            {},
            {},
            "closed",
        ),
        (
            "session_rollover_metadata_mismatch",
            [{"minute": 30}],
            {},
            {"session": {"name": "NY_PM_ROLLOVER", "timezone": "Invalid/Zone"}},
            "unknown session timezone",
        ),
        (
            "watermark_mismatch",
            [{"minute": 30}, {"minute": 31}],
            {},
            {"data_watermark": datetime(2026, 5, 1, 13, 30, tzinfo=UTC).isoformat()},
            "data_watermark",
        ),
    ],
)
def test_recorded_external_data_quality_errors_fail_closed_with_data_stage(
    tmp_path: Path,
    case_name: str,
    row_specs: list[dict[str, Any]],
    payload_overrides: dict[str, Any],
    dataset_overrides: dict[str, Any],
    message_fragment: str,
) -> None:
    data_path = tmp_path / f"{case_name}.json"
    payload = {
        "external_source": "tradingview_recorded_export",
        "source_schema": "tradingview_ohlcv_v1",
        "symbol": "MNQ",
        "interval": "1",
        "timezone": "UTC",
        "bars": [_row(**spec) for spec in row_specs],
    }
    payload.update(payload_overrides)
    data_path.write_text(json.dumps(payload), encoding="utf-8")
    manifest_path = _write_manifest(
        tmp_path,
        files=[{"path": data_path.name, "format": "json"}],
        dataset_overrides=dataset_overrides,
    )

    with pytest.raises(RecordedExternalDataError) as exc:
        RecordedExternalCandleSource(manifest_path).load_dataset()

    message = str(exc.value)
    if not message.startswith("[data]"):
        _fail("data", f"data quality error did not use [data] prefix: {message}")
    if message_fragment not in message:
        _fail("data", f"data quality error did not expose expected reason: {message}")


def _assert_recorded_external_data_ready(dataset: RecordedExternalCandleDataset) -> None:
    if not dataset.source_path.is_file():
        _fail("data", f"recorded external manifest does not exist: {dataset.source_path}")
    if dataset.source_path != M1_RECORDED_EXTERNAL_MARKET_DATA_MANIFEST_PATH:
        _fail("data", "recorded external dataset did not come from the versioned manifest")
    if not dataset.source_id or not dataset.dataset_id:
        _fail("data", "recorded external source_id and dataset_id are required")
    if dataset.external_source != "tradingview_recorded_export":
        _fail("data", f"unexpected recorded external source: {dataset.external_source}")
    if dataset.source_schema != "tradingview_ohlcv_v1":
        _fail("data", f"unexpected recorded external source schema: {dataset.source_schema}")
    if not dataset.session_name.strip() or not dataset.session_timezone.strip():
        _fail("data", "session metadata did not hydrate from manifest")
    try:
        ZoneInfo(dataset.session_timezone)
    except ZoneInfoNotFoundError:
        _fail("data", f"invalid session timezone: {dataset.session_timezone}")
    if dataset.data_watermark < dataset.series.candles[-1].ts_utc:
        _fail("data", "data_watermark cannot be earlier than latest candle")
    if dataset.data_watermark > dataset.as_of:
        _fail("data", "data_watermark cannot be later than as_of")

    expected_source = (
        f"recorded_external:{dataset.external_source}:{dataset.source_id}:{dataset.dataset_id}"
    )
    bad_sources = [
        candle.source
        for candle in dataset.series.candles
        if candle.source != expected_source
    ]
    if bad_sources:
        _fail("data", f"recorded external candles have unexpected source tags: {bad_sources}")
    if any(not candle.is_closed for candle in dataset.series.candles):
        _fail("data", "recorded external import must reject open / moving bars")


def _assert_session_continuity(dataset: RecordedExternalCandleDataset) -> None:
    expected_step = timedelta(seconds=dataset.series.timeframe.seconds())
    candles = dataset.series.candles
    gaps = [
        (previous.ts_utc, current.ts_utc)
        for previous, current in zip(candles, candles[1:], strict=False)
        if current.ts_utc - previous.ts_utc != expected_step
    ]
    if gaps:
        _fail("data", f"recorded session continuity gaps did not fail closed: {gaps}")


def _assert_snapshot_ready(
    snapshot: MarketStateSnapshot,
    dataset: RecordedExternalCandleDataset,
) -> None:
    if snapshot.build_warnings:
        _fail("snapshot", f"snapshot build_warnings must be empty: {snapshot.build_warnings}")
    if snapshot.recent_candles != dataset.series.as_recent_candles():
        _fail("snapshot", "MarketStateSnapshot.recent_candles must come from CandleSeries")
    if snapshot.latest_price != dataset.series.candles[-1].close:
        _fail("snapshot", "latest_price did not hydrate from recorded external candles")

    unresolved = [
        f"{path} -> {ref.context}:{ref.kind}:{ref.id}"
        for path, ref in iter_snapshot_visible_refs(snapshot)
        if snapshot.resolve_ref(ref) is None
    ]
    if unresolved:
        _fail("snapshot", f"snapshot-visible refs do not resolve: {unresolved}")

    bad_raw_refs = [
        event.event_type
        for event in [*snapshot.active_events, *snapshot.recent_events]
        if event.raw_ref is None or event.raw_ref.id != dataset.series.id
    ]
    if bad_raw_refs:
        _fail("data", f"MarketStructureEvent.raw_ref must trace to CandleSeries: {bad_raw_refs}")


def _assert_lifecycle_result(
    snapshot: MarketStateSnapshot,
    plan: TradingPlan,
    result: UnicornTradingFlowResult | OTETradingFlowResult,
    setup_model: SetupModel,
) -> None:
    decision = result.setup_decision
    if decision is None:
        _fail("setup", "flow did not produce SetupDecision")
    if decision.setup_model != setup_model:
        _fail("setup", f"expected {setup_model.value} setup, got {decision.setup_model.value}")
    if decision.status != SetupDecisionStatus.CONFIRMED:
        _fail("setup", f"expected confirmed setup, got {decision.status.value}")

    candidate = result.trade_candidate
    if not isinstance(candidate, TradeCandidate):
        _fail("setup", "confirmed setup did not produce TradeCandidate")
    if candidate.setup_decision_id != decision.id:
        _fail("setup", "TradeCandidate.setup_decision_id does not match SetupDecision.id")

    risk = result.risk_decision
    if risk is None or risk.status != RiskDecisionStatus.APPROVED:
        _fail("risk", f"expected approved risk, got {None if risk is None else risk.status.value}")

    order = result.order_intent
    if order is None or order.status != OrderIntentStatus.READY:
        _fail("order", f"expected ready order, got {None if order is None else order.status.value}")

    planned = build_position_state_from_order_intent(order, risk)
    submitted = mark_position_submitted(planned)
    opened = mark_position_open(submitted, order, risk, opened_at=snapshot.as_of)
    closed = mark_position_closed(
        opened,
        closed_at=snapshot.as_of + timedelta(minutes=5),
        realized_pnl=Decimal("0"),
    )
    if closed.status != PositionStatus.CLOSED:
        _fail("position", f"expected closed position, got {closed.status.value}")

    review = build_trade_review_skeleton(
        plan,
        decision,
        candidate,
        risk,
        order,
        closed,
        reviewed_at=snapshot.as_of + timedelta(minutes=6),
    )
    if review.position_state_id != closed.id:
        _fail("review", "TradeReview.position_state_id does not match PositionState.id")


def _row(
    minute: int,
    *,
    symbol: str = "MNQ",
    interval: str = "1",
    timestamp: str | None = None,
    high: str = "101",
    close: str = "100.5",
    closed: bool = True,
    without: str | None = None,
) -> dict[str, str | bool]:
    row: dict[str, str | bool] = {
        "Ticker": symbol,
        "Interval": interval,
        "Time": timestamp or f"2026-05-01T13:{minute:02d}:00+00:00",
        "Open": "100",
        "High": high,
        "Low": "99",
        "Close": close,
        "Volume": "10",
        "Closed": closed,
        "Timezone": "UTC",
    }
    if without is not None:
        row.pop(without)
    return row


def _write_manifest(
    tmp_path: Path,
    *,
    files: list[dict[str, str]],
    dataset_overrides: dict[str, Any],
) -> Path:
    dataset = {
        "dataset_id": "unit-invalid",
        "external_source": "tradingview_recorded_export",
        "source_schema": "tradingview_ohlcv_v1",
        "symbol": "MNQ",
        "timeframe": "1m",
        "timestamp_timezone": "UTC",
        "session": {"name": "NY", "timezone": "America/New_York"},
        "as_of": datetime(2026, 5, 1, 13, 32, tzinfo=UTC).isoformat(),
        "data_watermark": datetime(2026, 5, 1, 13, 31, tzinfo=UTC).isoformat(),
        "files": files,
    }
    dataset.update(dataset_overrides)
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "version": 1,
                "source_id": "unit-recorded-external",
                "datasets": [dataset],
            }
        ),
        encoding="utf-8",
    )
    return manifest_path


def _fail(stage: str, message: str) -> None:
    pytest.fail(f"[{stage}] {message}")
