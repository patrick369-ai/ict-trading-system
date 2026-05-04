"""M1 local historical market data ingestion gate.

Run with:
    pytest tests/acceptance/test_m1_local_historical_data_ingestion_gate.py
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, NoReturn
from zoneinfo import ZoneInfo

import pytest

from ict_trader.core import SetupModel
from ict_trader.data_pipeline import (
    Candle,
    LocalHistoricalCandleDataset,
    LocalHistoricalCandleSource,
    LocalHistoricalDataError,
    Timeframe,
)
from ict_trader.entry_engine import TradeCandidate
from ict_trader.market_state import (
    MarketStateSnapshot,
    build_detector_backed_snapshot,
    iter_snapshot_visible_refs,
)
from ict_trader.market_structure import Direction, EventStatus
from ict_trader.order_engine.models import OrderIntentStatus
from ict_trader.planning.flow import (
    OTETradingFlowResult,
    UnicornTradingFlowResult,
    run_ote_trading_flow,
    run_unicorn_trading_flow,
)
from ict_trader.planning.models import TradingPlan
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
from tests.fixtures.m1_replay_data import (
    M1_LOCAL_HISTORICAL_MANIFEST_PATH,
    M1_USER_ES_06_26_REALDATA_SMOKE_SLICE_DATASET_ID,
    M1_USER_NQ_06_26_BEARISH_MSS_REALDATA_SLICE_DATASET_ID,
    M1_USER_NQ_06_26_REALDATA_SLICE_DATASET_ID,
    M1_USER_YM_06_26_REALDATA_SMOKE_SLICE_DATASET_ID,
    load_m1_local_historical_bar_stream,
)
from tests.fixtures.m1_unicorn_replay import SCENARIO_ID as UNICORN_SCENARIO_ID
from tests.fixtures.m1_unicorn_replay import m1_unicorn_bullish_replay_fixture


def test_local_historical_json_and_csv_sources_drive_unicorn_and_ote_replay_gates() -> None:
    source = LocalHistoricalCandleSource(M1_LOCAL_HISTORICAL_MANIFEST_PATH)

    unicorn_dataset = source.load_dataset(UNICORN_SCENARIO_ID)
    _assert_local_data_ready(unicorn_dataset)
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
    _assert_local_data_ready(ote_dataset)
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


def test_user_nq_realdata_slice_hydrates_canonical_candle_series() -> None:
    source = LocalHistoricalCandleSource(M1_LOCAL_HISTORICAL_MANIFEST_PATH)
    dataset = source.load_dataset(M1_USER_NQ_06_26_REALDATA_SLICE_DATASET_ID)
    candles = dataset.series.candles

    expected_first_ts = datetime(2026, 3, 20, 13, 30, tzinfo=UTC)
    expected_last_ts = datetime(2026, 3, 20, 13, 49, tzinfo=UTC)
    expected_ts = tuple(expected_first_ts + timedelta(minutes=index) for index in range(20))

    if dataset.source_path != M1_LOCAL_HISTORICAL_MANIFEST_PATH:
        _fail("data", "NQ real-data slice did not come from the versioned manifest")
    if dataset.dataset_id != M1_USER_NQ_06_26_REALDATA_SLICE_DATASET_ID:
        _fail("data", "NQ real-data dataset_id mismatch")
    if dataset.series.symbol != "NQ 06-26":
        _fail("data", "NQ real-data slice symbol did not hydrate into CandleSeries")
    if dataset.series.timeframe != Timeframe.M1:
        _fail("data", "NQ real-data slice timeframe did not hydrate into CandleSeries")
    if dataset.session_name != "CME_GLOBEX_ET_DISPLAY_CLOSE_LABEL":
        _fail("data", "NQ real-data session name did not hydrate from manifest")
    if dataset.session_timezone != "America/New_York":
        _fail("data", "NQ real-data session timezone did not hydrate from manifest")
    if dataset.as_of != datetime(2026, 3, 20, 13, 50, tzinfo=UTC):
        _fail("data", "NQ real-data as_of mismatch")
    if dataset.data_watermark != expected_last_ts:
        _fail("data", "NQ real-data data_watermark must equal latest closed candle")
    if len(candles) != 20:
        _fail("data", f"NQ real-data slice expected 20 candles, got {len(candles)}")
    if tuple(candle.ts_utc for candle in candles) != expected_ts:
        _fail(
            "data",
            "NQ real-data slice must preserve strict 1m UTC open-time ordering without gap fill",
        )

    first_close_label = (candles[0].ts_utc + timedelta(minutes=1)).astimezone(
        ZoneInfo(dataset.session_timezone)
    )
    if first_close_label.isoformat() != "2026-03-20T09:31:00-04:00":
        _fail("data", "NQ real-data close-label policy did not map to UTC open ts_utc")

    first = candles[0]
    last = candles[-1]
    if (
        first.open,
        first.high,
        first.low,
        first.close,
        first.volume,
    ) != (
        Decimal("24487.25"),
        Decimal("24491.25"),
        Decimal("24422.25"),
        Decimal("24424"),
        Decimal("5238"),
    ):
        _fail("data", "NQ real-data first candle OHLCV mismatch")
    if (
        last.open,
        last.high,
        last.low,
        last.close,
        last.volume,
    ) != (
        Decimal("24434.75"),
        Decimal("24438.25"),
        Decimal("24410.75"),
        Decimal("24414.75"),
        Decimal("915"),
    ):
        _fail("data", "NQ real-data last candle OHLCV mismatch")

    expected_source = f"local_historical:{dataset.source_id}:{dataset.dataset_id}"
    if dataset.series.source_id != f"{dataset.source_id}:{dataset.dataset_id}":
        _fail("data", "NQ real-data CandleSeries.source_id mismatch")
    bad_sources = [candle.source for candle in candles if candle.source != expected_source]
    if bad_sources:
        _fail("data", f"NQ real-data candles have unexpected source tags: {bad_sources}")
    if any(not candle.is_closed for candle in candles):
        _fail("data", "NQ real-data slice must contain only closed bars")
    if any(_candle_dataset_id(candle) != dataset.dataset_id for candle in candles):
        _fail("data", "NQ real-data candle raw metadata lost dataset_id traceability")


def test_user_nq_realdata_slice_streams_closed_bars_deterministically() -> None:
    stream = load_m1_local_historical_bar_stream(M1_USER_NQ_06_26_REALDATA_SLICE_DATASET_ID)
    bars = list(stream.iter_bars())
    candles = [bar.candle for bar in bars]

    expected_first_ts = datetime(2026, 3, 20, 13, 30, tzinfo=UTC)
    expected_last_ts = datetime(2026, 3, 20, 13, 49, tzinfo=UTC)

    if stream.source_id != "m1-local-historical-candles-v1":
        _fail("data", "NQ real-data stream source_id mismatch")
    if stream.dataset_id != M1_USER_NQ_06_26_REALDATA_SLICE_DATASET_ID:
        _fail("data", "NQ real-data stream dataset_id mismatch")
    if stream.series.symbol != "NQ 06-26" or stream.series.timeframe != Timeframe.M1:
        _fail("data", "NQ real-data stream symbol / timeframe mismatch")
    if len(bars) != 20:
        _fail("data", f"NQ real-data stream expected 20 bars, got {len(bars)}")
    if [bar.sequence for bar in bars] != list(range(20)):
        _fail("data", "NQ real-data stream sequence must be deterministic")
    if candles[0].ts_utc != expected_first_ts or candles[-1].ts_utc != expected_last_ts:
        _fail("data", "NQ real-data stream first / last timestamp mismatch")
    if tuple(candle.ts_utc for candle in candles) != tuple(
        expected_first_ts + timedelta(minutes=index) for index in range(20)
    ):
        _fail("data", "NQ real-data stream must emit strict 1m UTC open-time order")
    if any(not candle.is_closed for candle in candles):
        _fail("data", "NQ real-data stream must only emit closed bars")
    expected_source = f"local_historical:{stream.source_id}:{stream.dataset_id}"
    if any(candle.source != expected_source for candle in candles):
        _fail("data", "NQ real-data stream lost candle source traceability")
    if [bar.data_watermark for bar in bars] != [candle.ts_utc for candle in candles]:
        _fail("data", "NQ real-data stream data_watermark must advance one bar at a time")
    if stream.final_data_watermark != expected_last_ts:
        _fail("data", "NQ real-data stream final_data_watermark mismatch")


@pytest.mark.parametrize(
    (
        "dataset_id",
        "symbol",
        "first_ohlcv",
        "last_ohlcv",
    ),
    (
        (
            M1_USER_ES_06_26_REALDATA_SMOKE_SLICE_DATASET_ID,
            "ES 06-26",
            (
                Decimal("6642.75"),
                Decimal("6642.75"),
                Decimal("6634.25"),
                Decimal("6634.75"),
                Decimal("14607"),
            ),
            (
                Decimal("6636"),
                Decimal("6637"),
                Decimal("6630.75"),
                Decimal("6631.75"),
                Decimal("3927"),
            ),
        ),
        (
            M1_USER_YM_06_26_REALDATA_SMOKE_SLICE_DATASET_ID,
            "YM 06-26",
            (
                Decimal("46192"),
                Decimal("46279"),
                Decimal("46174"),
                Decimal("46251"),
                Decimal("2405"),
            ),
            (
                Decimal("46318"),
                Decimal("46328"),
                Decimal("46277"),
                Decimal("46288"),
                Decimal("403"),
            ),
        ),
    ),
)
def test_user_es_ym_realdata_smoke_slices_hydrate_closed_bars_and_detector_snapshot(
    dataset_id: str,
    symbol: str,
    first_ohlcv: tuple[Decimal, Decimal, Decimal, Decimal, Decimal],
    last_ohlcv: tuple[Decimal, Decimal, Decimal, Decimal, Decimal],
) -> None:
    source = LocalHistoricalCandleSource(M1_LOCAL_HISTORICAL_MANIFEST_PATH)
    dataset = source.load_dataset(dataset_id)
    stream = source.load_bar_stream(dataset_id)
    bars = list(stream.iter_bars())
    candles = [bar.candle for bar in bars]

    expected_first_ts = datetime(2026, 3, 20, 13, 30, tzinfo=UTC)
    expected_last_ts = datetime(2026, 3, 20, 13, 49, tzinfo=UTC)
    expected_ts = tuple(expected_first_ts + timedelta(minutes=index) for index in range(20))

    if dataset.source_path != M1_LOCAL_HISTORICAL_MANIFEST_PATH:
        _fail("data", f"{symbol} smoke slice did not come from the versioned manifest")
    if dataset.dataset_id != dataset_id:
        _fail("data", f"{symbol} dataset_id mismatch")
    if dataset.series.symbol != symbol:
        _fail("data", f"{symbol} smoke slice symbol did not hydrate into CandleSeries")
    if dataset.series.timeframe != Timeframe.M1:
        _fail("data", f"{symbol} smoke slice timeframe did not hydrate into CandleSeries")
    if dataset.session_name != "CME_GLOBEX_ET_DISPLAY_CLOSE_LABEL":
        _fail("data", f"{symbol} session name did not hydrate from manifest")
    if dataset.session_timezone != "America/New_York":
        _fail("data", f"{symbol} session timezone did not hydrate from manifest")
    if dataset.as_of != datetime(2026, 3, 20, 13, 50, tzinfo=UTC):
        _fail("data", f"{symbol} as_of mismatch")
    if dataset.data_watermark != expected_last_ts:
        _fail("data", f"{symbol} data_watermark must equal latest closed candle")
    if len(candles) != 20:
        _fail("data", f"{symbol} smoke slice expected 20 candles, got {len(candles)}")
    if tuple(candle.ts_utc for candle in candles) != expected_ts:
        _fail("data", f"{symbol} smoke slice must preserve strict 1m UTC open-time order")
    if [bar.sequence for bar in bars] != list(range(20)):
        _fail("data", f"{symbol} stream sequence must be deterministic")
    if [bar.data_watermark for bar in bars] != [candle.ts_utc for candle in candles]:
        _fail("data", f"{symbol} stream data_watermark must advance one bar at a time")

    first_close_label = (candles[0].ts_utc + timedelta(minutes=1)).astimezone(
        ZoneInfo(dataset.session_timezone)
    )
    last_close_label = (candles[-1].ts_utc + timedelta(minutes=1)).astimezone(
        ZoneInfo(dataset.session_timezone)
    )
    if first_close_label.isoformat() != "2026-03-20T09:31:00-04:00":
        _fail("data", f"{symbol} first close-label mapping mismatch")
    if last_close_label.isoformat() != "2026-03-20T09:50:00-04:00":
        _fail("data", f"{symbol} last close-label mapping mismatch")

    first = candles[0]
    last = candles[-1]
    if (
        first.open,
        first.high,
        first.low,
        first.close,
        first.volume,
    ) != first_ohlcv:
        _fail("data", f"{symbol} first candle OHLCV mismatch")
    if (
        last.open,
        last.high,
        last.low,
        last.close,
        last.volume,
    ) != last_ohlcv:
        _fail("data", f"{symbol} last candle OHLCV mismatch")

    expected_source = f"local_historical:{dataset.source_id}:{dataset.dataset_id}"
    if dataset.series.source_id != f"{dataset.source_id}:{dataset.dataset_id}":
        _fail("data", f"{symbol} CandleSeries.source_id mismatch")
    if any(candle.source != expected_source for candle in candles):
        _fail("data", f"{symbol} candles lost source traceability")
    if any(not candle.is_closed for candle in candles):
        _fail("data", f"{symbol} smoke slice must contain only closed bars")
    if any(_candle_dataset_id(candle) != dataset.dataset_id for candle in candles):
        _fail("data", f"{symbol} candle raw metadata lost dataset_id traceability")

    snapshot = build_detector_backed_snapshot(tuple(candles))
    if snapshot.build_warnings:
        _fail("snapshot", f"{symbol} snapshot warnings must be empty: {snapshot.build_warnings}")
    if snapshot.symbol != symbol:
        _fail("snapshot", f"{symbol} detector snapshot symbol mismatch")
    if snapshot.recent_candles != dataset.series.as_recent_candles():
        _fail("snapshot", f"{symbol} snapshot recent_candles must come from CandleSeries")
    if snapshot.latest_price != dataset.series.candles[-1].close:
        _fail("snapshot", f"{symbol} latest_price did not hydrate from candles")
    unresolved = [
        f"{path} -> {ref.context}:{ref.kind}:{ref.id}"
        for path, ref in iter_snapshot_visible_refs(snapshot)
        if snapshot.resolve_ref(ref) is None
    ]
    if unresolved:
        _fail("snapshot", f"{symbol} snapshot-visible refs do not resolve: {unresolved}")


def test_user_nq_bearish_mss_realdata_slice_hydrates_directional_snapshot() -> None:
    source = LocalHistoricalCandleSource(M1_LOCAL_HISTORICAL_MANIFEST_PATH)
    dataset = source.load_dataset(M1_USER_NQ_06_26_BEARISH_MSS_REALDATA_SLICE_DATASET_ID)
    candles = dataset.series.candles

    expected_first_ts = datetime(2026, 3, 20, 13, 57, tzinfo=UTC)
    expected_last_ts = datetime(2026, 3, 20, 14, 17, tzinfo=UTC)
    expected_ts = tuple(expected_first_ts + timedelta(minutes=index) for index in range(21))

    if dataset.source_path != M1_LOCAL_HISTORICAL_MANIFEST_PATH:
        _fail("data", "NQ bearish MSS slice did not come from the versioned manifest")
    if dataset.dataset_id != M1_USER_NQ_06_26_BEARISH_MSS_REALDATA_SLICE_DATASET_ID:
        _fail("data", "NQ bearish MSS dataset_id mismatch")
    if dataset.series.symbol != "NQ 06-26":
        _fail("data", "NQ bearish MSS slice symbol did not hydrate into CandleSeries")
    if dataset.series.timeframe != Timeframe.M1:
        _fail("data", "NQ bearish MSS slice timeframe did not hydrate into CandleSeries")
    if dataset.session_name != "CME_GLOBEX_ET_DISPLAY_CLOSE_LABEL":
        _fail("data", "NQ bearish MSS session name did not hydrate from manifest")
    if dataset.session_timezone != "America/New_York":
        _fail("data", "NQ bearish MSS session timezone did not hydrate from manifest")
    if dataset.as_of != datetime(2026, 3, 20, 14, 18, tzinfo=UTC):
        _fail("data", "NQ bearish MSS as_of mismatch")
    if dataset.data_watermark != expected_last_ts:
        _fail("data", "NQ bearish MSS data_watermark must equal latest closed candle")
    if len(candles) != 21:
        _fail("data", f"NQ bearish MSS slice expected 21 candles, got {len(candles)}")
    if tuple(candle.ts_utc for candle in candles) != expected_ts:
        _fail("data", "NQ bearish MSS slice must preserve strict 1m UTC open-time ordering")

    first_close_label = (candles[0].ts_utc + timedelta(minutes=1)).astimezone(
        ZoneInfo(dataset.session_timezone)
    )
    last_close_label = (candles[-1].ts_utc + timedelta(minutes=1)).astimezone(
        ZoneInfo(dataset.session_timezone)
    )
    if first_close_label.isoformat() != "2026-03-20T09:58:00-04:00":
        _fail("data", "NQ bearish MSS first close-label mapping mismatch")
    if last_close_label.isoformat() != "2026-03-20T10:18:00-04:00":
        _fail("data", "NQ bearish MSS last close-label mapping mismatch")

    first = candles[0]
    last = candles[-1]
    if (
        first.open,
        first.high,
        first.low,
        first.close,
        first.volume,
    ) != (
        Decimal("24330.5"),
        Decimal("24331.25"),
        Decimal("24313.75"),
        Decimal("24316.75"),
        Decimal("2044"),
    ):
        _fail("data", "NQ bearish MSS first candle OHLCV mismatch")
    if (
        last.open,
        last.high,
        last.low,
        last.close,
        last.volume,
    ) != (
        Decimal("24286.25"),
        Decimal("24297"),
        Decimal("24283.25"),
        Decimal("24292"),
        Decimal("1022"),
    ):
        _fail("data", "NQ bearish MSS last candle OHLCV mismatch")

    expected_source = f"local_historical:{dataset.source_id}:{dataset.dataset_id}"
    if dataset.series.source_id != f"{dataset.source_id}:{dataset.dataset_id}":
        _fail("data", "NQ bearish MSS CandleSeries.source_id mismatch")
    if any(candle.source != expected_source for candle in candles):
        _fail("data", "NQ bearish MSS candles lost source traceability")
    if any(not candle.is_closed for candle in candles):
        _fail("data", "NQ bearish MSS slice must contain only closed bars")
    if any(_candle_dataset_id(candle) != dataset.dataset_id for candle in candles):
        _fail("data", "NQ bearish MSS candle raw metadata lost dataset_id traceability")

    snapshot = build_detector_backed_snapshot(candles)
    if snapshot.build_warnings:
        _fail(
            "snapshot",
            f"NQ bearish MSS snapshot warnings must be empty: {snapshot.build_warnings}",
        )
    if snapshot.recent_candles != dataset.series.as_recent_candles():
        _fail("snapshot", "NQ bearish MSS snapshot recent_candles must come from CandleSeries")
    if snapshot.latest_price != dataset.series.candles[-1].close:
        _fail("snapshot", "NQ bearish MSS latest_price did not hydrate from candles")
    unresolved = [
        f"{path} -> {ref.context}:{ref.kind}:{ref.id}"
        for path, ref in iter_snapshot_visible_refs(snapshot)
        if snapshot.resolve_ref(ref) is None
    ]
    if unresolved:
        _fail("snapshot", f"NQ bearish MSS snapshot-visible refs do not resolve: {unresolved}")
    if snapshot.structure_map.current_direction != Direction.BEARISH:
        _fail(
            "snapshot",
            "NQ bearish MSS slice must produce bearish public directional evidence",
        )

    mss_events = [
        event
        for event in [*snapshot.active_events, *snapshot.recent_events]
        if event.event_type == "mss"
    ]
    if len(mss_events) != 1:
        _fail("snapshot", f"NQ bearish MSS slice expected one MSS event, got {len(mss_events)}")
    mss = mss_events[0]
    if mss.direction != Direction.BEARISH or mss.status != EventStatus.CONFIRMED:
        _fail("snapshot", "NQ bearish MSS event must be confirmed bearish")
    if mss.formed_at != datetime(2026, 3, 20, 14, 13, tzinfo=UTC):
        _fail("snapshot", "NQ bearish MSS formed_at mismatch")
    if mss.price_level != Decimal("24260.5"):
        _fail("snapshot", "NQ bearish MSS swing price mismatch")
    if mss.quality_flags.get("trigger_bar_close") != Decimal("24250"):
        _fail("snapshot", "NQ bearish MSS trigger close mismatch")

    nearest_ssl_ref = snapshot.liquidity_map.nearest_ssl
    if nearest_ssl_ref is None:
        _fail("snapshot", "NQ bearish MSS slice must retain a bearish SSL draw candidate")
    nearest_ssl = snapshot.resolve_ref(nearest_ssl_ref)
    if (
        nearest_ssl is None
        or nearest_ssl.event_type != "ssl"
        or nearest_ssl.direction != Direction.BEARISH
        or nearest_ssl.status != EventStatus.CONFIRMED
        or nearest_ssl.price_level != Decimal("24240.5")
    ):
        _fail("snapshot", "NQ bearish MSS nearest SSL DOL evidence mismatch")


@pytest.mark.parametrize(
    ("case_name", "row_specs", "dataset_overrides", "message_fragment"),
    [
        (
            "missing_field",
            [{"minute": 30, "without": "close"}],
            {},
            "close",
        ),
        (
            "unordered_timestamp",
            [{"minute": 31}, {"minute": 30}],
            {},
            "strictly increasing",
        ),
        (
            "invalid_ohlc",
            [{"minute": 30, "high": "100", "close": "101"}],
            {},
            "high",
        ),
        (
            "symbol_mismatch",
            [{"minute": 30, "symbol": "ES"}],
            {},
            "dataset symbol",
        ),
        (
            "timezone_metadata",
            [{"minute": 30}],
            {"timestamp_timezone": "America/New_York"},
            "timestamp_timezone",
        ),
    ],
)
def test_local_historical_data_quality_errors_fail_closed_with_data_stage(
    tmp_path: Path,
    case_name: str,
    row_specs: list[dict[str, Any]],
    dataset_overrides: dict[str, Any],
    message_fragment: str,
) -> None:
    data_path = tmp_path / f"{case_name}.json"
    rows = [_row(**spec) for spec in row_specs]
    data_path.write_text(json.dumps(rows), encoding="utf-8")
    manifest_path = _write_manifest(
        tmp_path,
        files=[{"path": data_path.name, "format": "json"}],
        dataset_overrides=dataset_overrides,
    )

    with pytest.raises(LocalHistoricalDataError) as exc:
        LocalHistoricalCandleSource(manifest_path).load_dataset()

    message = str(exc.value)
    if not message.startswith("[data]"):
        _fail("data", f"data quality error did not use [data] prefix: {message}")
    if message_fragment not in message:
        _fail("data", f"data quality error did not expose expected reason: {message}")


def _assert_local_data_ready(dataset: LocalHistoricalCandleDataset) -> None:
    if not dataset.source_path.is_file():
        _fail("data", f"local historical manifest does not exist: {dataset.source_path}")
    if dataset.source_path != M1_LOCAL_HISTORICAL_MANIFEST_PATH:
        _fail("data", "local historical dataset did not come from the versioned manifest")
    if not dataset.source_id or not dataset.dataset_id:
        _fail("data", "local historical source_id and dataset_id are required")
    if dataset.session_name != "NY" or dataset.session_timezone != "America/New_York":
        _fail("data", "session metadata did not hydrate from manifest")
    if dataset.data_watermark < dataset.series.candles[-1].ts_utc:
        _fail("data", "data_watermark cannot be earlier than latest candle")

    expected_source = f"local_historical:{dataset.source_id}:{dataset.dataset_id}"
    bad_sources = [
        candle.source for candle in dataset.series.candles if candle.source != expected_source
    ]
    if bad_sources:
        _fail("data", f"local historical candles have unexpected source tags: {bad_sources}")


def _assert_snapshot_ready(
    snapshot: MarketStateSnapshot,
    dataset: LocalHistoricalCandleDataset,
) -> None:
    if snapshot.build_warnings:
        _fail("snapshot", f"snapshot build_warnings must be empty: {snapshot.build_warnings}")
    if snapshot.recent_candles != dataset.series.as_recent_candles():
        _fail("snapshot", "MarketStateSnapshot.recent_candles must come from CandleSeries")
    if snapshot.latest_price != dataset.series.candles[-1].close:
        _fail("snapshot", "latest_price did not hydrate from local historical candles")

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
    high: str = "101",
    close: str = "100.5",
    without: str | None = None,
) -> dict[str, str]:
    row = {
        "symbol": symbol,
        "timeframe": "1m",
        "ts_utc": f"2026-05-01T13:{minute:02d}:00+00:00",
        "open": "100",
        "high": high,
        "low": "99",
        "close": close,
        "volume": "10",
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
                "source_id": "unit-local-historical",
                "datasets": [dataset],
            }
        ),
        encoding="utf-8",
    )
    return manifest_path


def _candle_dataset_id(candle: Candle) -> object:
    raw = candle.raw or {}
    return raw.get("dataset_id")


def _fail(stage: str, message: str) -> NoReturn:
    pytest.fail(f"[{stage}] {message}")
