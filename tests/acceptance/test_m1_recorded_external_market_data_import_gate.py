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

import pytest

from ict_trader.core import SetupModel
from ict_trader.data_pipeline import (
    RecordedExternalCandleDataset,
    RecordedExternalCandleSource,
    RecordedExternalDataError,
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


@pytest.mark.parametrize(
    ("case_name", "row_specs", "payload_overrides", "dataset_overrides", "message_fragment"),
    [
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
            "timezone_mismatch",
            [{"minute": 30}],
            {"timezone": "America/New_York"},
            {},
            "timezone",
        ),
        (
            "non_monotonic_timestamp",
            [{"minute": 31}, {"minute": 30}],
            {},
            {},
            "strictly increasing",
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
    if dataset.session_name != "NY" or dataset.session_timezone != "America/New_York":
        _fail("data", "session metadata did not hydrate from manifest")
    if dataset.data_watermark < dataset.series.candles[-1].ts_utc:
        _fail("data", "data_watermark cannot be earlier than latest candle")

    expected_source = (
        f"recorded_external:{dataset.external_source}:{dataset.source_id}:{dataset.dataset_id}"
    )
    bad_sources = [candle.source for candle in dataset.series.candles if candle.source != expected_source]
    if bad_sources:
        _fail("data", f"recorded external candles have unexpected source tags: {bad_sources}")
    if any(not candle.is_closed for candle in dataset.series.candles):
        _fail("data", "recorded external import must reject open / moving bars")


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
    high: str = "101",
    close: str = "100.5",
    without: str | None = None,
) -> dict[str, str | bool]:
    row: dict[str, str | bool] = {
        "Ticker": "MNQ",
        "Interval": "1",
        "Time": f"2026-05-01T13:{minute:02d}:00+00:00",
        "Open": "100",
        "High": high,
        "Low": "99",
        "Close": close,
        "Volume": "10",
        "Closed": True,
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
